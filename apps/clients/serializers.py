import os

from django.apps import apps
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.clients.models import (
    Attachment,
    Client,
    ClientActivity,
    ClientSource,
    ClientType,
    Reminder,
)
from apps.core.constants import UserRole
from apps.core.serializers import (
    BranchSerializer,
    ClientMaintenanceContractSerializer,
    ClientMaintenanceVisitSerializer,
    ContractSerializer,
    EmployeeSerializer,
    PaymentSerializer,
    QuoteSerializer,
)
from apps.core.utils import as_key_value


MaintenanceContract = apps.get_model("contracts", "MaintenanceContract")


class AttachmentSerializer(serializers.ModelSerializer):
    filename = serializers.SerializerMethodField()

    class Meta:
        model = Attachment
        fields = ["id", "file", "filename"]

    def get_filename(self, obj):
        return os.path.basename(obj.file.name)


class ClientActivitySerializer(serializers.ModelSerializer):
    attachments = AttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = ClientActivity
        fields = ["id", "action", "description", "attachments", "created_at"]


class ClientActivityCreateSerializer(ClientActivitySerializer):
    attachments = serializers.ListField(
        child=serializers.FileField(), required=False, write_only=True
    )

    class Meta(ClientActivitySerializer.Meta):
        pass

    @transaction.atomic
    def create(self, validated_data):
        attachments = validated_data.pop("attachments", [])
        validated_data["client_id"] = self.context["client_id"]
        activity = super().create(validated_data)
        if attachments:
            Attachment.objects.bulk_create(
                [
                    Attachment(activity=activity, file=attachment)
                    for attachment in attachments
                ]
            )
        return activity


class ReminderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Reminder
        fields = ["id", "date", "email", "description"]

    def validate_date(self, value):
        if value < timezone.now().date():
            raise serializers.ValidationError(_("Date cannot be in the past."))
        return value

    def create(self, validated_data):
        validated_data["client_id"] = self.context["client_id"]
        return super().create(validated_data)


class BaseClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = [
            "id",
            "full_name_ar",
            "phone_number",
            "city",
            "sales_rep",
        ]

    def validate_sales_rep(self, value):
        """
        Validate sales_rep based on user role:
        - ADMIN/ACCOUNTANT: Can assign any sales rep
        - SALES_COORD: Can only assign sales reps from their team
        - SALES_REP: Can only assign themselves (handled in create method)
        """
        # First, ensure the assigned user is actually a sales rep
        if value.role != UserRole.SALES_REP:
            raise serializers.ValidationError(
                _("Only a sales representative is allowed to deal with the client.")
            )

        # Get current user from request context
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return value

        user = request.user

        # ADMIN and ACCOUNTANT can assign any sales rep
        if user.role in [UserRole.ADMIN, UserRole.ACCOUNTANT]:
            return value

        # SALES_COORD can only assign sales reps from their team
        if user.role == UserRole.SALES_COORD:
            # Check if the sales rep is in the coordinator's team
            if not (
                hasattr(value, "team_member")
                and hasattr(value.team_member, "team")
                and value.team_member.team.coordinator == user
            ):
                raise serializers.ValidationError(
                    _("You can only assign sales representatives from your team.")
                )
            return value

        # SALES_REP validation is handled in create method (they can only assign themselves)
        # This shouldn't be reached in create, but for update they shouldn't change sales_rep
        if user.role == UserRole.SALES_REP:
            # In update scenarios, SALES_REP shouldn't be able to change sales_rep
            if self.instance and self.instance.sales_rep != value:
                raise serializers.ValidationError(
                    _("You cannot change the sales representative.")
                )

        return value

    def validate_date_joined(self, value):
        if value > timezone.now().date():
            raise serializers.ValidationError(_("Date joined cannot be in the future."))
        return value


class ClientListSerializer(BaseClientSerializer):
    sales_rep = EmployeeSerializer(read_only=True)
    phone_number = serializers.SerializerMethodField()
    branch = BranchSerializer(source="sales_rep.branch", read_only=True)
    has_reminder_today = serializers.BooleanField(read_only=True)

    class Meta(BaseClientSerializer.Meta):
        fields = [
            *BaseClientSerializer.Meta.fields,
            "branch",
            "has_reminder_today",
        ]

    def get_phone_number(self, client) -> str:
        return client.phone_number or ""


class ClientRetrieveSerializer(ClientListSerializer):
    source = serializers.SerializerMethodField()
    type = serializers.SerializerMethodField()
    reminders = ReminderSerializer(many=True, read_only=True)
    activities = ClientActivitySerializer(many=True, read_only=True)
    quotes = QuoteSerializer(many=True, read_only=True)
    contracts = ContractSerializer(many=True, read_only=True)
    maintenance_contracts = serializers.SerializerMethodField()
    payments = PaymentSerializer(many=True, read_only=True)
    visits = ClientMaintenanceVisitSerializer(many=True, read_only=True)

    class Meta(ClientListSerializer.Meta):
        fields = [
            *ClientListSerializer.Meta.fields,
            "full_name_en",
            "address_ar",
            "address_en",
            "source",
            "type",
            "date_joined",
            "note",
            "location",
            "reminders",
            "activities",
            "quotes",
            "contracts",
            "payments",
            "maintenance_contracts",
            "visits",
        ]

    def get_source(self, client) -> dict[str, str]:
        return as_key_value(ClientSource(client.source))

    def get_type(self, client) -> dict[str, str]:
        return as_key_value(ClientType(client.type))

    def get_maintenance_contracts(self, client):
        qs = MaintenanceContract.objects.filter(contract__client=client)
        return ClientMaintenanceContractSerializer(qs, many=True).data


class ClientCreateSerializer(BaseClientSerializer):
    class Meta(BaseClientSerializer.Meta):
        fields = [
            *BaseClientSerializer.Meta.fields,
            "full_name_en",
            "address_ar",
            "address_en",
            "source",
            "type",
            "date_joined",
            "note",
            "location",
        ]

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

        if request := self.context.get("request"):
            user = request.user
            if user.is_authenticated and user.is_sales_rep:
                self.fields.pop("sales_rep", None)

    def create(self, validated_data):
        if request := self.context.get("request"):
            user = request.user
            if user.is_authenticated and user.is_sales_rep:
                validated_data["sales_rep"] = user

        return super().create(validated_data)


class ClientUpdateSerializer(BaseClientSerializer):
    class Meta(BaseClientSerializer.Meta):
        fields = [
            *BaseClientSerializer.Meta.fields,
            "full_name_en",
            "address_ar",
            "address_en",
            "source",
            "type",
            "note",
            "location",
        ]


class PhoneNumberSearchSerializer(serializers.Serializer):
    phone_number = serializers.CharField(required=True)
