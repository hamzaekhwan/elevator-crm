from datetime import datetime

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import SalesTeamFilterPermission
from apps.quotes.filters import QuoteFilter
from apps.quotes.models import Quote
from apps.quotes.report_services import ExcelQuoteExportGenerator, QuoteExportService
from apps.quotes.serializers import (
    QuoteCreateSerializer,
    QuoteDetailSerializer,
    QuoteListSerializer,
    QuoteMinimalSerializer,
    QuoteUpdateSerializer,
)


class QuoteViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [SalesTeamFilterPermission]
    filterset_class = QuoteFilter
    search_fields = ["quote_number", "client__full_name_ar", "client__phone_number"]

    def get_queryset(self):
        from apps.core.constants import UserRole

        # Base queryset
        if self.request.user.role in [UserRole.SALES_REP, UserRole.SALES_COORD]:
            queryset = Quote.objects.for_user(self.request.user)
        else:
            queryset = Quote.objects.all()

        # Prefetch related items for retrieve action
        if self.action == "retrieve":
            queryset = queryset.prefetch_related("items").select_related("client")

        return queryset

    def get_serializer_class(self):
        if self.action == "list":
            return QuoteListSerializer
        if self.action == "retrieve":
            return QuoteDetailSerializer
        if self.action in ["update", "partial_update"]:
            return QuoteUpdateSerializer
        return QuoteCreateSerializer


class ClientQuoteViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    ViewSet for listing quotes for a specific client.

    Endpoint:
    - GET /api/v1/clients/{client_pk}/quotes/ - List all quotes for a client
    """

    permission_classes = [SalesTeamFilterPermission]
    serializer_class = QuoteMinimalSerializer
    pagination_class = None

    def get_queryset(self):
        client_id = self.kwargs["client_pk"]
        return Quote.objects.filter(client_id=client_id).order_by("-creating_date")


@api_view(["GET"])
def download_pdf(request: Request, *args, **kwargs) -> Response:
    quote = get_object_or_404(Quote, pk=kwargs["pk"])
    pdf_bytes = quote.pdf_file.read()
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    filename = f"quote_{quote.quote_number}.pdf"
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


class QuoteExportView(APIView):
    """
    Excel export endpoint for quotes.
    Exports quote data with client and sales rep information.

    Endpoint: POST /api/v1/quotes/reports/quotes/

    Body:
        {
            "ids": [1, 2, 3]  // Array of quote IDs to export, empty array = all quotes
        }

    Returns:
        Excel file with 12 columns:
        - Client: ID, Name, Phone
        - Quote: ID, Number, Date, Status (Arabic), City, Valid Until, Total
        - Sales Rep: ID, Name

    Example:
        POST /api/v1/quotes/reports/quotes/
        Body: {"ids": [1, 2, 3]}

        POST /api/v1/quotes/reports/quotes/
        Body: {"ids": []}  // Export all quotes
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Quotes Export",
        description="Generate Excel export of quotes. Send quote IDs in request body. Empty array exports all quotes.",
        tags=["Reports - Quotes"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Array of quote IDs to export. Empty array = export all quotes",
                        "example": [1, 2, 3],
                    }
                },
                "required": ["ids"],
            }
        },
        responses={
            200: {
                "description": "Excel file with quotes data",
                "content": {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def post(self, request: Request, *args, **kwargs) -> HttpResponse:
        """Export quotes to Excel based on provided IDs"""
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
            queryset = Quote.objects.all()

            # Filter by IDs if provided (empty array = all quotes)
            if ids:
                queryset = queryset.filter(id__in=ids)

            # Get report data from service
            report_data = QuoteExportService.get_quotes_export(queryset)

            # Generate Excel file
            generator = ExcelQuoteExportGenerator(report_data)
            excel_bytes = generator.generate()

            # Create response
            timestamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
            filename = f"quotes_export_{timestamp}.xlsx"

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
