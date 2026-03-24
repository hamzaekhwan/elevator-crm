from datetime import datetime

from django.apps import apps
from django.db.models import Prefetch
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clients.filters import ClientFilter
from apps.clients.models import Client, ClientActivity, Reminder
from apps.clients.report_services import ClientExportService, ExcelClientExportGenerator
from apps.clients.serializers import (
    ClientActivityCreateSerializer,
    ClientCreateSerializer,
    ClientListSerializer,
    ClientRetrieveSerializer,
    ClientUpdateSerializer,
    ReminderSerializer,
)
from apps.core.permissions import AllowAnyReadOnly, SalesTeamFilterPermission


Contract = apps.get_model("contracts", "Contract")
MaintenanceVisit = apps.get_model("contracts", "MaintenanceVisit")
StageTransitionRequest = apps.get_model("contracts", "StageTransitionRequest")


class ClientViewSet(viewsets.ModelViewSet):
    permission_classes = [SalesTeamFilterPermission]
    filterset_class = ClientFilter
    search_fields = [
        "full_name_ar",
        "full_name_en",
        "phone_number",
        "contracts__contract_number",
        "quotes__quote_number",
    ]

    def get_queryset(self):
        from apps.core.constants import UserRole

        # Base queryset - filter only for sales team roles
        if self.request.user.role in [UserRole.SALES_REP, UserRole.SALES_COORD]:
            queryset = Client.objects.for_user(self.request.user)
        else:
            queryset = Client.objects.all()

        # Keep existing annotations
        if self.action in ["list", "retrieve"]:
            queryset = queryset.with_reminder_today()
        if self.action == "retrieve":
            queryset = queryset.prefetch_related(
                "reminders",
                "activities",
                "quotes",
                Prefetch(
                    "contracts",
                    queryset=Contract.objects.prefetch_related(
                        Prefetch(
                            "stage_transition_requests",
                            queryset=StageTransitionRequest.objects.select_related(
                                "created_by", "responsed_by"
                            ).order_by("-created_at"),
                        )
                    ),
                ),
                "payments",
                Prefetch(
                    "visits",
                    queryset=MaintenanceVisit.objects.select_related(
                        "maintenance_contract", "maintenance"
                    ),
                ),
            )
        return queryset

    def get_serializer_class(self):
        if self.action in ["list", "search_by_phone"]:
            return ClientListSerializer
        if self.action in ["retrieve", "get_by_phone"]:
            return ClientRetrieveSerializer
        if self.action == "create":
            return ClientCreateSerializer
        return ClientUpdateSerializer

    @action(
        detail=False,
        methods=["get"],
        url_path="by-phone",
        permission_classes=[AllowAnyReadOnly],
    )
    def get_by_phone(self, request):
        """
        Get client details by phone number.
        This endpoint is read-only and accessible to anyone.

        Query Parameters:
            phone_number: The phone number to search for
        """
        phone_number = request.query_params.get("phone_number")

        if not phone_number:
            return Response(
                {"error": "phone_number query parameter is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Search for client by phone number (without user filtering)
        try:
            client = (
                Client.objects.filter(phone_number=phone_number)
                .prefetch_related(
                    "reminders",
                    "activities",
                    "quotes",
                    Prefetch(
                        "contracts",
                        queryset=Contract.objects.prefetch_related(
                            Prefetch(
                                "stage_transition_requests",
                                queryset=StageTransitionRequest.objects.select_related(
                                    "created_by", "responsed_by"
                                ).order_by("-created_at"),
                            )
                        ),
                    ),
                    "payments",
                    Prefetch(
                        "visits",
                        queryset=MaintenanceVisit.objects.select_related(
                            "maintenance_contract", "maintenance"
                        ),
                    ),
                )
                .first()
            )

            if not client:
                return Response(
                    {"error": "Client not found with this phone number"},
                    status=status.HTTP_404_NOT_FOUND,
                )

            serializer = self.get_serializer(client)
            return Response(serializer.data, status=status.HTTP_200_OK)

        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class ClientActivityViewSet(
    mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    parser_classes = [MultiPartParser]
    permission_classes = [SalesTeamFilterPermission]
    serializer_class = ClientActivityCreateSerializer

    def get_queryset(self):
        """Return activities only for clients the user has access to."""
        from apps.core.constants import UserRole

        client_id = self.kwargs["client_pk"]

        # Filter by clients the user has access to (only for sales team)
        if self.request.user.role in [UserRole.SALES_REP, UserRole.SALES_COORD]:
            accessible_clients = Client.objects.for_user(self.request.user).values_list(
                "id", flat=True
            )
            return ClientActivity.objects.filter(
                client_id=client_id, client_id__in=accessible_clients
            )
        return ClientActivity.objects.filter(client_id=client_id)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["client_id"] = self.kwargs["client_pk"]
        return context


class ReminderViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [SalesTeamFilterPermission]
    serializer_class = ReminderSerializer

    def get_queryset(self):
        """Return reminders only for clients the user has access to."""
        from apps.core.constants import UserRole

        client_id = self.kwargs["client_pk"]

        # Filter by clients the user has access to (only for sales team)
        if self.request.user.role in [UserRole.SALES_REP, UserRole.SALES_COORD]:
            accessible_clients = Client.objects.for_user(self.request.user).values_list(
                "id", flat=True
            )
            return Reminder.objects.filter(
                client_id=client_id, client_id__in=accessible_clients
            )
        return Reminder.objects.filter(client_id=client_id)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["client_id"] = self.kwargs["client_pk"]
        return context


class ClientExportView(APIView):
    """
    Excel export endpoint for clients.
    Exports client data with sales rep and branch information.

    Endpoint: POST /api/v1/clients/reports/clients/

    Body:
        {
            "ids": [1, 2, 3]  // Array of client IDs to export, empty array = all clients
        }

    Returns:
        Excel file with 13 columns:
        - Client: ID, Name (AR), Name (EN), Phone, City, Address, Type, Source, Date Joined
        - Sales Rep: Name, Phone, Email
        - Branch: Name

    Example:
        POST /api/v1/clients/reports/clients/
        Body: {"ids": [1, 2, 3]}

        POST /api/v1/clients/reports/clients/
        Body: {"ids": []}  // Export all clients
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Clients Export",
        description="Generate Excel export of clients. Send client IDs in request body. Empty array exports all clients.",
        tags=["Reports - Clients"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Array of client IDs to export. Empty array = export all clients",
                        "example": [1, 2, 3],
                    }
                },
                "required": ["ids"],
            }
        },
        responses={
            200: {
                "description": "Excel file with clients data",
                "content": {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def post(self, request: Request, *args, **kwargs) -> HttpResponse:
        """Export clients to Excel based on provided IDs"""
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
            queryset = Client.objects.all()

            # Filter by IDs if provided (empty array = all clients)
            if ids:
                queryset = queryset.filter(id__in=ids)

            # Get report data from service
            report_data = ClientExportService.get_clients_export(queryset)

            # Generate Excel file
            generator = ExcelClientExportGenerator(report_data)
            excel_bytes = generator.generate()

            # Create response
            timestamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
            filename = f"clients_export_{timestamp}.xlsx"

            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            return HttpResponse(
                f"Error generating report: {e!s}",
                status=500,
                content_type="text/plain",
            )
