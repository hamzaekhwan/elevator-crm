from django.http import HttpResponse
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiResponse,
    extend_schema,
)
from rest_framework import status, views
from rest_framework.request import Request
from rest_framework.response import Response

from apps.export.serializers import ExportRequestSerializer
from apps.export.services import ExportService


class ExportView(views.APIView):
    @extend_schema(
        request=ExportRequestSerializer,
        responses={
            200: OpenApiResponse(
                description="Excel file attachment",
            ),
            400: OpenApiResponse(description="Invalid input data"),
            500: OpenApiResponse(description="Server error during export"),
        },
        examples=[
            OpenApiExample(
                "Export Users Example",
                summary="Export all users",
                description="Export all users to Excel format",
                value={"format_type": "xlsx", "model": "user"},
                request_only=True,
            ),
            OpenApiExample(
                "Export Specific Users Example",
                summary="Export specific users",
                description="Export specific users by their IDs",
                value={
                    "format_type": "xlsx",
                    "model": "user",
                    "ids": [1, 2, 3],
                },
                request_only=True,
            ),
        ],
        methods=["POST"],
    )
    def post(self, request: Request, *args, **kwargs):
        """
        Export data to Excel format.

        This endpoint allows exporting data from various models to Excel format.
        The available models are determined by the system configuration.
        """
        serializer = ExportRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data

        try:
            service = ExportService(**validated_data)
            file_buffer = service.export()

            model = validated_data["model"]
            format_type = validated_data["format_type"]

            response = HttpResponse(
                file_buffer,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = (
                f'attachment; filename="{model._meta.model_name}_export.{format_type}"'
            )
            return response

        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
