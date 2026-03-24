from django.apps import apps
from rest_framework import serializers

from apps.core.utils import as_key_value, get_phone_number


Client = apps.get_model("clients", "Client")
Contract = apps.get_model("contracts", "Contract")
Elevator = apps.get_model("elevators", "Elevator")
MaintenanceContract = apps.get_model("contracts", "MaintenanceContract")
MaintenanceVisit = apps.get_model("contracts", "MaintenanceVisit")
Payment = apps.get_model("payments", "Payment")
Quote = apps.get_model("quotes", "Quote")
StageTransitionRequest = apps.get_model("contracts", "StageTransitionRequest")


class EmployeeSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    full_name = serializers.CharField(read_only=True)


class ExtraEmployeeInfoSerializer(EmployeeSerializer):
    email = serializers.CharField(read_only=True)
    phone_number = serializers.CharField(max_length=15, read_only=True)


class BranchSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)


class QuoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Quote
        fields = [
            "id",
            "quote_number",
            "creating_date",
            "pdf_file",
            "show_price_before_tax",
            "show_price_after_tax",
            "show_price_after_discount",
            "price_before_tax",
            "price_after_tax",
            "price_after_discount",
            "discount_type",
        ]
        read_only_fields = ["id"]


class ClientStageTransitionRequestSerializer(serializers.ModelSerializer):
    """Serializer مبسط لطلبات النقل المرحلي ضمن تفاصيل العميل"""

    transition_type = serializers.SerializerMethodField()
    created_by_name = serializers.CharField(
        source="created_by.full_name", read_only=True
    )
    responsed_by_name = serializers.CharField(
        source="responsed_by.full_name", read_only=True
    )

    class Meta:
        model = StageTransitionRequest
        fields = [
            "id",
            "transition_type",
            "action",
            "description",
            "is_approved",
            "responsed_at",
            "rejection_reason",
            "created_by_name",
            "responsed_by_name",
            "created_at",
        ]

    def get_transition_type(self, obj):
        from apps.contracts.models import TransitionType

        return as_key_value(TransitionType(obj.transition_type))


class ContractSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.full_name_ar")
    stage_transition_requests = serializers.SerializerMethodField()

    class Meta:
        model = Contract
        fields = [
            "id",
            "contract_number",
            "status",
            "creating_date",
            "contract_value",
            "pdf_file",
            "client_name",
            "signed",
            "stage_transition_requests",
        ]

    def get_stage_transition_requests(self, obj):
        # Use prefetched data if available (from ClientViewSet)
        # Otherwise fall back to querying (for other contexts)
        if (
            hasattr(obj, "_prefetched_objects_cache")
            and "stage_transition_requests" in obj._prefetched_objects_cache
        ):
            requests = obj.stage_transition_requests.all()
        else:
            requests = obj.stage_transition_requests.select_related(
                "created_by", "responsed_by"
            ).order_by("-created_at")
        return ClientStageTransitionRequestSerializer(requests, many=True).data


class PaymentSerializer(serializers.ModelSerializer):
    contract_number = serializers.CharField(
        read_only=True, source="contract.contract_number"
    )

    class Meta:
        model = Payment
        fields = [
            "id",
            "receipt_number",
            "amount",
            "payment_date",
            "payment_method",
            "receiving_party",
            "note",
            "contract_number",
            "client",
            "pdf_file",
        ]


class ElevatorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Elevator
        fields = ["id", "elevator_no", "note"]


class ClientSerializer(serializers.ModelSerializer):
    phone_number = serializers.SerializerMethodField()

    class Meta:
        model = Client
        fields = [
            "id",
            "full_name_ar",
            "full_name_en",
            "address_ar",
            "address_en",
            "phone_number",
            "location",
        ]

    def get_phone_number(self, client) -> str:
        return get_phone_number(client.phone_number)


class ClientMaintenanceContractSerializer(serializers.ModelSerializer):
    maintenance_type = serializers.SerializerMethodField()

    class Meta:
        model = MaintenanceContract
        fields = [
            "id",
            "contract_id",
            "subscription",
            "maintenance_type",
            "value",
            "no_of_visits_per_year",
            "start_date",
            "end_date",
            "installation_complete_date",
            "free_maintenance_period_end_date",
        ]

    def get_maintenance_type(self, maintenance_contract):
        maintenance_type_field = MaintenanceContract._meta.get_field("maintenance_type")
        return as_key_value(
            maintenance_type_field, maintenance_contract.maintenance_type
        )


class ClientMaintenanceVisitSerializer(serializers.ModelSerializer):
    maintenance = EmployeeSerializer(read_only=True)

    visit_type = serializers.SerializerMethodField()

    class Meta:
        model = MaintenanceVisit
        fields = [
            "id",
            "maintenance",
            "visit_date",
            "visit_type",
            "pdf_file",
        ]

    def get_visit_type(self, maintenance_visit):
        visit_type_field = MaintenanceVisit._meta.get_field("visit_type")
        return as_key_value(visit_type_field, maintenance_visit.visit_type)
