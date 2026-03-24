from django.apps import apps
from rest_framework import serializers

from apps.export.enums import FileFormat
from apps.export.providers import local_app_model_provider


def create_dynamic_serializer(model_class, exclude_fields=None):
    class DynamicModelSerializer(serializers.ModelSerializer):
        class Meta:
            model = model_class
            if exclude_fields:
                exclude = exclude_fields
            else:
                fields = "__all__"

    return DynamicModelSerializer


class ExportRequestSerializer(serializers.Serializer):
    format_choices = [f.value for f in FileFormat]
    model_choices = local_app_model_provider.get_models()
    model_value_map = {label: value for value, label in model_choices}

    format_type = serializers.ChoiceField(choices=format_choices)
    model = serializers.ChoiceField(choices=[label for _, label in model_choices])
    ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, allow_null=True
    )

    def validate_model(self, value):
        try:
            mapped_value = self.model_value_map[value]
            app_label, model_name = mapped_value.split(".")
            return apps.get_model(app_label, model_name)
        except LookupError as e:
            raise serializers.ValidationError("Invalid model") from e
