from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.quotes.models import Quote
from apps.quotes.pdf_service import generate_quote_pdf


class ElevatorSpecSerializer(serializers.Serializer):
    quantity = serializers.CharField(required=True)
    elevator_type = serializers.CharField(required=True)
    operation_system = serializers.CharField(
        required=False, allow_blank=True, default=""
    )
    capacity_kg = serializers.CharField(required=True)
    capacity_persons = serializers.CharField(required=True)
    speed_ms = serializers.CharField(required=True)
    stops_number = serializers.CharField(required=True)
    hole_depth = serializers.CharField(required=True)
    doors_type = serializers.CharField(required=True)
    doors_count = serializers.CharField(required=False, allow_blank=True, default="")
    well_dimensions = serializers.CharField(required=True)
    # door_dimensions = serializers.CharField(
    #     required=False, allow_blank=True, default=""
    # )
    entrances_number = serializers.CharField(required=True)
    # room_dimensions = serializers.CharField(required=True)
    # room_finishing = serializers.CharField(required=True)
    # outdoor_dimensions = serializers.CharField(required=True)
    engine = serializers.CharField(required=True)
    engine_location = serializers.CharField(required=True)
    # speed_regulator = serializers.CharField(
    #     required=False, allow_blank=True, default=""
    # )
    control_panel = serializers.CharField(required=True)
    # battery = serializers.CharField(required=True)
    # battery_job = serializers.CharField(required=True)
    emergency_device = serializers.CharField(
        required=False, allow_blank=True, default=""
    )
    emergency_function = serializers.CharField(
        required=False, allow_blank=True, default=""
    )

    cabin_dimensions = serializers.CharField(
        required=False, allow_blank=True, default=""
    )


class RoomSpecSerializer(serializers.Serializer):
    interior_walls = serializers.CharField(required=True)
    external_walls = serializers.CharField(required=True)
    roof = serializers.CharField(required=True)
    lighting = serializers.CharField(required=True)
    fan = serializers.CharField(required=True)
    ligth_curtain = serializers.CharField(required=True)
    intercom = serializers.CharField(required=True)
    # buttons_panel = serializers.CharField(required=True)
    buttons_screen = serializers.CharField(required=True)
    alarm = serializers.CharField(required=True)
    mirror = serializers.CharField(required=True)
    floor = serializers.CharField(required=True)
    door = serializers.CharField(required=True)
    cabin_finishing = serializers.CharField(required=True)


class SecuritySpecSerializer(serializers.Serializer):
    title = serializers.CharField(required=True)
    description = serializers.CharField(required=True)


class OptionalRequirementSerializer(serializers.Serializer):
    item = serializers.CharField(required=True)
    price = serializers.FloatField(required=True)


class PaymentStrategySerializer(serializers.Serializer):
    description = serializers.CharField(required=True)
    percentage = serializers.CharField(required=True)


class QuoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Quote
        fields = [
            "id",
            "quote_number",
            "creating_date",
            "show_price_before_tax",
            "show_price_after_tax",
            "show_price_after_discount",
            "price_before_tax",
            "price_after_tax",
            "price_after_discount",
            "pdf_file",
        ]
        read_only_fields = ["id", "quote_number"]


class QuoteMinimalSerializer(serializers.ModelSerializer):
    """Minimal serializer for client quotes list."""

    class Meta:
        model = Quote
        fields = [
            "id",
            "quote_number",
            "price_before_tax",
            "price_after_tax",
            "price_after_discount",
            "creating_date",
        ]


class QuoteListSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(read_only=True, source="client.full_name_ar")
    client_phone_number = serializers.SerializerMethodField()

    class Meta:
        model = Quote
        fields = [
            "id",
            "quote_number",
            "client_id",
            "client_name",
            "client_phone_number",
            "creating_date",
            "pdf_file",
        ]

    def get_client_phone_number(self, quote) -> str:
        return quote.client.phone_number or ""


class QuoteDetailSerializer(serializers.ModelSerializer):
    """
    Serializer for retrieving full quote details including QuoteItem data.
    Returns all quote fields + nested QuoteItem specifications.
    """

    client_name = serializers.CharField(read_only=True, source="client.full_name_ar")
    client_phone_number = serializers.CharField(
        read_only=True, source="client.phone_number"
    )

    # QuoteItem nested fields
    elevator_spec = serializers.SerializerMethodField()
    room_spec = serializers.SerializerMethodField()
    security_spec = serializers.SerializerMethodField()
    work_requirements = serializers.SerializerMethodField()
    civil_works_on_owner = serializers.SerializerMethodField()
    civil_works_price = serializers.SerializerMethodField()  # حقل جديد
    maintainance_warranty = serializers.SerializerMethodField()
    optional_requirements = serializers.SerializerMethodField()
    payment_strategy = serializers.SerializerMethodField()
    duration = serializers.SerializerMethodField()

    class Meta:
        model = Quote
        fields = [
            "id",
            "quote_number",
            "creating_date",
            "client",
            "client_name",
            "client_phone_number",
            "address",
            "concerned",
            "submitted_by",
            "project_type",
            "valid_until",
            "tax_number",
            "contain",
            "price_before_tax",
            "price_after_tax",
            "price_after_discount",
            "discount_type",
            "show_price_before_tax",
            "show_price_after_tax",
            "show_price_after_discount",
            "pdf_file",
            "elevator_spec",
            "room_spec",
            "security_spec",
            "work_requirements",
            "civil_works_on_owner",
            "civil_works_price",  # حقل جديد
            "maintainance_warranty",
            "optional_requirements",
            "payment_strategy",
            "duration",
        ]
        read_only_fields = ["id", "quote_number", "pdf_file", "creating_date"]

    def _get_item_field(self, quote, field_name, default=None):
        """Helper to get field from first QuoteItem"""
        item = quote.items.first()
        return getattr(item, field_name, default) if item else default

    def get_elevator_spec(self, quote):
        return self._get_item_field(quote, "elevator_spec", {})

    def get_room_spec(self, quote):
        return self._get_item_field(quote, "room_spec", {})

    def get_security_spec(self, quote):
        return self._get_item_field(quote, "security_spec", [])

    def get_work_requirements(self, quote):
        return self._get_item_field(quote, "work_requirements", [])

    def get_civil_works_on_owner(self, quote):
        return self._get_item_field(quote, "civil_works_on_owner", True)

    def get_civil_works_price(self, quote):
        return self._get_item_field(quote, "civil_works_price", "")

    def get_maintainance_warranty(self, quote):
        return self._get_item_field(quote, "maintainance_warranty", [])

    def get_optional_requirements(self, quote):
        return self._get_item_field(quote, "optional_requirements", [])

    def get_payment_strategy(self, quote):
        return self._get_item_field(quote, "payment_strategy", [])

    def get_duration(self, quote):
        return self._get_item_field(quote, "duration", [])


class QuoteCreateSerializer(QuoteSerializer):
    elevator_spec = ElevatorSpecSerializer(required=True, write_only=True)
    room_spec = RoomSpecSerializer(required=False, write_only=True)
    security_spec = SecuritySpecSerializer(many=True, required=False, write_only=True)
    work_requirements = serializers.ListField(
        child=serializers.CharField(), required=False, allow_empty=True, write_only=True
    )
    civil_works_on_owner = serializers.BooleanField(
        required=False,
        default=True,
        write_only=True,
        help_text="True if civil works are owner's responsibility, False if Jood will handle",
    )
    civil_works_price = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        write_only=True,
        help_text="قيمة الأعمال المدنية إذا كانت من مسؤولية جود",
    )
    maintainance_warranty = serializers.ListField(
        child=serializers.CharField(), required=False, allow_empty=True, write_only=True
    )
    duration = serializers.ListField(
        child=serializers.CharField(), required=False, allow_empty=True, write_only=True
    )
    optional_requirements = OptionalRequirementSerializer(
        many=True, required=False, write_only=True
    )
    payment_strategy = PaymentStrategySerializer(
        many=True, required=True, write_only=True
    )

    class Meta(QuoteSerializer.Meta):
        fields = [
            *QuoteSerializer.Meta.fields[:-1],
            "client",
            "address",
            "concerned",
            "submitted_by",
            "project_type",
            "valid_until",
            "tax_number",
            "contain",
            "price_before_tax",
            "price_after_tax",
            "price_after_discount",
            "discount_type",
            "show_price_before_tax",
            "show_price_after_tax",
            "show_price_after_discount",
            "elevator_spec",
            "room_spec",
            "security_spec",
            "duration",
            "work_requirements",
            "civil_works_on_owner",
            "civil_works_price",
            "maintainance_warranty",
            "optional_requirements",
            "payment_strategy",
        ]

    @transaction.atomic
    def create(self, validated_data):
        elevator_spec = validated_data.pop("elevator_spec")
        room_spec = validated_data.pop("room_spec")
        security_spec = validated_data.pop("security_spec", [])
        work_requirements = validated_data.pop("work_requirements", [])
        civil_works_on_owner = validated_data.pop("civil_works_on_owner", True)
        civil_works_price = validated_data.pop("civil_works_price", "")
        maintainance_warranty = validated_data.pop("maintainance_warranty", [])
        optional_requirements = validated_data.pop("optional_requirements", [])
        payment_strategy = validated_data.pop("payment_strategy")
        duration = validated_data.pop("duration")

        quote = super().create(validated_data)

        quote.items.create(
            elevator_spec=elevator_spec,
            room_spec=room_spec,
            security_spec=security_spec,
            work_requirements=work_requirements,
            civil_works_on_owner=civil_works_on_owner,
            civil_works_price=civil_works_price,
            maintainance_warranty=maintainance_warranty,
            optional_requirements=optional_requirements,
            payment_strategy=payment_strategy,
            duration=duration,
        )

        generate_quote_pdf(quote)

        return quote


class QuoteUpdateSerializer(QuoteCreateSerializer):
    """
    Serializer for updating quotes.
    Inherits from QuoteCreateSerializer to reuse field definitions.
    Makes nested fields optional for PATCH support.
    """

    # Override nested fields to be optional (for PATCH support)
    elevator_spec = ElevatorSpecSerializer(required=False, write_only=True)
    room_spec = RoomSpecSerializer(required=False, write_only=True)
    payment_strategy = PaymentStrategySerializer(
        many=True, required=False, write_only=True
    )
    duration = serializers.ListField(
        child=serializers.CharField(), required=False, allow_empty=True, write_only=True
    )

    @transaction.atomic
    def update(self, instance, validated_data):
        """
        Update existing quote with all related data and regenerate PDF.

        Process:
        1. Extract nested QuoteItem data
        2. Update Quote instance fields
        3. Delete old QuoteItem(s) and create new one if item data provided
        4. Delete old PDF file
        5. Generate new PDF

        Args:
            instance: Existing Quote object
            validated_data: Validated data from request

        Returns:
            Updated Quote instance with new PDF
        """
        # 1. Extract nested QuoteItem data
        elevator_spec = validated_data.pop("elevator_spec", None)
        room_spec = validated_data.pop("room_spec", None)
        security_spec = validated_data.pop("security_spec", None)
        work_requirements = validated_data.pop("work_requirements", None)
        civil_works_on_owner = validated_data.pop("civil_works_on_owner", None)
        civil_works_price = validated_data.pop("civil_works_price", None)
        maintainance_warranty = validated_data.pop("maintainance_warranty", None)
        optional_requirements = validated_data.pop("optional_requirements", None)
        payment_strategy = validated_data.pop("payment_strategy", None)
        duration = validated_data.pop("duration", None)

        # 2. Update Quote fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # 3. Update QuoteItem if any item data was provided
        has_item_updates = any(
            [
                elevator_spec is not None,
                room_spec is not None,
                security_spec is not None,
                work_requirements is not None,
                civil_works_on_owner is not None,
                civil_works_price is not None,
                maintainance_warranty is not None,
                optional_requirements is not None,
                payment_strategy is not None,
                duration is not None,
            ]
        )

        if has_item_updates:
            # Get old item before deleting (for fallback values)
            old_item = instance.items.first()

            # Delete old item(s) and create new one
            instance.items.all().delete()

            instance.items.create(
                elevator_spec=elevator_spec
                if elevator_spec is not None
                else (old_item.elevator_spec if old_item else {}),
                room_spec=room_spec
                if room_spec is not None
                else (old_item.room_spec if old_item else {}),
                security_spec=security_spec
                if security_spec is not None
                else (old_item.security_spec if old_item else []),
                work_requirements=work_requirements
                if work_requirements is not None
                else (old_item.work_requirements if old_item else []),
                civil_works_on_owner=civil_works_on_owner
                if civil_works_on_owner is not None
                else (old_item.civil_works_on_owner if old_item else True),
                civil_works_price=civil_works_price
                if civil_works_price is not None
                else (old_item.civil_works_price if old_item else ""),
                maintainance_warranty=maintainance_warranty
                if maintainance_warranty is not None
                else (old_item.maintainance_warranty if old_item else []),
                optional_requirements=optional_requirements
                if optional_requirements is not None
                else (old_item.optional_requirements if old_item else []),
                payment_strategy=payment_strategy
                if payment_strategy is not None
                else (old_item.payment_strategy if old_item else []),
                duration=duration
                if duration is not None
                else (old_item.duration if old_item else []),
            )

        # 4. Delete old PDF file
        if instance.pdf_file:
            instance.pdf_file.delete(save=False)

        # 5. Generate new PDF
        generate_quote_pdf(instance)

        return instance
