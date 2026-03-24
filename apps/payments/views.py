from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.permissions import SalesTeamFilterPermission
from apps.payments.models import Installment, Payment
from apps.payments.pdf_service import generate_payment_pdf
from apps.payments.serializers import (
    ContractInstallmentsSummarySerializer,
    InstallmentDetailSerializer,
    InstallmentListSerializer,
    InstallmentPaymentCreateSerializer,
    PaymentCreateSerializer,
    PaymentListSerializer,
)
from apps.payments.services import InstallmentService, PaymentService
from django_filters.rest_framework import DjangoFilterBackend, FilterSet, NumberFilter
from rest_framework.filters import SearchFilter
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes


class PaymentFilter(FilterSet):
    sales_rep = NumberFilter(
        field_name="installment__contract__client__sales_rep__id",
        label="فلترة بـ ID المندوب",
    )

    class Meta:
        model = Payment
        fields = ["sales_rep"]


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="sales_rep",
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            description="فلترة بـ ID المندوب",
        ),
        OpenApiParameter(
            name="search",
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            description="بحث باسم العميل، رقمه، رقم العقد، رقم الإيصال",
        ),
    ]
)
class PaymentViewSet(viewsets.ModelViewSet):
    permission_classes = [SalesTeamFilterPermission]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = PaymentFilter
    search_fields = [
        "installment__contract__client__full_name_ar",
        "installment__contract__client__phone_number",
        "installment__contract__contract_number",
        "installment__contract__client__sales_rep__full_name",
        "receipt_number",
        "amount",
    ]

    def get_serializer_class(self):
        from apps.core.constants import UserRole

        if self.action == "list" and self.request.user.role in [
            UserRole.ACCOUNTANT,
            UserRole.ADMIN,
            UserRole.SALES_COORD,
        ]:
            return PaymentListSerializer
        return PaymentCreateSerializer

    def get_queryset(self):
        from apps.core.constants import UserRole
        from apps.teams.models import TeamMember  # عدّل المسار حسب مشروعك

        user = self.request.user

        if user.role == UserRole.SALES_COORD:
            # يحصل على أعضاء فريقه عبر الـ coordinator relationship
            try:
                team = user.team  # OneToOneField من SalesCoord لـ Team
                team_members = TeamMember.objects.filter(team=team).values_list(
                    "sales_rep_id", flat=True
                )
                return Payment.objects.filter(client__sales_rep_id__in=team_members)
            except Exception:
                return Payment.objects.none()

        # Admin وبقية الأدوار يشوفون كل شيء
        return Payment.objects.order_by("is_read_by_accountant", "-payment_date")

    def destroy(self, request, *args, **kwargs):
        payment = self.get_object()

        try:
            result = PaymentService.delete_payment(payment.id)
            return Response(
                {
                    "message": "Payment deleted successfully",
                    "deleted_payment": result["deleted_payment"],
                    "affected_installments": result["affected_installments"],
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=["post"], url_path="mark-read")
    def mark_read(self, request, pk=None):
        """تحديد الدفعة كمقروءة من المحاسب"""
        from apps.core.constants import UserRole

        payment = self.get_object()

        if request.user.role not in [UserRole.ACCOUNTANT, UserRole.ADMIN]:
            return Response(
                {"error": "المحاسبون فقط يمكنهم تحديد الدفعة كمقروءة"},
                status=status.HTTP_403_FORBIDDEN,
            )

        payment.is_read_by_accountant = True
        payment.save(update_fields=["is_read_by_accountant"])
        return Response({"message": "تم تحديد الدفعة كمقروءة"})


class InstallmentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """ViewSet for viewing installments."""

    permission_classes = [SalesTeamFilterPermission]

    def get_queryset(self):
        from apps.core.constants import UserRole

        qs = Installment.objects.select_related("contract", "contract__client")

        if self.request.user.role in [UserRole.SALES_REP, UserRole.SALES_COORD]:
            return qs.for_user(self.request.user)
        return qs

    def get_serializer_class(self):
        if self.action == "retrieve":
            return InstallmentDetailSerializer
        return InstallmentListSerializer

    @action(detail=True, methods=["post"])
    def payments(self, request, pk=None):
        """Record a payment against this installment with overflow logic."""
        installment = self.get_object()

        serializer = InstallmentPaymentCreateSerializer(
            data=request.data,
            installment_id=installment.id,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ContractInstallmentViewSet(
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """ViewSet for contract-specific installment operations."""

    permission_classes = [SalesTeamFilterPermission]
    serializer_class = InstallmentListSerializer
    pagination_class = None

    def get_queryset(self):
        contract_id = self.kwargs["contract_pk"]
        return (
            Installment.objects.filter(contract_id=contract_id)
            .select_related("contract")
            .prefetch_related("payments")
            .order_by("order")
        )

    @action(detail=False, methods=["get"])
    def summary(self, request, contract_pk=None):
        """Get installments summary for a contract."""
        summary = InstallmentService.get_contract_installment_summary(contract_pk)
        serializer = ContractInstallmentsSummarySerializer(summary)
        return Response(serializer.data)


@api_view(["GET"])
def download_pdf(request: Request, *args, **kwargs) -> Response:
    payment = get_object_or_404(Payment, pk=kwargs["pk"])

    if not payment.pdf_file:
        generate_payment_pdf(payment)

    if not payment.pdf_file:
        raise Http404("PDF could not be generated")

    try:
        pdf_bytes = payment.pdf_file.read()
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        filename = f"payment_{payment.id}.pdf"
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'
        return resp
    except Exception as e:
        raise Http404(f"Error reading PDF file: {e!s}")
