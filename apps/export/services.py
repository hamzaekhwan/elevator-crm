from _io import BytesIO

from django.db import models

from apps.export.enums import FileFormat
from apps.export.exporters import ExcelExporter, Exporter
from apps.export.serializers import create_dynamic_serializer


class ExportService:
    def __init__(
        self,
        format_type: str,
        model: type(models.Model),
        ids: list[int] | None = None,
    ) -> None:
        self._format_type = FileFormat(format_type)
        self._model = model
        self._ids = ids
        self._exclude_fields = getattr(self._model, "EXPORT_EXCLUDED", [])

    def get_queryset(self):
        qs = self._model.objects.all()
        if self._ids:
            qs = qs.filter(id__in=self._ids)
        return qs

    def _get_exporter(self) -> Exporter:
        if self._format_type == FileFormat.EXCEL:
            return ExcelExporter()
        raise ValueError("Unsupported format type")

    def _get_serializer_class(self):
        return create_dynamic_serializer(self._model, self._exclude_fields)

    def export(self) -> BytesIO:
        exporter = self._get_exporter()
        serializer_class = self._get_serializer_class()
        serializer = serializer_class(self.get_queryset(), many=True)
        return exporter.export(serializer.data)
