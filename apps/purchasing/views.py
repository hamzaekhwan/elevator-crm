from datetime import datetime

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.core.viewsets import SoftDestroyModelViewSet
from apps.purchasing.models import Supplier
from apps.purchasing.report_services import (
    ExcelReportGenerator,
    ExcelSupplierExportGenerator,
    SupplierExportService,
    SupplierReportService,
)
from apps.purchasing.serializers import (
    SimpleSupplierSerializer,
    SupplierCreateSerializer,
    SupplierListSerializer,
    SupplierRetrieveSerializer,
    SupplierUpdateSerializer,
)


class SupplierViewSet(SoftDestroyModelViewSet):
    queryset = Supplier.objects.not_deleted().all()
    serializer_class = SupplierListSerializer
    filterset_fields = ["is_active"]
    search_fields = ["name"]

    def get_serializer_class(self):
        if self.action == "create":
            return SupplierCreateSerializer
        if self.action in ["update", "partial_update"]:
            return SupplierUpdateSerializer
        if self.action == "retrieve":
            return SupplierRetrieveSerializer
        return super().get_serializer_class()


class SupplierView(generics.ListAPIView):
    queryset = Supplier.objects.not_deleted().all()
    serializer_class = SimpleSupplierSerializer
    pagination_class = None


class SupplierReportView(APIView):
    """
    Generate Excel report for a specific supplier with purchased products.

    Endpoint: GET /api/v1/purchasing/suppliers/<supplier_id>/report/

    Path Parameters:
        - supplier_id (required, integer): Supplier ID to generate report for

    Query Parameters:
        - from_date (optional, ISO format YYYY-MM-DD): Start date filter
        - to_date (optional, ISO format YYYY-MM-DD): End date filter

    Returns:
        Excel file with supplier purchase information:
        - Supplier name and contact details
        - Report date and period (if specified)
        - For each purchased product:
          * Product name and code
          * Unit type (main/extra)
          * Purchase price
          * Quantity purchased
          * Total purchase amount
          * Last purchase date
          * Payment terms

    Example:
        GET /api/v1/purchasing/suppliers/5/report/?from_date=2025-01-01&to_date=2025-12-31
        GET /api/v1/purchasing/suppliers/5/report/
    """

    @extend_schema(
        summary="Supplier Report",
        description="Generate Excel report for a specific supplier with purchased products and their details",
        tags=["Reports - Purchasing"],
        parameters=[
            OpenApiParameter(
                name="from_date",
                description="Start date for filtering purchases (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="to_date",
                description="End date for filtering purchases (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
        ],
    )
    def get(self, request, supplier_id):
        try:
            # Extract query parameters
            from_date = request.query_params.get("from_date")
            to_date = request.query_params.get("to_date")

            # Fetch report data (business logic)
            report_data = SupplierReportService.get_supplier_report_data(
                supplier_id=supplier_id,
                from_date=from_date,
                to_date=to_date,
            )

            # Generate Excel file (presentation logic)
            excel_generator = ExcelReportGenerator()
            workbook = excel_generator.generate_supplier_report(report_data)

            # Prepare HTTP response
            response = HttpResponse(
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            filename = f"supplier_report_{report_data.supplier.name}_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            # Save workbook to response
            workbook.save(response)
            return response

        except Supplier.DoesNotExist:
            return HttpResponse("Supplier not found", status=404)
        except Exception as e:
            # Log the error in production
            return HttpResponse(f"Error generating report: {e!s}", status=500)


class SupplierExportView(APIView):
    """
    Generate Excel export for suppliers.

    Endpoint: POST /api/v1/purchasing/reports/suppliers/

    Request Body:
        {
            "ids": [1, 2, 3]  // Specific supplier IDs to export
        }
        OR
        {
            "ids": []  // Empty array exports all suppliers
        }

    Returns:
        Excel file with supplier information:
        - Supplier ID
        - Supplier name
        - Phone number
        - Status (نشط/غير نشط)
        - Created date

    Example:
        POST /api/v1/purchasing/reports/suppliers/
        Body: {"ids": [1, 2, 3]}
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Suppliers Export",
        description="Generate Excel export for suppliers with optional ID filtering",
        tags=["Reports - Purchasing"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Supplier IDs to export. Empty array exports all suppliers.",
                    }
                },
                "required": ["ids"],
            }
        },
    )
    def post(self, request):
        try:
            # Extract IDs from request body
            ids = request.data.get("ids", [])

            if not isinstance(ids, list):
                return HttpResponse(
                    "Invalid request: 'ids' must be an array", status=400
                )

            # Build queryset
            queryset = Supplier.objects.all()
            if ids:
                queryset = queryset.filter(id__in=ids)

            # Fetch report data (business logic)
            report_data = SupplierExportService.get_suppliers_export(queryset)

            # Generate Excel file (presentation logic)
            generator = ExcelSupplierExportGenerator(report_data)
            excel_bytes = generator.generate()

            # Prepare HTTP response
            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            filename = (
                f"suppliers_export_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            # Log the error in production
            return HttpResponse(f"Error generating export: {e!s}", status=500)
