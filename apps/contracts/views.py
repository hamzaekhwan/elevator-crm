from datetime import timedelta
from decimal import Decimal

from django.apps import apps
from django.db.models import (
    Count,
    BooleanField,
    When,
    Case,
    DecimalField,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Prefetch,
    Q,
    Value,
    Subquery,
    DateField,
    IntegerField,
)
from django.db.models.functions import Greatest
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.filters import SearchFilter
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.payments.models import Payment
from apps.contracts import serializers
from apps.contracts.filters import (
    ContractFilter,
    ContractNoteFilter,
    CostCenterFilter,
    ExchangeTransactionContractFilter,
    MaintenanceContractFilter,
    MaintenanceVisitFilter,
    ManufacturingRequestFilter,
    PreMaintenanceContractFilter,
    StageContractFilter,
    StageTransitionRequestFilter,
    ElevatorMaintenanceTransferRequestFilter,
    MaintenanceUserSearchFilter,
    MaintenanceSearchFilter,
)
from apps.contracts.models import (
    Contract,
    ContractNote,
    ContractReminder,
    ContractStatus,
    ContractValueChangeLog,
    MaintenanceContract,
    MaintenanceContractNote,
    MaintenanceVisit,
    ManufacturingRequest,
    ScheduleVisit,
    StageTransitionRequest,
    TransitionType,
)
from apps.contracts.report_services import (
    ContractExportService,
    CostCenterReportService,
    ExcelContractExportGenerator,
    ExcelCostCenterReportGenerator,
    ExcelMaintenanceContractExportGenerator,
    MaintenanceContractExportService,
)
from apps.contracts.services import ManufacturingRequestService, StageTransitionService
from apps.contracts.serializers import (
    ChangeContractStatusSerializer,
    ClearedContractCreateSerializer,
    ContractCreateSerializer,
    ContractEditDataSerializer,
    ContractListSerializer,
    ContractReminderSerializer,
    ContractRetrieveSerializer,
    ContractUpdateSerializer,
    ContractValueChangeLogSerializer,
    CostCenterSerializer,
    ExchangeTransactionContractSerializer,
    MaintenanceContractCreateSerializer,
    MaintenanceContractNoteCreateSerializer,
    MaintenanceContractNoteSerializer,
    MaintenanceContractRetrieveSerializer,
    MaintenanceContractSerializer,
    MaintenanceContractUpdateSerializer,
    MaintenanceUserContractSerializer,
    MaintenanceVisitCreateSerializer,
    MaintenanceVisitListSerializer,
    OverdueMaintenanceContractSerializer,
    PreMaintenanceContractSerializer,
    SignContractSerializer,
    SimpleContractSerializer,
    StageContractSerializer,
    DistrictSerializer,
    AddDistrictSerializer,
    TechnicianVisitSerializer,
)
from apps.core.permissions import IsMaintenanceUser, SalesTeamFilterPermission
from apps.payments.models import Installment
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.contracts.models import District, Region

Transaction = apps.get_model("inventory", "Transaction")


class ContractViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [SalesTeamFilterPermission]
    filterset_class = ContractFilter
    search_fields = ["contract_number", "client__full_name_ar", "client__phone_number"]

    def get_queryset(self):
        from apps.core.constants import UserRole

        today = timezone.now().date()

        # Base queryset - filter only for sales team roles
        if self.request.user.role in [UserRole.SALES_REP, UserRole.SALES_COORD]:
            base_queryset = Contract.objects.for_user(self.request.user).filter(
                is_imported=False
            )
        else:
            base_queryset = Contract.objects.filter(is_imported=False)
        if self.action in ["retrieve", "edit_data", "value_change_history"]:
            if self.request.user.role in [UserRole.SALES_REP, UserRole.SALES_COORD]:
                base_queryset = Contract.objects.for_user(self.request.user)
            else:
                base_queryset = Contract.objects.all()
        queryset = base_queryset.annotate(
            has_reminder=Exists(
                ContractReminder.objects.filter(
                    contract=OuterRef("pk"),
                    date=today,
                )
            )
        ).order_by("-has_reminder", "-created_at")

        if self.action == "retrieve":
            # Optimized installments queryset with F expressions
            installments_qs = (
                Installment.objects.annotate(
                    _amount=ExpressionWrapper(
                        F("contract__contract_value") * F("percentage") / Value(100),
                        output_field=DecimalField(max_digits=12, decimal_places=2),
                    ),
                )
                .annotate(
                    _remaining_amount=Greatest(
                        F("_amount") - F("paid_amount"),
                        Value(Decimal("0.00")),
                        output_field=DecimalField(max_digits=12, decimal_places=2),
                    )
                )
                .prefetch_related("payments")
                .order_by("order")
            )

            # Optimized value_change_logs queryset with select_related
            value_change_logs_qs = ContractValueChangeLog.objects.select_related(
                "changed_by"
            ).order_by("-created_at")

            # Optimized stage_transition_requests queryset
            stage_transitions_qs = (
                StageTransitionRequest.objects.select_related(
                    "created_by", "responsed_by"
                )
                .prefetch_related("attachments")
                .order_by("-created_at")
            )

            # Optimized manufacturing_requests queryset
            manufacturing_requests_qs = (
                ManufacturingRequest.objects.select_related(
                    "created_by", "responsed_by", "stage_transition_request"
                )
                .prefetch_related("attachments")
                .order_by("-created_at")
            )

            queryset = queryset.prefetch_related(
                "phases",
                "elevators",
                "notes",
                "maintenance_contracts",
                "reminders",
                Prefetch("installments", queryset=installments_qs),
                Prefetch("value_change_logs", queryset=value_change_logs_qs),
                Prefetch("stage_transition_requests", queryset=stage_transitions_qs),
                Prefetch("manufacturing_requests", queryset=manufacturing_requests_qs),
            ).annotate(
                total_transactions=Count(
                    "transaction",
                    filter=Q(transaction__transaction_type="exchange"),
                )
            )
        return queryset

    def get_serializer_class(self):
        if self.action == "change_status":
            return ChangeContractStatusSerializer
        if self.action == "sign":
            return SignContractSerializer
        if self.action == "list":
            return ContractListSerializer
        if self.action == "retrieve":
            return ContractRetrieveSerializer
        if self.action in ["update", "partial_update"]:
            return ContractUpdateSerializer
        if self.action == "value_change_history":
            return ContractValueChangeLogSerializer
        if self.action == "edit_data":
            return ContractEditDataSerializer
        return ContractCreateSerializer

    @action(["post"], detail=True, url_path="change-status")
    def change_status(self, request: Request, *args, **kwargs) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @action(["post"], detail=True, url_path="sign")
    def sign(self, request: Request, *args, **kwargs) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        contract = serializer.save()

        if contract.signed:
            message = _("Contract signed successfully.")
        else:
            message = _("Contract signing rejected.")

        return Response({"message": message})

    @action(["get"], detail=True, url_path="edit-data")
    def edit_data(self, request: Request, *args, **kwargs) -> Response:
        """
        Get contract data for editing.
        Returns all editable fields including payment_strategy (read-only).
        """
        contract = self.get_object()
        serializer = self.get_serializer(contract)
        return Response(serializer.data)

    @action(["get"], detail=True, url_path="value-change-history")
    def value_change_history(self, request: Request, *args, **kwargs) -> Response:
        """
        Get the history of contract value changes.

        GET /api/v1/contracts/{id}/value-change-history/
        """
        contract = self.get_object()
        logs = (
            ContractValueChangeLog.objects.filter(contract=contract)
            .select_related("changed_by")
            .order_by("-created_at")
        )

        serializer = ContractValueChangeLogSerializer(logs, many=True)
        return Response(serializer.data)


class PreMaintenanceContractViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """ViewSet for contracts in PRE_MAINTENANCE stage"""

    permission_classes = [IsAuthenticated]
    serializer_class = PreMaintenanceContractSerializer
    filterset_class = PreMaintenanceContractFilter
    search_fields = ["contract_number", "client__full_name_ar"]

    def get_queryset(self):
        return (
            Contract.objects.filter(status=ContractStatus.PRE_MAINTENANCE)
            .select_related("client", "client__sales_rep", "client__sales_rep__branch")
            .order_by("-id")
        )


class ContractByClientViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [SalesTeamFilterPermission]
    serializer_class = SimpleContractSerializer
    pagination_class = None

    def get_queryset(self):
        from apps.core.constants import UserRole

        client_id = self.kwargs["client_pk"]

        # Filter only for sales team roles
        if self.request.user.role in [UserRole.SALES_REP, UserRole.SALES_COORD]:
            return Contract.objects.for_user(self.request.user).filter(
                client_id=client_id, is_imported=False
            )
        return Contract.objects.filter(client_id=client_id, is_imported=False)


@api_view(["GET"])
def download_pdf(request: Request, *args, **kwargs) -> Response:
    contract = get_object_or_404(Contract, pk=kwargs["pk"])
    pdf_bytes = contract.pdf_file.read()
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    filename = f"contract_{contract.contract_number}.pdf"
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


class MaintenanceUserContractViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    filter_backends = [DjangoFilterBackend, MaintenanceUserSearchFilter]
    permission_classes = [IsMaintenanceUser]
    serializer_class = MaintenanceUserContractSerializer
    search_fields = [
        "subscription_no",
        "contracts__client_name",
        "contracts__client_phone",
        "contracts__region",
        "contracts__address",
        "contracts__alternative_phone_1",
        "contracts__alternative_phone_2",
        "contracts__elevator__elevator_no",
    ]

    def get_queryset(self):
        from apps.contracts.models import MaintenanceSubscription

        return (
            MaintenanceSubscription.objects.select_related("client")
            .prefetch_related(
                Prefetch(
                    "contracts",
                    queryset=MaintenanceContract.objects.all().select_related(
                        "elevator"
                    ),
                )
            )
            .distinct()
        )


# View

from rest_framework.generics import ListAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated


class TechnicianVisitPagination(PageNumberPagination):
    page_size = 20


class TechnicianVisitListView(ListAPIView):
    serializer_class = TechnicianVisitSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = TechnicianVisitPagination

    def get_queryset(self):
        return (
            MaintenanceVisit.objects.filter(
                maintenance=self.request.user,
                pdf_file__isnull=False,
            )
            .exclude(pdf_file="")
            .select_related(
                "maintenance_contract__subscription",
                "maintenance_contract__elevator",
            )
            .order_by("-visit_date")
        )


IDS_ONLY_PARAMETER = OpenApiParameter(
    name="ids_only",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    description="إرجاع IDs كاملة بدون باجنيشن. القيمة: true",
    enum=["true"],
)


class MaintenanceContractViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    filter_backends = [DjangoFilterBackend, MaintenanceSearchFilter]
    permission_classes = [IsAuthenticated]
    serializer_class = MaintenanceContractSerializer
    filterset_class = MaintenanceContractFilter
    search_fields = [
        "subscription__subscription_no",
        "contract__contract_number",
        # ✅ الحقول الجديدة (بحث مباشر)
        "client_name",
        "client_phone",
        "region",
        "address",
    ]

    def get_queryset(self):
        today = timezone.now().date()
        upcoming_date_range = today + timedelta(days=1)

        queryset = (
            MaintenanceContract.objects.annotate(
                has_upcoming_visit=Exists(
                    ScheduleVisit.objects.filter(
                        maintenance_contract=OuterRef("pk"),
                        visit_date__gte=today,
                        visit_date__lte=upcoming_date_range,
                        completion_date__isnull=True,
                    )
                )
            )
            .select_related("contract__client", "district")
            .order_by("-has_upcoming_visit", "-created_at")
        )

        if self.action == "retrieve":
            queryset = queryset.prefetch_related(
                Prefetch(
                    "visits",
                    queryset=MaintenanceVisit.objects.select_related(
                        "maintenance"
                    ).order_by("-visit_date"),
                ),
                Prefetch(
                    "schedule_visits",
                    queryset=ScheduleVisit.objects.select_related(
                        "maintenance_contract", "maintenance", "completed_visit"
                    ).order_by("visit_date"),
                ),
                Prefetch(
                    "notes",
                    queryset=MaintenanceContractNote.objects.order_by("-date"),
                ),
            )
        return queryset

    @extend_schema(parameters=[IDS_ONLY_PARAMETER])
    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())

        if request.query_params.get("ids_only") == "true":
            ids = list(queryset.values_list("id", flat=True))
            return Response({"ids": ids, "count": len(ids)})

        return super().list(request, *args, **kwargs)

    def get_serializer_class(self):
        if self.action in ["update", "partial_update"]:
            return MaintenanceContractUpdateSerializer
        if self.action == "renew":
            return serializers.MaintenanceContractRenewSerializer
        if self.action == "retrieve":
            return MaintenanceContractRetrieveSerializer
        return super().get_serializer_class()

    @action(["post"], detail=True, url_path="renew")
    def renew(self, request, pk=None):
        old_contract = self.get_object()

        serializer = self.get_serializer(
            data=request.data,
            context={"maintenance_contract": old_contract},
        )
        serializer.is_valid(raise_exception=True)

        renewed_contract = old_contract.renew(
            new_start_date=serializer.validated_data["new_start_date"],
            new_end_date=serializer.validated_data["new_end_date"],
            **{
                k: v
                for k, v in serializer.validated_data.items()
                if k not in ("new_start_date", "new_end_date")
            },
        )

        return Response(
            MaintenanceContractRetrieveSerializer(renewed_contract).data,
            status=status.HTTP_200_OK,
        )


class NewMaintenanceContractViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    ViewSet for listing new (un-visited) maintenance contracts.
    Returns only maintenance contracts where NO visits have been completed yet.

    A contract is considered "new" if all its scheduled visits have completion_date = NULL
    """

    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, MaintenanceSearchFilter]
    serializer_class = MaintenanceContractSerializer
    filterset_class = MaintenanceContractFilter
    search_fields = [
        "subscription__subscription_no",
        "contract__contract_number",
        # ✅ الحقول الجديدة (بحث مباشر)
        "client_name",
        "client_phone",
        "region",
        "address",
    ]

    def get_queryset(self):
        return (
            MaintenanceContract.objects.filter(
                is_data_complete=False,
                transfer_request__isnull=False,
                is_active=True,
            )
            .select_related("contract__client", "district")
            .order_by("-created_at")
        )

    @extend_schema(parameters=[IDS_ONLY_PARAMETER])
    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())

        if request.query_params.get("ids_only") == "true":
            ids = list(queryset.values_list("id", flat=True))
            return Response({"ids": ids, "count": len(ids)})

        return super().list(request, *args, **kwargs)


class OverdueMaintenanceContractViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    ViewSet for listing maintenance contracts with overdue visits.
    Returns only maintenance contracts that have at least one overdue scheduled visit.

    An overdue visit is defined as: visit_date < today AND completion_date IS NULL

    Results are ordered by:
    1. Number of overdue visits (DESC) - contracts with more overdue visits first
    2. Earliest overdue date (ASC) - oldest overdue visit first
    3. Created date (DESC) - newest contracts first
    """

    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, MaintenanceSearchFilter]
    filterset_class = MaintenanceContractFilter
    search_fields = [
        "subscription__subscription_no",
        "contract__contract_number",
        # ✅ الحقول الجديدة
        "client_name",
        "client_phone",
        "region",
        "address",
    ]

    def get_serializer_class(self):
        return OverdueMaintenanceContractSerializer

    def get_queryset(self):
        today = timezone.now().date()

        last_completion_date = Subquery(
            ScheduleVisit.objects.filter(
                maintenance_contract=OuterRef("pk"),
                completion_date__isnull=False,
            )
            .order_by("-completion_date")
            .values("completion_date")[:1]
        )

        has_pending_visit = Exists(
            ScheduleVisit.objects.filter(
                maintenance_contract=OuterRef("pk"),
                completion_date__isnull=True,
            )
        )

        has_any_schedule = Exists(
            ScheduleVisit.objects.filter(
                maintenance_contract=OuterRef("pk"),
            )
        )

        has_completed_visit = Exists(
            ScheduleVisit.objects.filter(
                maintenance_contract=OuterRef("pk"),
                completion_date__isnull=False,
            )
        )

        earliest_overdue = Subquery(
            ScheduleVisit.objects.filter(
                maintenance_contract=OuterRef("pk"),
                visit_date__lte=today,
                completion_date__isnull=True,
            )
            .order_by("visit_date")
            .values("visit_date")[:1]
        )

        no_schedule_overdue = Q(
            has_pending_visit=False,
            has_any_schedule=True,
            last_completed_date__isnull=False,
            end_date__gte=today,
        ) & (
            Q(
                visit_frequency_months=1,
                last_completed_date__lt=today - timedelta(days=30),
            )
            | Q(
                visit_frequency_months=2,
                last_completed_date__lt=today - timedelta(days=60),
            )
            | Q(
                visit_frequency_months=3,
                last_completed_date__lt=today - timedelta(days=90),
            )
        )

        return (
            MaintenanceContract.objects.filter(is_active=True)
            .annotate(
                overdue_visits_count=Count(
                    "schedule_visits",
                    filter=Q(
                        schedule_visits__visit_date__lte=today,
                        schedule_visits__completion_date__isnull=True,
                    ),
                ),
                last_completed_date=last_completion_date,
                has_pending_visit=has_pending_visit,
                has_any_schedule=has_any_schedule,
                has_completed_visit=has_completed_visit,
                earliest_overdue_date=earliest_overdue,
            )
            .exclude(
                # استثني العقود المستوردة اللي ما عندها ولا زيارة منفذة
                contract__is_imported=True,
                has_completed_visit=False,
            )
            .filter(
                Q(overdue_visits_count__gt=0, end_date__gte=today) | no_schedule_overdue
            )
            .distinct()
            .select_related("contract__client", "district")
            .prefetch_related(
                Prefetch(
                    "visits",
                    queryset=MaintenanceVisit.objects.select_related("maintenance"),
                ),
                Prefetch(
                    "schedule_visits",
                    queryset=ScheduleVisit.objects.select_related(
                        "maintenance_contract", "maintenance"
                    ).order_by("visit_date"),
                ),
            )
            .order_by("-overdue_visits_count", "earliest_overdue_date", "-created_at")
        )

    @extend_schema(parameters=[IDS_ONLY_PARAMETER])
    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())

        if request.query_params.get("ids_only") == "true":
            ids = list(queryset.values_list("id", flat=True))
            return Response({"ids": ids, "count": len(ids)})

        return super().list(request, *args, **kwargs)


class MaintenanceContractCreateViewSet(
    mixins.CreateModelMixin, viewsets.GenericViewSet
):
    permission_classes = [IsAuthenticated]
    serializer_class = MaintenanceContractCreateSerializer

    def get_queryset(self):
        contract_id = self.kwargs["contract_pk"]
        return MaintenanceContract.objects.filter(contract_id=contract_id)

    def get_contract(self):
        return get_object_or_404(Contract, pk=self.kwargs["contract_pk"])


# ============= External Maintenance Contract ViewSet =============


class ExternalMaintenanceContractViewSet(
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet لإنشاء عقود صيانة خارجية

    POST /api/v1/maintenance-contracts-external/
    """

    permission_classes = [IsAuthenticated]
    serializer_class = serializers.ExternalMaintenanceContractCreateSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        contracts = serializer.save()

        # إرجاع العقود المنشأة
        response_serializer = serializers.MaintenanceContractExtendedSerializer(
            contracts, many=True
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class ScheduleVisitViewSet(
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet for managing scheduled maintenance visits.
    Allows creating, updating, deleting, and listing schedule visits for a maintenance contract.

    Endpoints:
    - GET    /api/v1/maintenance-contracts/{maintenance_contract_pk}/schedule-visits/
    - POST   /api/v1/maintenance-contracts/{maintenance_contract_pk}/schedule-visits/
    - GET    /api/v1/maintenance-contracts/{maintenance_contract_pk}/schedule-visits/{id}/
    - PATCH  /api/v1/maintenance-contracts/{maintenance_contract_pk}/schedule-visits/{id}/
    - PUT    /api/v1/maintenance-contracts/{maintenance_contract_pk}/schedule-visits/{id}/
    - DELETE /api/v1/maintenance-contracts/{maintenance_contract_pk}/schedule-visits/{id}/
    """

    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        maintenance_contract_id = self.kwargs["maintenance_contract_pk"]
        return ScheduleVisit.objects.filter(
            maintenance_contract_id=maintenance_contract_id
        ).select_related("maintenance_contract", "maintenance")

    def get_serializer_class(self):
        if self.action == "create":
            return serializers.ScheduleVisitCreateSerializer
        if self.action in ["update", "partial_update"]:
            return serializers.ScheduleVisitUpdateSerializer
        return serializers.ScheduleVisitSerializer

    def get_serializer_context(self):
        """Add maintenance contract to serializer context"""
        context = super().get_serializer_context()
        context["maintenance_contract"] = self.get_maintenance_contract()
        return context

    def get_maintenance_contract(self):
        """Get the maintenance contract for this schedule visit"""
        return get_object_or_404(
            MaintenanceContract, pk=self.kwargs["maintenance_contract_pk"]
        )

    def perform_create(self, serializer):
        """Associate the schedule visit with the maintenance contract"""
        maintenance_contract = self.get_maintenance_contract()
        serializer.save(maintenance_contract=maintenance_contract)


class MaintenanceContractNoteViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet for managing notes on maintenance contracts.
    Allows creating and listing notes for a specific maintenance contract.

    Endpoints:
    - GET  /api/v1/maintenance-contracts/{maintenance_contract_pk}/notes/
    - POST /api/v1/maintenance-contracts/{maintenance_contract_pk}/notes/
    """

    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        maintenance_contract_id = self.kwargs["maintenance_contract_pk"]
        return MaintenanceContractNote.objects.filter(
            maintenance_contract_id=maintenance_contract_id
        ).select_related("maintenance_contract")

    def get_serializer_class(self):
        if self.action == "create":
            return MaintenanceContractNoteCreateSerializer
        return MaintenanceContractNoteSerializer

    def get_maintenance_contract(self):
        """Get the maintenance contract for this note"""
        return get_object_or_404(
            MaintenanceContract, pk=self.kwargs["maintenance_contract_pk"]
        )

    def perform_create(self, serializer):
        """Associate the note with the maintenance contract"""
        maintenance_contract = self.get_maintenance_contract()
        serializer.save(maintenance_contract=maintenance_contract)


class MaintenanceVisitViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = MaintenanceVisit.objects.select_related(
        "maintenance_contract__contract__client",
        "maintenance",
        "client",
        "schedule_visit",
    ).all()
    serializer_class = MaintenanceVisitListSerializer
    permission_classes = [IsAuthenticated]
    filterset_class = MaintenanceVisitFilter
    search_fields = [
        "maintenance_contract__contract__contract_number",
        "maintenance_contract__subscription__subscription_no",
        # ✅ الحقول الجديدة (عبر maintenance_contract)
        "maintenance_contract__client_name",
        "maintenance_contract__client_phone",
        "maintenance_contract__region",
        "maintenance_contract__address",
    ]


class MaintenanceVisitCreateViewSet(mixins.CreateModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsMaintenanceUser]
    serializer_class = MaintenanceVisitCreateSerializer

    def get_queryset(self):
        maintenance_contract_id = self.kwargs["maintenance_contract_pk"]
        return MaintenanceVisit.objects.filter(
            maintenance_contract_id=maintenance_contract_id
        )

    def get_maintenance_contract(self):
        return get_object_or_404(
            MaintenanceContract, pk=self.kwargs["maintenance_contract_pk"]
        )


class ContractNoteViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    parser_classes = [MultiPartParser, JSONParser]
    permission_classes = [IsAuthenticated]
    filterset_class = ContractNoteFilter

    def get_queryset(self):
        contract_id = self.kwargs["contract_pk"]
        return (
            ContractNote.objects.filter(contract_id=contract_id)
            .select_related(
                "contract__client__sales_rep__branch",
                "contract",
            )
            .prefetch_related("attachments")
        )

    def get_serializer_class(self):
        if self.action == "create":
            return serializers.ContractNoteCreateSerializer
        return serializers.ContractNoteSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["contract_id"] = self.kwargs["contract_pk"]
        return context

    @action(detail=True, methods=["post"], url_path="approve")
    def approve_note(self, request, contract_pk=None, pk=None):
        """
        Approve a contract note.
        Sends email notification to sales rep, team coordinator, and all admins.
        """
        from apps.contracts.email import send_note_approval_notification

        note = self.get_object()

        # Check if already approved or rejected
        if note.is_approved is not None:
            return Response(
                {"error": "Note has already been approved or rejected"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        note.is_approved = True
        note.save(update_fields=["is_approved", "updated_at"])

        # Send approval email
        send_note_approval_notification(note)

        serializer = self.get_serializer(note)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="reject")
    def reject_note(self, request, contract_pk=None, pk=None):
        """
        Reject a contract note with a reason.
        Sends email notification to sales rep, team coordinator, and all admins.
        """
        from apps.contracts.email import send_note_rejection_notification
        from apps.contracts.serializers import RejectNoteSerializer

        serializer = RejectNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        note = self.get_object()

        # Check if already approved or rejected
        if note.is_approved is not None:
            return Response(
                {"error": "Note has already been approved or rejected"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        note.is_approved = False
        note.approval_rejection_reason = serializer.validated_data["rejection_reason"]
        note.save(
            update_fields=["is_approved", "approval_rejection_reason", "updated_at"]
        )

        # Send rejection email
        send_note_rejection_notification(note)

        return Response(self.get_serializer(note).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="execute")
    def execute(self, request, contract_pk=None, pk=None):
        """
        Mark the note as executed and send notifications.
        """
        from apps.contracts.email import send_note_execution_notification

        note = self.get_object()

        # Check if already executed
        if note.is_executed:
            return Response(
                {"error": _("Note is already executed.")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Mark as executed
        note.is_executed = True
        note.save(update_fields=["is_executed", "updated_at"])

        # Send notification email
        send_note_execution_notification(note)

        return Response({"message": _("Note executed successfully.")})


class CostCenterViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = (
        Contract.objects.select_related("client__sales_rep__branch")
        .filter(
            status__in=[
                ContractStatus.STAGE_ONE,
                ContractStatus.PRE_STAGE_TWO,
                ContractStatus.STAGE_TWO,
                ContractStatus.PRE_STAGE_THREE,
                ContractStatus.STAGE_THREE,
                ContractStatus.MAINTENANCE,
                ContractStatus.CLEARED,
            ]
        )
        .all()
    )
    serializer_class = CostCenterSerializer
    filterset_class = CostCenterFilter
    search_fields = [
        "client__full_name_ar",
        "client__full_name_en",
        "client__sales_rep__phone_number",
        "contract_number",
        "client__phone_number",
    ]


class ClearedContractViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet لإدارة العقود في مرحلة خالصة.

    POST /api/v1/contracts/cleared-contracts/
    - إنشاء عقد جديد في مرحلة خالصة مباشرة
    - المطلوب فقط: client_name (اسم العميل)

    GET /api/v1/contracts/cleared-contracts/
    - عرض جميع العقود في مرحلة خالصة
    """

    # permission_classes = [IsAuthenticated]
    serializer_class = ClearedContractCreateSerializer
    search_fields = ["client__full_name_ar", "contract_number"]

    def get_queryset(self):
        return (
            Contract.objects.filter(status=ContractStatus.CLEARED)
            .select_related("client", "client__sales_rep", "client__sales_rep__branch")
            .order_by("-created_at")
        )

    def get_serializer_class(self):
        if self.action == "list":
            return CostCenterSerializer
        return ClearedContractCreateSerializer


class ContractExchangeTransactionViewSet(
    mixins.ListModelMixin, viewsets.GenericViewSet
):
    serializer_class = ExchangeTransactionContractSerializer
    filterset_class = ExchangeTransactionContractFilter
    search_fields = ["reference_number"]

    def get_queryset(self):
        contract_id = self.kwargs["contract_pk"]
        return Transaction.objects.filter(
            transaction_type="exchange", contract_id=contract_id
        )


class CostCenterReportView(APIView):
    """
    API view for generating cost center reports for contracts.
    Returns an Excel file with all exchange transactions and their costs.

    Endpoint: GET /api/v1/contracts/reports/cost-center/

    Query Parameters:
        - contract_id (required, integer): The contract ID to generate report for

    Returns:
        Excel file with:
        - Report date
        - Contract number
        - Client name
        - Exchange transactions with items:
          * Transaction reference number and date
          * Created by user name
          * Items with product name, code, unit, quantity
          * Cost per unit and total cost

    Example:
        GET /api/v1/contracts/reports/cost-center/?contract_id=26
    """

    # permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Cost Center Report",
        description="Generate Excel report for cost center with exchange transactions and their costs",
        tags=["Reports - Contracts"],
        parameters=[
            OpenApiParameter(
                name="contract_id",
                description="The contract ID to generate report for",
                required=True,
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="from_date",
                description="Start date for filtering transactions (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="to_date",
                description="End date for filtering transactions (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
        ],
    )
    def get(self, request: Request, *args, **kwargs) -> HttpResponse:
        """
        Generate cost center report for a contract.
        Query params:
            - contract_id: The contract ID to generate report for (required)
            - from_date: Start date filter (optional)
            - to_date: End date filter (optional)
        """
        contract_id = request.query_params.get("contract_id")
        from_date = request.query_params.get("from_date")
        to_date = request.query_params.get("to_date")

        # Validate contract_id parameter
        if not contract_id:
            return Response(
                {"detail": "contract_id query parameter is required"}, status=400
            )

        try:
            contract_id = int(contract_id)
        except (ValueError, TypeError):
            return Response(
                {"detail": "contract_id must be a valid integer"}, status=400
            )

        try:
            # Get report data
            report_data = CostCenterReportService.get_cost_center_report(
                contract_id, from_date=from_date, to_date=to_date
            )

            # Generate Excel
            generator = ExcelCostCenterReportGenerator(report_data)
            excel_bytes = generator.generate()

            # Return Excel file
            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = (
                f'attachment; filename="cost_center_report_{report_data.contract_number}.xlsx"'
            )
            return response

        except Contract.DoesNotExist:
            return Response({"detail": "Contract not found"}, status=404)


class MaintenanceContractExportView(APIView):
    """
    API view for generating maintenance contracts Excel export.
    All data sourced exclusively from MaintenanceContract model.
    Optimized for A4 Landscape printing.

    Endpoint: POST /api/v1/contracts/reports/maintenance-contracts/

    Body:
        {
            "ids": [1, 2, 3]  // Array of maintenance contract IDs to export, empty array = all contracts
        }

    Returns:
        Excel file with 7 columns:
        - # (Row Number)
        - اسم العميل (Customer Name)
        - رقم الهاتف (Phone Number)
        - رقم الاشتراك (Maintenance Contract Number)
        - اسم المنطقة (Region Name)
        - اسم الحي (District Name)
        - موعد الزيارة القادمة (Next Visit Date - oldest unexecuted visit)

    Example:
        POST /api/v1/contracts/reports/maintenance-contracts/
        Body: {"ids": [1, 2, 3]}

        POST /api/v1/contracts/reports/maintenance-contracts/
        Body: {"ids": []}  // Export all maintenance contracts
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Maintenance Contracts Export",
        description="Generate Excel export of maintenance contracts. Send maintenance contract IDs in request body. Empty array exports all contracts.",
        tags=["Reports - Contracts"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Array of maintenance contract IDs to export. Empty array = export all contracts",
                        "example": [1, 2, 3],
                    }
                },
                "required": ["ids"],
            }
        },
        responses={
            200: {
                "description": "Excel file with maintenance contracts data",
                "content": {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def post(self, request: Request, *args, **kwargs) -> HttpResponse:
        """
        Generate maintenance contracts export based on provided IDs.
        """
        from datetime import datetime

        try:
            # Get IDs from request body
            ids = request.data.get("ids", [])

            # Validate that ids is a list
            if not isinstance(ids, list):
                return HttpResponse(
                    "Invalid request: 'ids' must be an array",
                    status=400,
                    content_type="text/plain",
                )

            # Get base queryset
            queryset = MaintenanceContract.objects.all()

            # Filter by IDs if provided (empty array = all contracts)
            if ids:
                queryset = queryset.filter(id__in=ids)

            # Get report data from service
            report_data = (
                MaintenanceContractExportService.get_maintenance_contracts_export(
                    queryset
                )
            )

            # Generate Excel
            generator = ExcelMaintenanceContractExportGenerator(report_data)
            excel_bytes = generator.generate()

            # Return Excel file
            timestamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
            filename = f"maintenance_contracts_export_{timestamp}.xlsx"

            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
            return response

        except Exception as e:
            return Response({"detail": f"Error generating report: {e!s}"}, status=500)


class OverdueMaintenanceContractExportView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Overdue Maintenance Contracts Export",
        description="Generate Excel export of overdue maintenance contracts. Send IDs in request body. Empty array exports all overdue contracts.",
        tags=["Reports - Contracts"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Array of maintenance contract IDs to export. Empty array = export all overdue contracts",
                        "example": [1, 2, 3],
                    }
                },
                "required": ["ids"],
            }
        },
        responses={
            200: {
                "description": "Excel file with overdue maintenance contracts data",
                "content": {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def post(self, request, *args, **kwargs):
        from datetime import datetime

        try:
            ids = request.data.get("ids", [])

            if not isinstance(ids, list):
                return HttpResponse(
                    "Invalid request: 'ids' must be an array",
                    status=400,
                    content_type="text/plain",
                )

            today = timezone.now().date()

            last_completion_date = Subquery(
                ScheduleVisit.objects.filter(
                    maintenance_contract=OuterRef("pk"),
                    completion_date__isnull=False,
                )
                .order_by("-completion_date")
                .values("completion_date")[:1]
            )

            has_pending_visit = Exists(
                ScheduleVisit.objects.filter(
                    maintenance_contract=OuterRef("pk"),
                    completion_date__isnull=True,
                )
            )

            has_any_schedule = Exists(
                ScheduleVisit.objects.filter(
                    maintenance_contract=OuterRef("pk"),
                )
            )

            has_completed_visit = Exists(
                ScheduleVisit.objects.filter(
                    maintenance_contract=OuterRef("pk"),
                    completion_date__isnull=False,
                )
            )

            earliest_overdue = Subquery(
                ScheduleVisit.objects.filter(
                    maintenance_contract=OuterRef("pk"),
                    visit_date__lte=today,
                    completion_date__isnull=True,
                )
                .order_by("visit_date")
                .values("visit_date")[:1]
            )

            no_schedule_overdue = Q(
                has_pending_visit=False,
                has_any_schedule=True,
                last_completed_date__isnull=False,
                end_date__gte=today,
            ) & (
                Q(
                    visit_frequency_months=1,
                    last_completed_date__lt=today - timedelta(days=30),
                )
                | Q(
                    visit_frequency_months=2,
                    last_completed_date__lt=today - timedelta(days=60),
                )
                | Q(
                    visit_frequency_months=3,
                    last_completed_date__lt=today - timedelta(days=90),
                )
            )

            queryset = (
                MaintenanceContract.objects.filter(is_active=True)
                .annotate(
                    overdue_visits_count=Count(
                        "schedule_visits",
                        filter=Q(
                            schedule_visits__visit_date__lte=today,
                            schedule_visits__completion_date__isnull=True,
                        ),
                    ),
                    last_completed_date=last_completion_date,
                    has_pending_visit=has_pending_visit,
                    has_any_schedule=has_any_schedule,
                    has_completed_visit=has_completed_visit,
                    earliest_overdue_date=earliest_overdue,
                )
                .exclude(contract__is_imported=True, has_completed_visit=False)
                .filter(
                    Q(overdue_visits_count__gt=0, end_date__gte=today)
                    | no_schedule_overdue
                )
                .distinct()
                .select_related("district")
                .order_by(
                    "-overdue_visits_count", "earliest_overdue_date", "-created_at"
                )
            )

            if ids:
                queryset = queryset.filter(id__in=ids)

            report_data = (
                MaintenanceContractExportService.get_maintenance_contracts_export(
                    queryset
                )
            )
            generator = ExcelMaintenanceContractExportGenerator(report_data)
            excel_bytes = generator.generate()

            timestamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
            filename = f"overdue_maintenance_contracts_{timestamp}.xlsx"

            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
            return response

        except Exception as e:
            return Response({"detail": f"Error generating report: {e!s}"}, status=500)


class ScheduleVisitsReportView(APIView):
    """
    API view for generating a PDF report of schedule visits for a maintenance contract.

    Endpoint: POST /api/v1/contracts/reports/schedule-visits/

    Body:
        {
            "maintenance_contract_id": 1,
            "ids": [1, 2, 3]
        }

    Returns:
        PDF file with schedule visits report including client info and visit statuses.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Schedule Visits PDF Report",
        description="Generate PDF report of schedule visits for a maintenance contract.",
        tags=["Reports - Contracts"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "maintenance_contract_id": {
                        "type": "integer",
                        "description": "Maintenance contract ID",
                        "example": 1,
                    },
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Array of schedule visit IDs to include in report",
                        "example": [1, 2, 3],
                    },
                },
                "required": ["maintenance_contract_id", "ids"],
            }
        },
        responses={
            200: {
                "description": "PDF file with schedule visits report",
                "content": {
                    "application/pdf": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def post(self, request, *args, **kwargs):
        from datetime import datetime

        from apps.contracts.pdf_schedule_visits_report_service import (
            generate_schedule_visits_report,
        )

        try:
            maintenance_contract_id = request.data.get("maintenance_contract_id")
            ids = request.data.get("ids", [])

            if not maintenance_contract_id:
                return Response(
                    {"detail": "maintenance_contract_id is required"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not isinstance(ids, list) or not ids:
                return Response(
                    {"detail": "ids must be a non-empty array"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            pdf_bytes = generate_schedule_visits_report(
                maintenance_contract_id, ids
            )

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"schedule_visits_report_{timestamp}.pdf"

            response = HttpResponse(
                pdf_bytes,
                content_type="application/pdf",
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
            return response

        except MaintenanceContract.DoesNotExist:
            return Response(
                {"detail": "Maintenance contract not found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return Response(
                {"detail": f"Error generating report: {e!s}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class CompletionVisitsReportView(APIView):
    """
    API view for generating a PDF report of completed (executed) visits for a maintenance contract.

    Endpoint: POST /api/v1/contracts/reports/completion-visits/

    Body:
        {
            "maintenance_contract_id": 1,
            "ids": [1, 2, 3]
        }

    Returns:
        PDF file with completion visits report including client info and visit details.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Completion Visits PDF Report",
        description="Generate PDF report of completed visits for a maintenance contract.",
        tags=["Reports - Contracts"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "maintenance_contract_id": {
                        "type": "integer",
                        "description": "Maintenance contract ID",
                        "example": 1,
                    },
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Array of MaintenanceVisit IDs to include in report",
                        "example": [1, 2, 3],
                    },
                },
                "required": ["maintenance_contract_id", "ids"],
            }
        },
        responses={
            200: {
                "description": "PDF file with completion visits report",
                "content": {
                    "application/pdf": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def post(self, request, *args, **kwargs):
        from datetime import datetime

        from apps.contracts.pdf_completion_visits_report_service import (
            generate_completion_visits_report,
        )

        try:
            maintenance_contract_id = request.data.get("maintenance_contract_id")
            ids = request.data.get("ids", [])

            if not maintenance_contract_id:
                return Response(
                    {"detail": "maintenance_contract_id is required"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not isinstance(ids, list) or not ids:
                return Response(
                    {"detail": "ids must be a non-empty array"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            pdf_bytes = generate_completion_visits_report(
                maintenance_contract_id, ids
            )

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"completion_visits_report_{timestamp}.pdf"

            response = HttpResponse(
                pdf_bytes,
                content_type="application/pdf",
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
            return response

        except MaintenanceContract.DoesNotExist:
            return Response(
                {"detail": "Maintenance contract not found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return Response(
                {"detail": f"Error generating report: {e!s}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class ContractExportView(APIView):
    """
    API view for generating contracts Excel export.
    Returns an Excel file with all contract information.

    Endpoint: POST /api/v1/contracts/reports/contracts/

    Body:
        {
            "ids": [1, 2, 3]  // Array of contract IDs to export, empty array = all contracts
        }

    Returns:
        Excel file with 12 columns:
        - Client: ID, Name, Phone
        - Contract: ID, Number, Date, Status (Arabic), City, Region
        - Sales Rep: ID, Name, Phone

    Example:
        POST /api/v1/contracts/reports/contracts/
        Body: {"ids": [1, 2, 3]}

        POST /api/v1/contracts/reports/contracts/
        Body: {"ids": []}  // Export all contracts
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Contracts Export",
        description="Generate Excel export of contracts with all details. Send contract IDs in request body. Empty array exports all contracts.",
        tags=["Reports - Contracts"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Array of contract IDs to export. Empty array = export all contracts",
                        "example": [1, 2, 3],
                    }
                },
                "required": ["ids"],
            }
        },
        responses={
            200: {
                "description": "Excel file with contracts data",
                "content": {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def post(self, request: Request, *args, **kwargs) -> HttpResponse:
        """
        Generate contracts export based on provided IDs.
        """
        from datetime import datetime

        try:
            # Get IDs from request body
            ids = request.data.get("ids", [])

            # Validate that ids is a list
            if not isinstance(ids, list):
                return HttpResponse(
                    "Invalid request: 'ids' must be an array",
                    status=400,
                    content_type="text/plain",
                )

            # Get base queryset
            queryset = Contract.objects.filter(is_imported=False)

            # Filter by IDs if provided (empty array = all contracts)
            if ids:
                queryset = queryset.filter(id__in=ids)

            # Get report data from service
            report_data = ContractExportService.get_contracts_export(queryset)

            # Generate Excel
            generator = ExcelContractExportGenerator(report_data)
            excel_bytes = generator.generate()

            # Return Excel file
            timestamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
            filename = f"contracts_export_{timestamp}.xlsx"

            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
            return response

        except Exception as e:
            return Response({"detail": f"Error generating report: {e!s}"}, status=500)


class ContractReminderViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """ViewSet for managing contract reminders."""

    permission_classes = [IsAuthenticated]
    serializer_class = ContractReminderSerializer

    def get_queryset(self):
        """Return reminders only for contracts the user has access to."""
        from apps.core.constants import UserRole

        contract_id = self.kwargs["contract_pk"]

        # Filter by contracts the user has access to (only for sales team)
        if self.request.user.role in [UserRole.SALES_REP, UserRole.SALES_COORD]:
            accessible_contracts = Contract.objects.for_user(
                self.request.user
            ).values_list("id", flat=True)
            return ContractReminder.objects.filter(
                contract_id=contract_id, contract_id__in=accessible_contracts
            )
        return ContractReminder.objects.filter(contract_id=contract_id)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["contract_id"] = self.kwargs["contract_pk"]
        return context


class ManufacturingRequestViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """
    إدارة طلبات التصنيع

    Flow:
    1. إنشاء الطلب → is_approved=None, is_rejected=None, is_executed=None
    2. قبول الطلب (approve) → is_approved=True
    3. تنفيذ الطلب (execute) - بعد القبول فقط → is_executed=True
    4. رفض الطلب (reject) → is_rejected=True

    Endpoints:
    - GET    /manufacturing-requests/
    - GET    /manufacturing-requests/{id}/
    - POST   /manufacturing-requests/  (إنشاء من طلب مرحلي معتمد)
    - POST   /manufacturing-requests/{id}/approve/
    - POST   /manufacturing-requests/{id}/execute/  (يتطلب قبول أولاً)
    - POST   /manufacturing-requests/{id}/reject/
    - GET    /manufacturing-requests/executed-report/

    Filters:
    - is_approved: true/false/null
    - is_rejected: true/false/null
    - is_executed: true/false/null
    - branch: ID
    - transition_type: stage_one/stage_two/...
    - created_at_after/created_at_before
    - responsed_at_after/responsed_at_before
    """

    parser_classes = [MultiPartParser, JSONParser]
    permission_classes = [IsAuthenticated]
    filterset_class = ManufacturingRequestFilter
    filter_backends = [DjangoFilterBackend, SearchFilter]
    search_fields = [
        "contract__contract_number",
        "contract__client__full_name_ar",
        "contract__client__full_name_en",
        "action",
    ]

    def get_queryset(self):
        """فلترة بناءً على دور المستخدم"""
        from apps.core.constants import UserRole

        queryset = ManufacturingRequest.objects.select_related(
            "contract__client__sales_rep__branch",
            "stage_transition_request",
            "created_by",
            "responsed_by",
        ).prefetch_related("attachments")

        user = self.request.user

        if user.role == UserRole.SALES_REP:
            return queryset.filter(contract__client__sales_rep=user).order_by(
                "is_read_by_sales_rep",  # ✅ غير المقروءة أولاً
                "-created_at",
            )
        if user.role == UserRole.SALES_COORD:
            return queryset.filter(
                contract__client__sales_rep__team_member__team__coordinator=user
            ).order_by(
                "-created_at",
            )

        # Admin, Accountant, Factory Manager: pending approval first, then pending execution
        return queryset.order_by(
            "-created_at",
        )

    def get_serializer_class(self):
        if self.action == "create":
            return serializers.ManufacturingRequestCreateSerializer
        return serializers.ManufacturingRequestSerializer

    @action(detail=True, methods=["post"], url_path="mark-read")
    def mark_read(self, request, pk=None):
        """تحديد طلب التصنيع كمقروء"""
        from apps.core.constants import UserRole

        mfg_request = self.get_object()

        if request.user.role == UserRole.SALES_REP:
            if mfg_request.contract.client.sales_rep == request.user:
                mfg_request.is_read_by_sales_rep = True
                mfg_request.save(update_fields=["is_read_by_sales_rep"])
                return Response({"message": "تم تحديد الطلب كمقروء"})
            else:
                return Response(
                    {"error": "لا يمكنك تحديد هذا الطلب كمقروء"},
                    status=status.HTTP_403_FORBIDDEN,
                )

        return Response({"message": "تم تحديد الطلب كمقروء"})

    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, pk=None):
        """قبول طلب التصنيع (مدير المصنع فقط)"""
        from apps.core.constants import UserRole

        mfg_request = self.get_object()

        # Permission check
        if request.user.role not in [UserRole.ADMIN, UserRole.FACTORY_MANAGER]:
            return Response(
                {"error": "مدير المصنع فقط يمكنه قبول طلبات التصنيع"},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            ManufacturingRequestService.approve_request(mfg_request, request.user)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {"message": "تم قبول طلب التصنيع بنجاح"}, status=status.HTTP_200_OK
        )

    @action(detail=True, methods=["post"], url_path="execute")
    def execute(self, request, pk=None):
        """تنفيذ طلب التصنيع (مدير المصنع فقط) - يجب قبول الطلب أولاً"""
        from apps.core.constants import UserRole

        mfg_request = self.get_object()

        # Permission check
        if request.user.role not in [UserRole.ADMIN, UserRole.FACTORY_MANAGER]:
            return Response(
                {"error": "مدير المصنع فقط يمكنه تنفيذ طلبات التصنيع"},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            ManufacturingRequestService.execute_request(mfg_request, request.user)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {"message": "تم تنفيذ طلب التصنيع بنجاح"}, status=status.HTTP_200_OK
        )

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, pk=None):
        """رفض طلب التصنيع (مدير المصنع فقط)"""
        from apps.core.constants import UserRole

        mfg_request = self.get_object()

        # Permission check
        if request.user.role not in [UserRole.ADMIN, UserRole.FACTORY_MANAGER]:
            return Response(
                {"error": "مدير المصنع فقط يمكنه رفض طلبات التصنيع"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = serializers.RejectManufacturingRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            ManufacturingRequestService.reject_request(
                mfg_request,
                serializer.validated_data["rejection_reason"],
                request.user,
            )
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"message": "تم رفض طلب التصنيع"}, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="create-by-transition")
    def create_by_transition(self, request):
        """
        إنشاء طلب تصنيع بواسطة contract_id و transition_type

        POST /manufacturing-requests/create-by-transition/
        {
            "contract_id": 123,
            "transition_type": "stage_two",
            "action": "...",
            "description": "...",
            "attachments": [...]
        }

        النظام يجلب آخر طلب مرحلي مقبول لهذا العقد ونوع المرحلة تلقائياً
        """
        serializer = serializers.ManufacturingRequestByTransitionTypeSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        mfg_request = serializer.save()

        return Response(
            serializers.ManufacturingRequestSerializer(mfg_request).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["get"], url_path="executed-report")
    def executed_report(self, request):
        """
        تقرير الطلبات المنفذة لمدير المصنع (Excel)

        Query Params:
        - executed_at_from: تاريخ البداية (YYYY-MM-DD)
        - executed_at_to: تاريخ النهاية (YYYY-MM-DD)
        - transition_type: نوع أو أنواع الطلبات (مفصولة بفاصلة)
        مثال: transition_type=stage_one,stage_two

        Returns: Excel file with:
        - اسم العميل
        - اسم المندوب
        - رقم العقد
        - المرحلة المنجزة
        - تاريخ التنفيذ
        """
        from apps.contracts.report_services import (
            ExecutedManufacturingReportService,
            ExcelExecutedManufacturingReportGenerator,
        )
        from apps.core.constants import UserRole

        # Permission check
        if request.user.role not in [
            UserRole.ADMIN,
            UserRole.ACCOUNTANT,
            UserRole.FACTORY_MANAGER,
        ]:
            return Response(
                {"error": "مدير المصنع فقط يمكنه تصدير تقرير الطلبات المنفذة"},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Get executed requests
        queryset = ManufacturingRequest.objects.filter(is_executed=True)

        # Apply date filters
        from_date = request.query_params.get("executed_at_from")
        to_date = request.query_params.get("executed_at_to")

        if from_date:
            queryset = queryset.filter(executed_at__date__gte=from_date)
        if to_date:
            queryset = queryset.filter(executed_at__date__lte=to_date)

        # Apply transition type filter (supports multiple values)
        transition_types = request.query_params.get("transition_type")
        if transition_types:
            # تحويل القيم المفصولة بفاصلة إلى قائمة
            types_list = [t.strip() for t in transition_types.split(",") if t.strip()]

            # التحقق من صحة القيم
            valid_types = [
                "stage_one",
                "stage_two",
                "stage_three",
                "stage_one_two",
                "stage_two_three",
                "stage_one_two_three",
            ]

            # فلترة القيم الصحيحة فقط
            valid_selected = [t for t in types_list if t in valid_types]

            if valid_selected:
                queryset = queryset.filter(
                    stage_transition_request__transition_type__in=valid_selected
                )

        queryset = queryset.order_by("-executed_at")

        # Generate report
        report_data = (
            ExecutedManufacturingReportService.get_executed_manufacturing_report(
                queryset, from_date, to_date
            )
        )

        # Generate Excel
        generator = ExcelExecutedManufacturingReportGenerator(report_data)
        excel_bytes = generator.generate()

        # Return Excel file
        response = HttpResponse(
            excel_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = (
            'attachment; filename="executed_manufacturing_report.xlsx"'
        )
        return response


class StageContractViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet للعقود في المراحل:
    - Pre-Stage Two (ما قبل المرحلة الثانية)
    - Pre-Stage Three (ما قبل المرحلة الثالثة)
    - Pre-Maintenance (ما قبل الصيانة)

    GET /api/v1/contracts/stage-contracts/
    GET /api/v1/contracts/stage-contracts/{id}/

    Query Parameters:
    - status: filter by specific status (pre_stage_two, pre_stage_three, pre_maintenance)
    - city: filter by city (partial match)
    - region: filter by region (partial match)
    - creating_date_from: filter by start date
    - creating_date_to: filter by end date
    - branch: filter by branch ID
    - sales_rep: filter by sales rep ID
    - search: search by contract_number or client name
    """

    # permission_classes = [IsAuthenticated]
    serializer_class = StageContractSerializer  # من الـ serializers.py
    filterset_class = StageContractFilter  # من الـ filters.py
    search_fields = [
        "contract_number",
        "client__full_name_ar",
        "client__full_name_en",
        "client__phone_number",
    ]

    # المراحل المسموح بها في هذا الـ API
    ALLOWED_STAGES = [
        ContractStatus.PRE_STAGE_TWO,
        ContractStatus.PRE_STAGE_THREE,
        ContractStatus.PRE_MAINTENANCE,
    ]

    def get_queryset(self):
        """
        إرجاع العقود في المراحل المحددة فقط
        """
        return (
            Contract.objects.filter(status__in=self.ALLOWED_STAGES)
            .select_related(
                "client",
                "client__sales_rep",
                "client__sales_rep__branch",
            )
            .prefetch_related(
                Prefetch(
                    "stage_transition_requests",
                    queryset=StageTransitionRequest.objects.select_related(
                        "created_by", "responsed_by"
                    ).order_by("-created_at"),
                )
            )
            .order_by("-updated_at")
        )


class AllStageTransitionsViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet لجميع طلبات النقل المرحلي (لجميع العقود)

    GET /api/v1/stage-transitions/
    GET /api/v1/stage-transitions/{id}/

    Query Parameters:
    - transition_type: filter by transition type
    - is_approved: filter by approval status (true/false/null)
    - created_at_from: filter by start date
    - created_at_to: filter by end date
    - branch: filter by branch ID
    - search: search by contract_number or client name
    """

    permission_classes = [IsAuthenticated]
    filterset_class = StageTransitionRequestFilter
    serializer_class = serializers.StageTransitionRequestSerializer
    search_fields = [
        "contract__contract_number",
        "contract__client__full_name_ar",
        "contract__client__full_name_en",
    ]

    def get_queryset(self):
        from apps.core.constants import UserRole

        manufacturing_requests_qs = (
            ManufacturingRequest.objects.select_related("created_by", "responsed_by")
            .prefetch_related("attachments")
            .order_by("-created_at")
        )

        # ✅ Queryset مُحسّن بدون فلتر (للمندوب والمنسق)
        optimized_queryset = StageTransitionRequest.objects.select_related(
            "contract__client__sales_rep__branch",
            "created_by",
            "responsed_by",
        ).prefetch_related(
            "attachments",
            Prefetch("manufacturing_requests", queryset=manufacturing_requests_qs),
        )

        # ✅ فقط المعلقة (is_approved=None) للمحاسب والأدمن
        pending_queryset = optimized_queryset.filter(is_approved__isnull=True)

        user = self.request.user

        # المحاسب/الأدمن: فقط المعلقة (للمعالجة)
        if user.role in [UserRole.ACCOUNTANT, UserRole.ADMIN]:
            return pending_queryset.order_by(
                F("responsed_at").asc(nulls_first=True),
                "-created_at",
            )

        # ✅ المندوب: كل طلباته (معلقة + مقبولة + مرفوضة)
        if user.role == UserRole.SALES_REP:
            return optimized_queryset.filter(contract__client__sales_rep=user).order_by(
                "is_read_by_sales_rep",  # غير المقروءة أولاً
                "-created_at",
            )

        # ✅ المنسق: كل طلبات فريقه (معلقة + مقبولة + مرفوضة)
        if user.role == UserRole.SALES_COORD:
            return optimized_queryset.filter(
                contract__client__sales_rep__team_member__team__coordinator=user
            ).order_by(
                "is_read_by_sales_rep",  # غير المقروءة أولاً
                "-created_at",
            )

        return pending_queryset.order_by("-created_at")


class StageTransitionRequestViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    إدارة طلبات النقل المرحلي لعقد محدد

    Endpoints:
    - POST   /contracts/{contract_pk}/stage-transitions/
    - GET    /contracts/{contract_pk}/stage-transitions/
    - GET    /contracts/{contract_pk}/stage-transitions/{id}/
    - POST   /contracts/{contract_pk}/stage-transitions/{id}/approve/
    - POST   /contracts/{contract_pk}/stage-transitions/{id}/reject/
    """

    parser_classes = [MultiPartParser, JSONParser]
    permission_classes = [IsAuthenticated]
    filterset_class = StageTransitionRequestFilter

    def get_queryset(self):
        contract_id = self.kwargs["contract_pk"]

        # Optimized manufacturing_requests queryset
        manufacturing_requests_qs = (
            ManufacturingRequest.objects.select_related("created_by", "responsed_by")
            .prefetch_related("attachments")
            .order_by("-created_at")
        )

        return (
            StageTransitionRequest.objects.filter(contract_id=contract_id)
            .select_related(
                "contract__client__sales_rep__branch",
                "created_by",
                "responsed_by",
            )
            .prefetch_related(
                "attachments",
                Prefetch("manufacturing_requests", queryset=manufacturing_requests_qs),
            )
            .order_by("-created_at")
        )

    def get_serializer_class(self):
        if self.action == "create":
            return serializers.StageTransitionRequestCreateSerializer
        return serializers.StageTransitionRequestSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["contract"] = get_object_or_404(Contract, pk=self.kwargs["contract_pk"])
        return context

    @action(detail=True, methods=["post"], url_path="mark-read")
    def mark_read(self, request, contract_pk=None, pk=None):
        """تحديد الطلب كمقروء (للمندوب فقط)"""
        from apps.core.constants import UserRole

        str_request = self.get_object()

        # ✅ تحقق إن المستخدم هو المندوب صاحب العقد
        if request.user.role == UserRole.SALES_REP:
            if str_request.contract.client.sales_rep == request.user:
                str_request.is_read_by_sales_rep = True
                str_request.save(update_fields=["is_read_by_sales_rep"])
                return Response({"message": "تم تحديد الطلب كمقروء"})
            else:
                return Response(
                    {"error": "لا يمكنك تحديد هذا الطلب كمقروء"},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # المنسق أو الأدمن
        str_request.is_read_by_sales_rep = True
        str_request.save(update_fields=["is_read_by_sales_rep"])
        return Response({"message": "تم تحديد الطلب كمقروء"})

    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, contract_pk=None, pk=None):
        """اعتماد طلب النقل المرحلي (المحاسبون فقط)"""
        from apps.core.constants import UserRole

        str_request = self.get_object()

        # Permission check
        if request.user.role not in [UserRole.ADMIN, UserRole.ACCOUNTANT]:
            return Response(
                {"error": "المحاسبون فقط يمكنهم اعتماد طلبات النقل المرحلي"},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            StageTransitionService.approve_transition(str_request, request.user)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            self.get_serializer(str_request).data, status=status.HTTP_200_OK
        )

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, contract_pk=None, pk=None):
        """رفض طلب النقل المرحلي (المحاسبون فقط)"""
        from apps.core.constants import UserRole

        str_request = self.get_object()

        # Permission check
        if request.user.role not in [UserRole.ADMIN, UserRole.ACCOUNTANT]:
            return Response(
                {"error": "المحاسبون فقط يمكنهم رفض طلبات النقل المرحلي"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = serializers.RejectStageTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            StageTransitionService.reject_transition(
                str_request,
                serializer.validated_data["rejection_reason"],
                request.user,
            )
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            self.get_serializer(str_request).data, status=status.HTTP_200_OK
        )


class UnreadAndPendingCountsView(APIView):
    """عدد الطلبات المهمة لكل دور"""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.contracts.models import ElevatorMaintenanceTransferRequest
        from apps.core.constants import UserRole

        user = request.user

        stage_transitions_count = 0
        manufacturing_count = 0
        maintenance_transfer_count = 0
        new_maintenance_contracts_count = 0
        unread_payments_count = 0

        # المندوب
        if user.role == UserRole.SALES_REP:
            stage_transitions_count = StageTransitionRequest.objects.filter(
                contract__client__sales_rep=user,
                is_read_by_sales_rep=False,
            ).count()

            manufacturing_count = ManufacturingRequest.objects.filter(
                contract__client__sales_rep=user,
                is_read_by_sales_rep=False,
            ).count()

            maintenance_transfer_count = (
                ElevatorMaintenanceTransferRequest.objects.filter(
                    contract__client__sales_rep=user,
                    is_read_by_sales_rep=False,
                ).count()
            )

        # المنسق
        elif user.role == UserRole.SALES_COORD:
            team_filter = Q(
                contract__client__sales_rep__team_member__team__coordinator=user
            )

            stage_transitions_count = StageTransitionRequest.objects.filter(
                team_filter,
                is_read_by_sales_rep=False,
            ).count()

            manufacturing_count = ManufacturingRequest.objects.filter(
                team_filter,
                is_read_by_sales_rep=False,
            ).count()

            maintenance_transfer_count = (
                ElevatorMaintenanceTransferRequest.objects.filter(
                    team_filter,
                    is_read_by_sales_rep=False,
                ).count()
            )

        # المحاسب/الأدمن ✅ دمجنا الـ elif المكررة هون
        elif user.role in [UserRole.ACCOUNTANT, UserRole.ADMIN]:
            stage_transitions_count = StageTransitionRequest.objects.filter(
                is_approved__isnull=True,
            ).count()

            maintenance_transfer_count = (
                ElevatorMaintenanceTransferRequest.objects.filter(
                    is_approved__isnull=True,
                ).count()
            )

            unread_payments_count = Payment.objects.filter(
                is_read_by_accountant=False,
            ).count()

        # مدير المصنع
        elif user.role == UserRole.FACTORY_MANAGER:
            manufacturing_count = ManufacturingRequest.objects.filter(
                is_approved__isnull=True,
                is_rejected__isnull=True,
            ).count()

        # مدير الصيانة
        elif user.role == UserRole.MAINTENANCE_MANAGER:
            new_maintenance_contracts_count = MaintenanceContract.objects.filter(
                transfer_request__isnull=False,
                is_active=True,
                is_data_complete=False,
            ).count()

        return Response(
            {
                "stage_transitions": stage_transitions_count,
                "manufacturing_requests": manufacturing_count,
                "maintenance_transfers": maintenance_transfer_count,
                "new_maintenance_contracts": new_maintenance_contracts_count,
                "unread_payments": unread_payments_count,
                "total": (
                    stage_transitions_count
                    + manufacturing_count
                    + maintenance_transfer_count
                    + new_maintenance_contracts_count
                    + unread_payments_count
                ),
            }
        )


class ElevatorMaintenanceTransferRequestViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet لطلبات نقل المصاعد للصيانة

    GET  /api/v1/contracts/{contract_pk}/transfer-requests/      - قائمة طلبات النقل للعقد
    POST /api/v1/contracts/{contract_pk}/transfer-requests/      - إنشاء طلب نقل جديد
    GET  /api/v1/contracts/{contract_pk}/transfer-requests/{id}/ - تفاصيل طلب نقل
    POST /api/v1/contracts/{contract_pk}/transfer-requests/{id}/approve/ - موافقة
    POST /api/v1/contracts/{contract_pk}/transfer-requests/{id}/reject/  - رفض
    """

    from rest_framework.parsers import MultiPartParser, FormParser

    parser_classes = [MultiPartParser, FormParser, JSONParser]
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        from apps.contracts.models import ElevatorMaintenanceTransferRequest

        contract_id = self.kwargs.get("contract_pk")
        return (
            ElevatorMaintenanceTransferRequest.objects.filter(contract_id=contract_id)
            .select_related(
                "elevator",
                "contract__client",
                "created_by",
                "responsed_by",
                "maintenance_contract",
            )
            .order_by("-created_at")
        )

    def get_serializer_class(self):
        if self.action == "create":
            return serializers.ElevatorMaintenanceTransferRequestCreateSerializer
        return serializers.ElevatorMaintenanceTransferRequestSerializer

    def get_serializer_context(self):
        """إضافة contract و attachments للـ context"""
        context = super().get_serializer_context()

        # إضافة العقد
        contract_pk = self.kwargs.get("contract_pk")
        if contract_pk:
            context["contract"] = get_object_or_404(Contract, pk=contract_pk)

        # إضافة المرفقات والوصف
        context["attachments"] = self.request.FILES.getlist("attachments")
        context["description"] = self.request.data.get("description", "")

        return context

    def create(self, request, *args, **kwargs):
        contract = get_object_or_404(Contract, pk=self.kwargs["contract_pk"])

        # التحقق من حالة العقد
        if contract.status not in [
            ContractStatus.STAGE_THREE,
            ContractStatus.PRE_MAINTENANCE,
            ContractStatus.MAINTENANCE,
        ]:
            return Response(
                {
                    "error": "يمكن نقل المصاعد من العقود في المرحلة الثالثة أو ما قبل الصيانة أو الصيانة فقط"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ✅ الحصول على الملفات مباشرة من request.FILES
        attachments = request.FILES.getlist("attachments")

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # ✅ تمرير الملفات للـ serializer
        requests = serializer.save()  # ✅ بدون تمرير attachments

        response_serializer = serializers.ElevatorMaintenanceTransferRequestSerializer(
            requests, many=True
        )
        if contract.status == ContractStatus.STAGE_THREE:
            contract.transition_to_status(ContractStatus.PRE_MAINTENANCE)
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="mark-read")
    def mark_read(self, request, contract_pk=None, pk=None):
        """تحديد الطلب كمقروء (للمندوب فقط)"""
        from apps.core.constants import UserRole

        transfer_request = self.get_object()

        if request.user.role == UserRole.SALES_REP:
            if transfer_request.contract.client.sales_rep == request.user:
                transfer_request.is_read_by_sales_rep = True
                transfer_request.save(update_fields=["is_read_by_sales_rep"])
                return Response({"message": "تم تحديد الطلب كمقروء"})
            else:
                return Response(
                    {"error": "لا يمكنك تحديد هذا الطلب كمقروء"},
                    status=status.HTTP_403_FORBIDDEN,
                )

        transfer_request.is_read_by_sales_rep = True
        transfer_request.save(update_fields=["is_read_by_sales_rep"])
        return Response({"message": "تم تحديد الطلب كمقروء"})

    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, contract_pk=None, pk=None):
        """موافقة على طلب نقل المصعد للصيانة"""
        from apps.core.constants import UserRole
        from apps.contracts.services import MaintenanceContractService

        transfer_request = self.get_object()

        # Permission check
        if request.user.role not in [UserRole.ADMIN, UserRole.ACCOUNTANT]:
            return Response(
                {"error": "المحاسبون فقط يمكنهم الموافقة على طلبات النقل"},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            maintenance_contract = MaintenanceContractService.approve_transfer_request(
                transfer_request,
                request.user,
            )
            print(maintenance_contract)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        transfer_request.is_read_by_sales_rep = False
        transfer_request.save(update_fields=["is_read_by_sales_rep"])

        response_data = {
            "transfer_request": serializers.ElevatorMaintenanceTransferRequestSerializer(
                transfer_request
            ).data,
            "maintenance_contract": serializers.MaintenanceContractExtendedSerializer(
                maintenance_contract
            ).data,
        }
        return Response(response_data, status=status.HTTP_200_OK)

    @extend_schema(request=serializers.RejectTransferRequestSerializer)
    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, contract_pk=None, pk=None):
        """رفض طلب نقل المصعد للصيانة"""
        from apps.core.constants import UserRole
        from apps.contracts.services import MaintenanceContractService

        transfer_request = self.get_object()

        if request.user.role not in [UserRole.ADMIN, UserRole.ACCOUNTANT]:
            return Response(
                {"error": "المحاسبون فقط يمكنهم رفض طلبات النقل"},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = serializers.RejectTransferRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            MaintenanceContractService.reject_transfer_request(
                transfer_request,
                serializer.validated_data["rejection_reason"],
                request.user,
            )
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        transfer_request.is_read_by_sales_rep = False
        transfer_request.save(update_fields=["is_read_by_sales_rep"])

        return Response(
            self.get_serializer(transfer_request).data, status=status.HTTP_200_OK
        )


class AllTransferRequestsViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet لجميع طلبات النقل للصيانة

    GET /api/v1/maintenance-transfer-requests/
    GET /api/v1/maintenance-transfer-requests/{id}/
    """

    permission_classes = [IsAuthenticated]
    filterset_class = ElevatorMaintenanceTransferRequestFilter  # أضف هذا
    serializer_class = serializers.ElevatorMaintenanceTransferRequestSerializer
    search_fields = [
        "elevator__elevator_no",
        "contract__contract_number",
        "contract__client__full_name_ar",
        "contract__client__phone_number",
    ]

    def get_queryset(self):
        from apps.contracts.models import ElevatorMaintenanceTransferRequest
        from apps.core.constants import UserRole

        base_queryset = ElevatorMaintenanceTransferRequest.objects.select_related(
            "elevator",
            "contract__client__sales_rep__branch",
            "created_by",
            "responsed_by",
            "maintenance_contract",
        ).prefetch_related("attachments")

        user = self.request.user

        # المحاسب/الأدمن: كل الطلبات، المعلقة أولاً
        if user.role in [UserRole.ACCOUNTANT, UserRole.ADMIN]:
            return base_queryset.order_by(
                F("responsed_at").asc(nulls_first=True),
                "-created_at",
            )

        # المندوب: طلباته فقط، غير المقروءة أولاً
        if user.role == UserRole.SALES_REP:
            return base_queryset.filter(contract__client__sales_rep=user).order_by(
                "is_read_by_sales_rep",  # غير المقروءة أولاً
                "-created_at",
            )

        # المنسق: طلبات فريقه، غير المقروءة أولاً
        if user.role == UserRole.SALES_COORD:
            return base_queryset.filter(
                contract__client__sales_rep__team_member__team__coordinator=user
            ).order_by(
                "is_read_by_sales_rep",
                "-created_at",
            )

        return base_queryset.order_by("-created_at")


class AvailableElevatorsForMaintenanceView(APIView):
    """
    المصاعد المتاحة للنقل للصيانة في عقد معين

    GET /api/v1/contracts/{contract_id}/available-elevators-for-maintenance/

    يستثني:
    - المصاعد التي لها طلب نقل معلق (is_approved=None)
    - المصاعد التي لها عقد صيانة سارٍ (is_active=True)
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, contract_id):
        from apps.contracts.models import (
            ElevatorMaintenanceTransferRequest,
            MaintenanceContract,
        )
        from apps.elevators.models import Elevator
        from apps.elevators.serializers import ElevatorSerializer

        contract = get_object_or_404(Contract, pk=contract_id)

        # المصاعد التي لها طلب معلق
        pending_elevator_ids = ElevatorMaintenanceTransferRequest.objects.filter(
            elevator__contract=contract,
            is_approved__isnull=True,
        ).values_list("elevator_id", flat=True)

        # المصاعد التي لها عقد صيانة سارٍ
        in_maintenance_elevator_ids = MaintenanceContract.objects.filter(
            elevator__contract=contract,
            is_active=True,
        ).values_list("elevator_id", flat=True)

        # استثناء المصاعد غير المتاحة
        excluded_ids = set(pending_elevator_ids) | set(in_maintenance_elevator_ids)

        available_elevators = contract.elevators.exclude(id__in=excluded_ids)

        serializer = ElevatorSerializer(available_elevators, many=True)
        return Response(serializer.data)


#########

#########
#########
from urllib.parse import unquote


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def cities_regions_districts(request):
    """
    كل المدن مع مناطقها وأحيائها — ديناميكي بالكامل من قاعدة البيانات.
    """
    city_region_pairs = (
        MaintenanceContract.objects.exclude(city__in=["", "-", None])
        .exclude(region__in=["", "-", None])
        .values_list("city", "region")
        .distinct()
    )

    city_regions = {}
    for city, region in city_region_pairs:
        city_regions.setdefault(city, set()).add(region)

    districts = District.objects.all().order_by("name")
    districts_by_region = {}
    for d in districts:
        districts_by_region.setdefault(d.region, []).append(
            {"id": d.id, "name": d.name}
        )

    result = []
    for city in sorted(city_regions.keys()):
        regions = []
        for value, label in Region.choices:
            if value in city_regions[city]:
                regions.append(
                    {
                        "value": value,
                        "label": label,
                        "districts": districts_by_region.get(value, []),
                        "districts_count": len(districts_by_region.get(value, [])),
                    }
                )
        result.append({"city": city, "regions": regions})

    return Response(result)


@extend_schema(
    request=serializers.AddDistrictSerializer,
    methods=["POST"],
)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def region_districts(request, region_name):
    """
    GET: أحياء منطقة محددة
    POST: إضافة حي جديد
    """
    region_name = unquote(region_name).strip()

    if not District.objects.filter(region=region_name).exists():
        if region_name not in [v for v, _ in Region.choices]:
            return Response(
                {"error": f"المنطقة '{region_name}' غير موجودة"},
                status=status.HTTP_404_NOT_FOUND,
            )

    if request.method == "GET":
        districts = District.objects.filter(region=region_name).order_by("name")
        serializer = DistrictSerializer(districts, many=True)
        return Response(
            {
                "region": region_name,
                "districts": serializer.data,
                "count": districts.count(),
            }
        )

    # POST
    serializer = serializers.AddDistrictSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    name = serializer.validated_data["name"].strip()

    if District.objects.filter(name=name).exists():
        return Response(
            {"name": [f"الحي '{name}' موجود مسبقاً."]},
            status=status.HTTP_400_BAD_REQUEST,
        )

    district = District.objects.create(name=name, region=region_name)
    return Response(
        {"id": district.id, "name": district.name, "region": district.region},
        status=status.HTTP_201_CREATED,
    )
