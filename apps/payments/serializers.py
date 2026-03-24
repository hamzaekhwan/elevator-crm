from decimal import Decimal

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.core.utils import as_key_value
from apps.payments.models import Installment, InstallmentStatus, Payment
from apps.payments.pdf_service import generate_payment_pdf
from apps.payments.services import InstallmentService, PaymentService


class PaymentMinimalSerializer(serializers.ModelSerializer):
    """Minimal payment serializer for embedding in other serializers."""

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
        ]


class PaymentListSerializer(serializers.ModelSerializer):
    is_read_by_accountant = serializers.BooleanField(read_only=True)
    client_name = serializers.CharField(
        source="installment.contract.client.full_name_ar", read_only=True
    )
    client_phone = serializers.SerializerMethodField()
    sales_rep_name = serializers.CharField(
        source="installment.contract.client.sales_rep.full_name", read_only=True
    )
    sales_rep_id = serializers.CharField(
        source="installment.contract.client.sales_rep.id", read_only=True
    )
    contract_number = serializers.CharField(
        source="installment.contract.contract_number", read_only=True
    )
    contract_id = serializers.CharField(
        source="installment.contract.id", read_only=True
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
            "is_read_by_accountant",
            "client_name",
            "client_phone",
            "sales_rep_name",
            "sales_rep_id",
            "contract_id",
            "pdf_file",
            "contract_number",
        ]

    def get_client_phone(self, obj) -> str | None:
        try:
            phone = obj.installment.contract.client.phone_number
            return str(phone) if phone else None
        except Exception:
            return None


class InstallmentBaseSerializer(serializers.ModelSerializer):
    """Base serializer for Installment with computed fields."""

    amount = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    remaining_amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True
    )
    status = serializers.SerializerMethodField()

    class Meta:
        model = Installment
        fields = [
            "id",
            "description",
            "percentage",
            "amount",
            "paid_amount",
            "remaining_amount",
            "amount_text",
            "status",
            "is_closed",
            "order",
            "created_at",
        ]
        read_only_fields = ["id", "paid_amount", "is_closed", "created_at"]

    def get_status(self, obj) -> dict:
        return as_key_value(InstallmentStatus(obj.status))


class InstallmentListSerializer(InstallmentBaseSerializer):
    """Serializer for listing installments with payments."""

    payments = PaymentMinimalSerializer(many=True, read_only=True)

    class Meta(InstallmentBaseSerializer.Meta):
        fields = [*InstallmentBaseSerializer.Meta.fields, "payments"]


class InstallmentDetailSerializer(InstallmentBaseSerializer):
    """Serializer for installment detail with payments."""

    payments = PaymentMinimalSerializer(many=True, read_only=True)
    contract = serializers.SerializerMethodField()

    class Meta(InstallmentBaseSerializer.Meta):
        fields = [*InstallmentBaseSerializer.Meta.fields, "contract", "payments"]

    def get_contract(self, obj) -> dict:
        return {
            "id": obj.contract.id,
            "contract_number": obj.contract.contract_number,
            "contract_value": str(obj.contract.contract_value),
        }


class InstallmentCreateSerializer(serializers.Serializer):
    """Serializer for creating installments (used in contract creation)."""

    description = serializers.CharField(max_length=200)
    percentage = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.01"),
        max_value=Decimal("100.00"),
    )
    order = serializers.IntegerField(min_value=1, required=False)
    amount_text = serializers.CharField(
        max_length=300, required=False, allow_blank=True
    )


class ContractInstallmentsSummarySerializer(serializers.Serializer):
    """Serializer for contract installments summary."""

    total_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_paid = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_remaining = serializers.DecimalField(max_digits=12, decimal_places=2)
    installment_count = serializers.IntegerField()
    closed_count = serializers.IntegerField()
    open_count = serializers.IntegerField()


class PaymentCreateSerializer(serializers.ModelSerializer):
    """Payment creation serializer - keeps existing behavior."""

    class Meta:
        model = Payment
        fields = [
            "id",
            "receipt_number",
            "amount",
            "amount_words",
            "payment_date",
            "payment_method",
            "receiving_party",
            "note",
            "contract",
            "client",
            "installment",
        ]
        read_only_fields = ["id", "receipt_number", "contract", "client"]

    def create(self, validated_data):
        validated_data["contract"] = validated_data["installment"].contract
        validated_data["client"] = validated_data["installment"].contract.client
        payment = super().create(validated_data)
        generate_payment_pdf(payment)
        return payment


class InstallmentPaymentCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating payment against an installment with overflow logic."""

    affected_installments = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "receipt_number",
            "amount",
            "amount_words",
            "payment_date",
            "payment_method",
            "receiving_party",
            "note",
            "pdf_file",
            "affected_installments",
        ]
        read_only_fields = ["id", "receipt_number", "pdf_file", "affected_installments"]

    def __init__(self, *args, **kwargs):
        self.installment_id = kwargs.pop("installment_id", None)
        super().__init__(*args, **kwargs)

    def validate_amount(self, value):
        """Validate payment amount is positive."""
        if value <= Decimal("0"):
            raise serializers.ValidationError(
                _("Payment amount must be greater than zero.")
            )
        return value

    def validate(self, data):
        """Validate installment is not closed and payment doesn't exceed remaining."""
        if not self.installment_id:
            raise serializers.ValidationError(_("Installment ID is required."))

        try:
            installment = Installment.objects.select_related("contract").get(
                id=self.installment_id
            )
        except Installment.DoesNotExist:
            raise serializers.ValidationError(_("Installment not found."))

        # Check if installment is closed
        if installment.is_closed:
            raise serializers.ValidationError(
                _("Cannot record payment on a closed installment.")
            )

        # Calculate total remaining for all open installments in this contract
        total_remaining = sum(
            inst.remaining_amount
            for inst in Installment.objects.filter(
                contract=installment.contract,
                is_closed=False,
                order__gte=installment.order,
            )
        )

        # Check if payment exceeds total remaining
        if data["amount"] > total_remaining:
            raise serializers.ValidationError(
                _(
                    "Payment amount (%(amount)s) exceeds total remaining amount (%(remaining)s) for this contract."
                )
                % {"amount": data["amount"], "remaining": total_remaining}
            )

        return data

    @transaction.atomic
    def create(self, validated_data):
        """Create payment with installment overflow handling."""
        result = PaymentService.record_payment(
            installment_id=self.installment_id,
            amount=validated_data["amount"],
            amount_words=validated_data["amount_words"],
            payment_date=validated_data["payment_date"],
            payment_method=validated_data["payment_method"],
            receiving_party=validated_data["receiving_party"],
            note=validated_data.get("note", ""),
        )

        # Store affected installments for response
        self._affected_installments = result["affected_installments"]

        return result["payment"]

    def get_affected_installments(self, obj):
        """Return affected installments from creation."""
        return getattr(self, "_affected_installments", [])
