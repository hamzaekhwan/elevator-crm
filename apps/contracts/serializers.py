import os
from typing import Any

from dateutil.relativedelta import relativedelta
from django.apps import apps
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from apps.payments.installment_recalculation import InstallmentRecalculationService
from apps.clients.models import Client
from apps.contracts.email import send_contract_signing_email
from apps.contracts.schedule_visit_service import ScheduleVisitService
from apps.contracts.models import (
    Contract,
    ContractAttachment,
    ContractNote,
    ContractPhase,
    ContractReminder,
    ContractStatus,
    ContractValueChangeLog,
    MaintenanceContract,
    MaintenanceContractNote,
    MaintenanceType,
    MaintenanceVisit,
    MaintenanceVisitType,
    ManufacturingAttachment,
    ManufacturingRequest,
    Phase,
    ScheduleVisit,
    StageTransitionAttachment,
    StageTransitionRequest,
    TransitionType,
    MaintenanceSubscription,
    District,
)
from apps.contracts.pdf_service import generate_contract_pdf
from apps.contracts.pdf_visits_service import generate_maintenance_visit_pdf
from apps.core.serializers import (
    ClientSerializer,
    ElevatorSerializer,
    EmployeeSerializer,
)
from apps.core.utils import as_key_value, get_phone_number
from apps.core.utils.files import decode_base64
from apps.payments.serializers import (
    ContractInstallmentsSummarySerializer,
    InstallmentCreateSerializer,
    InstallmentListSerializer,
)
from apps.payments.services import InstallmentService
from apps.quotes.models import Quote
from apps.quotes.serializers import QuoteSerializer


Transaction = apps.get_model("inventory", "Transaction")


class MaintenanceContractVisitSerializer(serializers.ModelSerializer):
    maintenance = EmployeeSerializer(read_only=True)
    visit_type = serializers.SerializerMethodField()

    class Meta:
        model = MaintenanceVisit
        fields = [
            "id",
            "visit_type",
            "visit_date",
            "maintenance",
            "pdf_file",
        ]

    def get_visit_type(self, visit):
        return as_key_value(MaintenanceVisitType(visit.visit_type))


class BaseMaintenanceVisitSerializer(serializers.ModelSerializer):
    subscription_no = serializers.CharField(
        source="maintenance_contract.subscription.subscription_no",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = MaintenanceVisit
        fields = [
            "id",
            "visit_type",
            "subscription_no",
            "visit_date",
            "maintenance",
            "pdf_file",
        ]


class MaintenanceVisitListSerializer(BaseMaintenanceVisitSerializer):
    client_name = serializers.CharField(
        read_only=True, source="maintenance_contract.client_name"
    )
    maintenance = EmployeeSerializer(read_only=True)
    visit_type = serializers.SerializerMethodField()
    scheduled_date = serializers.SerializerMethodField()
    actual_visit_date = serializers.SerializerMethodField()

    class Meta(BaseMaintenanceVisitSerializer.Meta):
        fields = [
            *BaseMaintenanceVisitSerializer.Meta.fields,
            "client_name",
            "scheduled_date",
            "actual_visit_date",
        ]

    def get_visit_type(self, visit):
        return as_key_value(MaintenanceVisitType(visit.visit_type))

    def get_scheduled_date(self, obj):
        """Return the scheduled visit date only for periodic visits."""
        if obj.schedule_visit and obj.visit_type == MaintenanceVisitType.REGULAR:
            return obj.schedule_visit.visit_date
        return None

    def get_actual_visit_date(self, obj):
        """Return the actual visit execution date only for periodic visits."""
        if obj.schedule_visit and obj.visit_type == MaintenanceVisitType.REGULAR:
            return obj.schedule_visit.completion_date
        return None


class MaintenanceItemSerializer(serializers.Serializer):
    arabic = serializers.CharField(required=True)
    english = serializers.CharField(required=True)
    observation = serializers.CharField(required=True)
    executed = serializers.BooleanField(required=True)


class MaintenanceVisitCreateSerializer(serializers.ModelSerializer):
    items = MaintenanceItemSerializer(many=True)
    maintenance = serializers.HiddenField(default=serializers.CurrentUserDefault())
    pdf_file = serializers.FileField(read_only=True)
    client_signature = serializers.CharField(
        required=False, write_only=True, allow_blank=True
    )

    class Meta:
        model = MaintenanceVisit
        fields = [
            "id",
            "items",
            "note",
            "replaced_parts",
            "visit_type",
            "maintenance",
            "pdf_file",
            "client_signature",
        ]

    def validate(self, data):
        visit_type = data.get("visit_type")
        maintenance_contract = self.context["view"].get_maintenance_contract()

        if visit_type == MaintenanceVisitType.REGULAR:
            from django.utils import timezone
            from datetime import timedelta

            today = timezone.now().date()
            # ✅ آخر 15 يوم بدلاً من هذا الشهر
            fifteen_days_ago = today - timedelta(days=15)

            existing_visit_recently = maintenance_contract.visits.filter(
                visit_type=MaintenanceVisitType.REGULAR,
                visit_date__gte=fifteen_days_ago,
                visit_date__lte=today,
            ).exists()

            if existing_visit_recently:
                raise serializers.ValidationError(
                    {
                        "visit_type": "تم إجراء زيارة صيانة دورية لهذا المصعد خلال آخر 15 يوم"
                    }
                )

            # التحقق من وجود زيارة مجدولة معلقة
            next_visit = (
                maintenance_contract.schedule_visits.filter(
                    completion_date__isnull=True
                )
                .order_by("visit_date")
                .first()
            )
            if not next_visit:
                raise serializers.ValidationError(
                    {"visit_type": "لا توجد زيارات مجدولة معلقة لهذا العقد"}
                )
            data["_schedule_visit"] = next_visit

        return data

    @transaction.atomic
    def create(self, validated_data):
        maintenance_contract = self.context["view"].get_maintenance_contract()
        visit_date = timezone.now().date()

        # استخراج الحقول الإضافية
        client_signature = validated_data.pop("client_signature", None)
        schedule_visit = validated_data.pop("_schedule_visit", None)

        # إنشاء زيارة الصيانة
        maintenance_visit = MaintenanceVisit(
            **validated_data,
            maintenance_contract=maintenance_contract,
            visit_date=visit_date,
            schedule_visit=schedule_visit,
        )

        # ربط العميل
        if maintenance_contract.contract:
            maintenance_visit.client = maintenance_contract.contract.client
        elif maintenance_contract.subscription:
            maintenance_visit.client = maintenance_contract.subscription.client

        # معالجة التوقيع
        if client_signature:
            maintenance_visit.client_signature.save(
                "signature.jpg",
                ContentFile(decode_base64(client_signature)),
                save=False,
            )
        else:
            maintenance_visit.client_signature = None

        # إنشاء PDF
        generate_maintenance_visit_pdf(maintenance_visit)
        maintenance_visit.save()

        # إكمال الزيارة المجدولة وإعادة جدولة الزيارات المتبقية
        if schedule_visit:
            from apps.contracts.schedule_visit_service import ScheduleVisitService

            ScheduleVisitService.complete_visit_and_reschedule(
                maintenance_contract=maintenance_contract,
                completion_date=visit_date,
                technician=validated_data.get("maintenance"),
            )

        return maintenance_visit


class ScheduleVisitSerializer(serializers.ModelSerializer):
    """Serializer for ScheduleVisit model (read-only)"""

    maintenance = EmployeeSerializer(read_only=True)
    pdf_file = serializers.FileField(source="completed_visit.pdf_file")

    class Meta:
        model = ScheduleVisit
        fields = [
            "id",
            "visit_date",
            "completion_date",
            "maintenance",
            "pdf_file",
        ]


class ScheduleVisitCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating ScheduleVisit - only visit_date is allowed"""

    class Meta:
        model = ScheduleVisit
        fields = [
            "id",
            "visit_date",
        ]

    def validate_visit_date(self, value):
        """Validate visit_date is not in the past"""
        from django.utils import timezone

        if value < timezone.now().date():
            raise serializers.ValidationError(_("Visit date cannot be in the past"))
        return value

    def validate(self, data):
        """Validate visit_date does not exceed contract end_date"""
        visit_date = data.get("visit_date")

        # Get the maintenance contract from context
        maintenance_contract = self.context.get("maintenance_contract")
        if maintenance_contract and visit_date:
            if visit_date > maintenance_contract.end_date:
                raise serializers.ValidationError(
                    {
                        "visit_date": _(
                            f"Visit date cannot be after contract end date ({maintenance_contract.end_date})"
                        )
                    }
                )

        return data


class ScheduleVisitUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating ScheduleVisit - only visit_date can be updated"""

    class Meta:
        model = ScheduleVisit
        fields = [
            "id",
            "visit_date",
            "completion_date",
            "maintenance",
        ]
        read_only_fields = ["id"]

    def validate_visit_date(self, value):
        """Validate visit_date is not in the past"""
        from django.utils import timezone

        if value < timezone.now().date():
            raise serializers.ValidationError(_("Visit date cannot be in the past"))
        return value

    def validate(self, data):
        """Validate visit_date does not exceed contract end_date"""
        visit_date = data.get("visit_date")
        completion_date = data.get("completion_date")

        # Get the schedule visit and maintenance contract
        schedule_visit = self.instance
        if schedule_visit:
            maintenance_contract = schedule_visit.maintenance_contract

            # Check if visit_date exceeds contract end_date
            if visit_date and visit_date > maintenance_contract.end_date:
                raise serializers.ValidationError(
                    {
                        "visit_date": _(
                            f"Visit date cannot be after contract end date ({maintenance_contract.end_date})"
                        )
                    }
                )

        # Validate completion_date is after visit_date
        if completion_date and visit_date and completion_date < visit_date:
            raise serializers.ValidationError(
                {
                    "completion_date": _(
                        "Completion date must be after or equal to visit date"
                    )
                }
            )

        return data


class MaintenanceContractNoteSerializer(serializers.ModelSerializer):
    """Serializer for MaintenanceContractNote"""

    class Meta:
        model = MaintenanceContractNote
        fields = ["id", "note", "date"]
        read_only_fields = ["date"]


class MaintenanceContractNoteCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating MaintenanceContractNote"""

    class Meta:
        model = MaintenanceContractNote
        fields = ["id", "note", "date"]
        read_only_fields = ["id", "date"]


class SimpleMaintenanceContractSerializer(serializers.ModelSerializer):
    class Meta:
        model = MaintenanceContract
        fields = ["id"]


class PendingScheduleVisitSerializer(serializers.ModelSerializer):
    """Serializer for pending schedule visits without maintenance field"""

    class Meta:
        model = ScheduleVisit
        fields = [
            "id",
            "visit_date",
            "completion_date",
        ]


class MaintenanceContractForUserSerializer(serializers.ModelSerializer):
    elevator_no = serializers.CharField(
        source="elevator.elevator_no", read_only=True, allow_null=True
    )
    completed_visits = serializers.SerializerMethodField()
    total_visits = serializers.SerializerMethodField()
    last_visit_date = serializers.SerializerMethodField()  # ✅ جديد

    class Meta:
        model = MaintenanceContract
        fields = [
            "id",
            "elevator_no",
            "alternative_phone_1",
            "alternative_phone_2",
            "completed_visits",
            "total_visits",
            "last_visit_date",  # ✅ جديد
        ]

    def get_completed_visits(self, obj):
        return obj.schedule_visits.filter(completion_date__isnull=False).count()

    def get_total_visits(self, obj):
        return obj.schedule_visits.count()

    def get_last_visit_date(self, obj):
        """تاريخ آخر زيارة منفذة"""
        last_visit = (
            obj.schedule_visits.filter(completion_date__isnull=False)
            .order_by("-completion_date")
            .values_list("completion_date", flat=True)
            .first()
        )
        return last_visit if last_visit else "لا يوجد"


class BaseMaintenanceContractSerializer(serializers.ModelSerializer):
    no_of_visits_per_year = serializers.SerializerMethodField(read_only=True)
    total_visits = serializers.SerializerMethodField(read_only=True)
    has_upcoming_visit = serializers.BooleanField(read_only=True)
    last_completed_visit_date = serializers.SerializerMethodField(read_only=True)
    has_warranty = serializers.BooleanField(read_only=True)

    # ✅ الحقول الجديدة
    contract_no = serializers.CharField(read_only=True)
    elevator_no = serializers.CharField(source="elevator.elevator_no", read_only=True)
    subscription_no = serializers.CharField(
        source="subscription.subscription_no", read_only=True, allow_null=True
    )
    # region = serializers.CharField(source="contract.region", allow_null=True)
    source_display = serializers.SerializerMethodField()
    completed_visits_count = serializers.IntegerField(read_only=True)
    remaining_visits = serializers.IntegerField(read_only=True)
    next_visit_date = serializers.DateField(read_only=True, allow_null=True)
    days_overdue = serializers.IntegerField(read_only=True)

    class Meta:
        model = MaintenanceContract
        fields = [
            "id",
            # ✅ الحقول الجديدة
            "contract_no",
            "elevator",
            "elevator_no",
            "region",
            "value",
            "subscription",
            "subscription_no",
            "source",
            "source_display",
            # الحقول القديمة
            "maintenance_type",
            "value",
            "visit_frequency_months",
            "no_of_visits_per_year",
            "total_visits",
            "has_upcoming_visit",
            "is_important",
            "is_active",
            "alternative_phone_1",
            "alternative_phone_2",
            "has_warranty",
            "last_completed_visit_date",
            "start_date",
            "end_date",
            "installation_complete_date",
            "free_maintenance_period_end_date",
            # ✅ الحقول الجديدة المحسوبة
            "completed_visits_count",
            "remaining_visits",
            "next_visit_date",
            "days_overdue",
        ]

    def get_no_of_visits_per_year(self, obj) -> int:
        return obj.no_of_visits_per_year

    def get_total_visits(self, obj) -> int:
        return obj.total_visits

    def get_last_completed_visit_date(self, obj):
        return obj.last_completed_visit_date

    # ✅ دالة جديدة
    def get_source_display(self, obj):
        return {
            "key": obj.source,
            "value": "داخلي" if obj.source == "internal" else "خارجي",
        }


class ClientForMaintenanceContract(serializers.Serializer):
    """
    Serializer لبيانات العميل من عقد الصيانة
    يأخذ البيانات من الحقول الجديدة مع fallback للعميل الأصلي
    """

    id = serializers.SerializerMethodField()
    full_name_ar = serializers.SerializerMethodField()
    full_name_en = serializers.SerializerMethodField()
    address_ar = serializers.SerializerMethodField()
    address_en = serializers.SerializerMethodField()
    phone_number = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()
    region = serializers.SerializerMethodField()
    district = serializers.SerializerMethodField()
    city = serializers.SerializerMethodField()
    alternative_phone_1 = serializers.SerializerMethodField()
    alternative_phone_2 = serializers.SerializerMethodField()

    def get_id(self, mc):
        client = mc.client
        return client.id if client else None

    def get_full_name_ar(self, mc):
        if mc.client_name:
            return mc.client_name
        client = mc.client
        return client.full_name_ar if client else None

    def get_full_name_en(self, mc):
        client = mc.client
        return client.full_name_en if client else None

    def get_address_ar(self, mc):
        if mc.address:
            return mc.address
        client = mc.client
        return client.address_ar if client else None

    def get_address_en(self, mc):
        client = mc.client
        return client.address_en if client else None

    def get_phone_number(self, mc):
        if mc.client_phone:
            return mc.client_phone
        client = mc.client
        return str(client.phone_number) if client and client.phone_number else None

    def get_location(self, mc):
        if mc.location:
            return mc.location
        if mc.contract:
            return mc.contract.location
        client = mc.client
        return client.location if client else None

    def get_region(self, mc):
        if mc.region:
            return mc.region
        if mc.contract:
            return mc.contract.region
        return None

    def get_district(self, mc):
        if mc.district:
            return {"id": mc.district.id, "name": mc.district.name}
        return None

    def get_city(self, mc):
        if mc.contract:
            return mc.contract.city
        client = mc.client
        return client.city if client else None

    def get_alternative_phone_1(self, mc):
        return mc.alternative_phone_1

    def get_alternative_phone_2(self, mc):
        return mc.alternative_phone_2


class MaintenanceContractSerializer(BaseMaintenanceContractSerializer):
    client = serializers.SerializerMethodField()  # ✅ تغيير
    maintenance_type = serializers.SerializerMethodField()
    maintenance_type_display = serializers.SerializerMethodField()  # ✅ جديد
    contract_number = serializers.CharField(
        read_only=True, source="contract.contract_number"
    )
    # ✅ الحقول الجديدة
    client_name = serializers.SerializerMethodField()
    client_phone = serializers.SerializerMethodField()
    district = serializers.SerializerMethodField()
    status_display = serializers.CharField(read_only=True)
    region = serializers.SerializerMethodField()
    address = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()

    class Meta(BaseMaintenanceContractSerializer.Meta):
        fields = [
            *BaseMaintenanceContractSerializer.Meta.fields,
            "client",
            "contract",
            "contract_number",
            # ✅ الحقول الجديدة
            "client_name",
            "client_phone",
            "region",
            "address",
            "is_data_complete",
            "location",
            "district",
            "maintenance_type_display",
            "status_display",
        ]

    def get_client(self, obj):
        """بيانات العميل من الحقول الجديدة مع fallback"""
        return ClientForMaintenanceContract(obj).data

    def get_maintenance_type(self, maintenance_contract) -> dict[str, str]:
        return as_key_value(MaintenanceType(maintenance_contract.maintenance_type))

    # ✅ دوال جديدة
    def get_maintenance_type_display(self, obj):
        return {
            "key": obj.maintenance_type,
            "value": "مجاني" if obj.maintenance_type == "free" else "مدفوع",
        }

    def get_client_name(self, obj):
        # الحقل الجديد أولاً
        if obj.client_name:
            return obj.client_name
        # fallback للطريقة القديمة
        client = obj.client
        return client.full_name_ar if client else None

    def get_client_phone(self, obj):
        # الحقل الجديد أولاً
        if obj.client_phone:
            return obj.client_phone
        # fallback للطريقة القديمة
        client = obj.client
        return str(client.phone_number) if client and client.phone_number else None

    def get_region(self, obj):
        # الحقل الجديد أولاً
        if obj.region:
            return obj.region
        # fallback للطريقة القديمة
        if obj.contract:
            return obj.contract.region
        return None

    def get_address(self, obj):
        # الحقل الجديد أولاً
        if obj.address:
            return obj.address
        # fallback للطريقة القديمة
        client = obj.client
        return client.address_ar if client else None

    def get_location(self, obj):
        # الحقل الجديد أولاً
        if obj.location:
            return obj.location
        # fallback للطريقة القديمة
        if obj.contract:
            return obj.contract.location
        return None

    def get_district(self, obj):
        if obj.district:
            return {"id": obj.district.id, "name": obj.district.name}
        return None


class MaintenanceContractRetrieveSerializer(MaintenanceContractSerializer):
    schedule_visits = ScheduleVisitSerializer(many=True, read_only=True)
    visits = MaintenanceContractVisitSerializer(many=True, read_only=True)
    notes = MaintenanceContractNoteSerializer(many=True, read_only=True)
    # ✅ الحقول الجديدة

    class Meta(MaintenanceContractSerializer.Meta):
        fields = [
            *MaintenanceContractSerializer.Meta.fields,
            "contract_id",
            "schedule_visits",
            "address",
            "location",
            "visits",
            "notes",
        ]


class OverdueMaintenanceContractSerializer(MaintenanceContractSerializer):
    """
    Serializer for maintenance contracts with overdue visits.
    """

    # ✅ يجب تعريف هذه الحقول كـ SerializerMethodField
    overdue_visits_count = serializers.SerializerMethodField()
    earliest_overdue_date = serializers.SerializerMethodField()
    days_overdue_from_last_visit = serializers.SerializerMethodField()

    schedule_visits = ScheduleVisitSerializer(many=True, read_only=True)
    visits = MaintenanceContractVisitSerializer(many=True, read_only=True)
    overdue_visits = ScheduleVisitSerializer(
        many=True, read_only=True, source="schedule_visits"
    )

    class Meta(MaintenanceContractSerializer.Meta):
        fields = [
            *MaintenanceContractSerializer.Meta.fields,
            "contract_id",
            "overdue_visits_count",
            "earliest_overdue_date",
            "days_overdue_from_last_visit",
            "overdue_visits",
            "schedule_visits",
            "visits",
        ]

    def get_overdue_visits_count(self, obj) -> int:
        """Return the count of overdue visits from annotation or calculate"""
        # إذا كان موجود كـ annotation من الـ ViewSet
        if hasattr(obj, "overdue_visits_count"):
            return obj.overdue_visits_count
        # حساب يدوي
        from django.utils import timezone

        today = timezone.now().date()
        return obj.schedule_visits.filter(
            visit_date__lte=today, completion_date__isnull=True
        ).count()

    def get_earliest_overdue_date(self, obj):
        """Return the earliest overdue visit date"""
        from django.utils import timezone

        today = timezone.now().date()
        overdue_visit = (
            obj.schedule_visits.filter(
                visit_date__lte=today, completion_date__isnull=True
            )
            .order_by("visit_date")
            .first()
        )
        return overdue_visit.visit_date if overdue_visit else None

    def get_days_overdue_from_last_visit(self, obj) -> int | None:
        """Calculate the number of days overdue from the earliest overdue visit"""
        from django.utils import timezone

        today = timezone.now().date()
        overdue_visit = (
            obj.schedule_visits.filter(
                visit_date__lte=today, completion_date__isnull=True
            )
            .order_by("visit_date")
            .first()
        )
        if overdue_visit:
            return (today - overdue_visit.visit_date).days
        return None


class MaintenanceContractUpdateSerializer(BaseMaintenanceContractSerializer):
    subscription_no = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        write_only=True,
        help_text="رقم الاشتراك - إذا غير موجود سيتم إنشاؤه",
    )
    region = serializers.CharField(required=False, allow_null=True, allow_blank=True)

    class Meta(BaseMaintenanceContractSerializer.Meta):
        fields = [
            "id",
            "subscription_no",
            "visit_frequency_months",
            "maintenance_type",
            "value",
            "is_important",
            "is_active",
            "alternative_phone_1",
            "alternative_phone_2",
            "start_date",
            "end_date",
            "installation_complete_date",
            "free_maintenance_period_end_date",
            "district",
            # ✅ الحقول الجديدة
            "client_name",
            "client_phone",
            "region",
            "address",
            "location",
        ]

    @transaction.atomic
    def update(self, instance, validated_data):
        from apps.contracts.models import MaintenanceSubscription

        subscription_no = validated_data.pop("subscription_no", None)

        if subscription_no:
            subscription, created = MaintenanceSubscription.objects.get_or_create(
                subscription_no=subscription_no,
                defaults={"client": instance.client},
            )
            instance.subscription = subscription

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        instance.is_data_complete = True  # ✅ تم إكمال البيانات
        instance.save()
        return instance


class MaintenanceContractCreateSerializer(BaseMaintenanceContractSerializer):
    elevator_id = serializers.IntegerField(write_only=True, required=False)

    class Meta(BaseMaintenanceContractSerializer.Meta):
        fields = [
            "id",
            "elevator_id",
            "subscription",
            "source",
            "maintenance_type",
            "value",
            "visit_frequency_months",
            "start_date",
            "end_date",
            "installation_complete_date",
            "free_maintenance_period_end_date",
            "alternative_phone_1",
            "alternative_phone_2",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if field_name not in ["id"]:
                field.required = False
                field.allow_null = True


class ContractAttachmentSerializer(serializers.ModelSerializer):
    filename = serializers.SerializerMethodField()

    class Meta:
        model = ContractAttachment
        fields = ["id", "file", "filename"]

    def get_filename(self, obj) -> str:
        return os.path.basename(obj.file.name)


class ContractNoteSerializer(serializers.ModelSerializer):
    """
    Serializer للملاحظات العامة على العقود
    """

    attachments = ContractAttachmentSerializer(many=True, read_only=True)
    client_name = serializers.CharField(
        source="contract.client.full_name_ar", read_only=True
    )
    contract_number = serializers.CharField(
        source="contract.contract_number", read_only=True
    )
    client_phone = serializers.SerializerMethodField()
    branch_name = serializers.CharField(
        source="contract.client.sales_rep.branch.name", read_only=True
    )
    sales_rep_name = serializers.CharField(
        source="contract.client.sales_rep.full_name", read_only=True
    )

    class Meta:
        model = ContractNote
        fields = [
            "id",
            "action",
            "description",
            "attachments",
            "created_at",
            "client_name",
            "contract_number",
            "client_phone",
            "branch_name",
            "sales_rep_name",
            "is_approved",
            "approval_rejection_reason",
            "is_executed",
        ]

    def get_client_phone(self, note) -> str:
        """Get formatted client phone number"""
        phone = note.contract.client.phone_number
        if phone:
            return str(phone)
        return "غير محدد"


class ContractNoteCreateSerializer(serializers.ModelSerializer):
    """
    Serializer لإنشاء ملاحظات عامة على العقود
    """

    attachments = serializers.ListField(
        child=serializers.FileField(), required=False, write_only=True
    )

    class Meta:
        model = ContractNote
        fields = [
            "id",
            "action",
            "description",
            "attachments",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    @transaction.atomic
    def create(self, validated_data):
        from apps.contracts.email import send_manufacturing_request_email

        attachments = validated_data.pop("attachments", [])
        validated_data["contract_id"] = self.context["contract_id"]
        note = ContractNote.objects.create(**validated_data)
        if attachments:
            ContractAttachment.objects.bulk_create(
                [
                    ContractAttachment(contract_note=note, file=attachment)
                    for attachment in attachments
                ]
            )

        return note


class ContractPhaseSerializer(serializers.ModelSerializer):
    phase = serializers.SerializerMethodField()

    class Meta:
        model = ContractPhase
        fields = ["id", "phase", "start_date", "end_date"]

    def get_phase(self, contract_phase) -> dict[str, str]:
        return as_key_value(Phase(contract_phase.phase))


class SimpleContractSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contract
        fields = ["id", "contract_number"]


class ContractPartySerializer(serializers.Serializer):
    company_name = serializers.CharField()
    commerical_registration_number = serializers.CharField()
    tax_number = serializers.CharField()
    telephone = serializers.CharField()
    phone_number = serializers.CharField()
    email = serializers.CharField()
    address = serializers.CharField()
    building_number = serializers.CharField()
    postal_code = serializers.CharField()


class PaymentStrategySerializer(serializers.Serializer):
    description = serializers.CharField()
    percentage = serializers.FloatField(min_value=0, max_value=100)


class BankAccountSerializer(serializers.Serializer):
    bank_name = serializers.CharField()
    first_number = serializers.CharField()
    second_number = serializers.CharField()


class ContractCreateSerializer(serializers.ModelSerializer):
    first_party = ContractPartySerializer()
    second_party = ContractPartySerializer()
    contract_subject = serializers.ListField(child=serializers.CharField())
    contract_terms = serializers.ListField(
        child=serializers.CharField(), required=False, allow_empty=True, default=list
    )
    payment_strategy = PaymentStrategySerializer(many=True)
    bank_accounts = BankAccountSerializer(many=True)
    # install_comm_schedule = serializers.ListField(child=serializers.CharField())  # Commented out - not used
    free_maintenance = serializers.ListField(child=serializers.CharField())
    warranty = serializers.ListField(child=serializers.CharField())
    supply_install_comm_period = serializers.ListField(child=serializers.CharField())
    validity_period = serializers.ListField(child=serializers.CharField())
    quote_ids = serializers.PrimaryKeyRelatedField(
        queryset=Quote.objects.all(),
        many=True,
        write_only=True,
        required=False,
        help_text=_("At least one quote is required when creating a contract."),
    )

    class Meta:
        model = Contract
        fields = [
            "id",
            "client",
            "contract_number",
            "contract_value",
            "elevators_quantity",
            "creating_date",
            "elevator_ownership",
            "contract_termination",
            "late_payment",
            "city",
            "region",
            "location",
            "contract_subject",
            "contract_terms",
            "first_party",
            "second_party",
            "payment_strategy",
            "bank_accounts",
            # "install_comm_schedule",  # Commented out - not used
            "free_maintenance",
            "warranty",
            "supply_install_comm_period",
            "validity_period",
            "quote_ids",
        ]
        read_only_fields = ["id", "contract_number"]

    def validate_payment_strategy(self, value):
        """Ensure payment_strategy is a list."""
        if value is None:
            return []
        if not isinstance(value, (list, tuple)):
            raise serializers.ValidationError(
                _("payment_strategy must be a list of payment items.")
            )
        return list(value)

    def validate(self, attrs):
        """Validate that all quotes belong to the same client."""
        quotes = attrs.get("quote_ids", [])
        client = attrs.get("client")

        if quotes and client:
            for quote in quotes:
                if quote.client_id != client.id:
                    raise serializers.ValidationError(
                        {
                            "quote_ids": _(
                                "All quotes must belong to the same client as the contract."
                            )
                        }
                    )

        return attrs

    def _convert_payment_strategy_to_installments(self, payment_strategy: list) -> list:
        """Convert payment_strategy to installments data format."""
        from decimal import Decimal

        # Ensure payment_strategy is a list (handle edge cases)
        if not payment_strategy:
            return []

        installments_data = []
        for idx, item in enumerate(payment_strategy):
            # Convert DRF ReturnDict to regular dict if needed
            item_dict = dict(item) if hasattr(item, "items") else item
            installments_data.append(
                {
                    "description": item_dict["description"],
                    "percentage": Decimal(str(item_dict["percentage"])),
                    "order": idx + 1,
                }
            )
        return installments_data

    @transaction.atomic
    def save(self, **kwargs):
        quotes = self.validated_data.pop("quote_ids", [])
        payment_strategy = self.validated_data.get("payment_strategy", [])

        # Ensure payment_strategy is a list
        if payment_strategy and not isinstance(payment_strategy, (list, tuple)):
            payment_strategy = list(payment_strategy)

        contract = Contract(**self.validated_data)
        if quotes:
            first_quote = quotes[0]
            contract.contract_number = first_quote.quote_number
        contract.save()

        generate_contract_pdf(contract)
        contract.save(update_fields=["pdf_file"])
        # Set quotes for the contract
        if quotes:
            contract.quotes.set(quotes)

        # Create installments automatically from payment_strategy
        if payment_strategy:
            installments_data = self._convert_payment_strategy_to_installments(
                payment_strategy
            )
            InstallmentService.create_installments_for_contract(
                contract=contract,
                installments_data=installments_data,
            )

        return contract


class ContractValueChangeLogSerializer(serializers.ModelSerializer):
    """Serializer for contract value change history."""

    changed_by_name = serializers.CharField(
        source="changed_by.full_name", read_only=True
    )

    class Meta:
        model = ContractValueChangeLog
        fields = [
            "id",
            "old_value",
            "new_value",
            "total_received",
            "changed_by_name",
            "created_at",
        ]


class ContractUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating contracts (without installments and payment_strategy)."""

    first_party = ContractPartySerializer()
    second_party = ContractPartySerializer()
    contract_subject = serializers.ListField(child=serializers.CharField())
    contract_terms = serializers.ListField(
        child=serializers.CharField(), required=False, allow_empty=True, default=list
    )
    bank_accounts = BankAccountSerializer(many=True)
    free_maintenance = serializers.ListField(child=serializers.CharField())
    warranty = serializers.ListField(child=serializers.CharField())
    supply_install_comm_period = serializers.ListField(child=serializers.CharField())
    validity_period = serializers.ListField(child=serializers.CharField())
    quote_ids = serializers.PrimaryKeyRelatedField(
        queryset=Quote.objects.all(),
        many=True,
        write_only=True,
        required=False,
        help_text=_("Optional: Update the quotes associated with this contract."),
    )

    class Meta:
        model = Contract
        fields = [
            "id",
            "client",
            "contract_number",
            "contract_value",
            "elevators_quantity",
            "creating_date",
            "elevator_ownership",
            "contract_termination",
            "late_payment",
            "city",
            "region",
            "location",
            "contract_subject",
            "contract_terms",
            "first_party",
            "second_party",
            "bank_accounts",
            "free_maintenance",
            "warranty",
            "supply_install_comm_period",
            "validity_period",
            "quote_ids",
        ]
        read_only_fields = ["id", "contract_number"]

    def validate(self, attrs):
        """Validate that all quotes belong to the same client."""
        quotes = attrs.get("quote_ids")
        instance = self.instance
        client = attrs.get("client", instance.client if instance else None)

        if quotes and client:
            for quote in quotes:
                if quote.client_id != client.id:
                    raise serializers.ValidationError(
                        {
                            "quote_ids": _(
                                "All quotes must belong to the same client as the contract."
                            )
                        }
                    )

        return attrs

    @transaction.atomic
    def update(self, instance, validated_data):
        """تحديث العقد مع إعادة حساب الأقساط بشكل صحيح."""

        old_value = instance.contract_value
        new_value = validated_data.get("contract_value", old_value)
        user = self.context["request"].user

        # معالجة تحديث quotes
        quotes = validated_data.pop("quote_ids", None)
        if quotes is not None:
            instance.quotes.set(quotes)

        # تحديث حقول العقد
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        # معالجة تغيير قيمة العقد
        if new_value != old_value:
            # ✅ إعادة حساب الأقساط (يحافظ على paid_amount!)
            recalculation_result = (
                InstallmentRecalculationService.recalculate_on_value_change(
                    contract=instance,
                    new_value=new_value,
                )
            )

            # إنشاء سجل التدقيق
            ContractValueChangeLog.objects.create(
                contract=instance,
                old_value=old_value,
                new_value=new_value,
                total_received=recalculation_result.total_paid,
                changed_by=user,
            )

            # ⚠️ تحذير إذا كان المدفوع أكثر من قيمة العقد الجديدة
            if recalculation_result.has_excess_payment:
                # يمكنك إضافة منطق هنا مثل:
                # - إرسال إشعار للمحاسب
                # - تسجيل في log
                # - إنشاء رصيد للعميل
                pass

        # إعادة إنشاء PDF
        generate_contract_pdf(instance)
        instance.save()

        return instance


class ContractEditDataSerializer(serializers.ModelSerializer):
    """
    Serializer for retrieving contract data for editing.
    Returns the same fields as ContractUpdateSerializer plus payment_strategy.
    """

    first_party = ContractPartySerializer()
    second_party = ContractPartySerializer()
    payment_strategy = PaymentStrategySerializer(many=True)
    bank_accounts = BankAccountSerializer(many=True)
    quote_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        read_only=True,
        source="quotes",
    )

    class Meta:
        model = Contract
        fields = [
            "id",
            "client",
            "contract_number",
            "contract_value",
            "elevators_quantity",
            "creating_date",
            "elevator_ownership",
            "contract_termination",
            "late_payment",
            "city",
            "region",
            "location",
            "contract_subject",
            "contract_terms",
            "first_party",
            "second_party",
            "payment_strategy",
            "bank_accounts",
            "free_maintenance",
            "warranty",
            "supply_install_comm_period",
            "validity_period",
            "quote_ids",
        ]
        read_only_fields = fields


class ContractListSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(read_only=True, source="client.full_name_ar")
    client_phone_number = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    has_reminder = serializers.BooleanField(read_only=True)

    class Meta:
        model = Contract
        fields = [
            "id",
            "client_id",
            "client_name",
            "client_phone_number",
            "contract_number",
            "status",
            "creating_date",
            "city",
            "region",
            "pdf_file",
            "signed",
            "has_reminder",
        ]

    def get_status(self, contract) -> dict[str, str]:
        return as_key_value(ContractStatus(contract.status))

    def get_client_phone_number(self, contract) -> str:
        return get_phone_number(contract.client.phone_number)


class PreMaintenanceContractSerializer(serializers.ModelSerializer):
    """Serializer for contracts in PRE_MAINTENANCE stage"""

    client_name = serializers.CharField(source="client.full_name_ar", read_only=True)
    sales_rep_name = serializers.CharField(
        source="client.sales_rep.full_name", read_only=True
    )
    branch_name = serializers.CharField(
        source="client.sales_rep.branch.name", read_only=True
    )

    class Meta:
        model = Contract
        fields = [
            "id",
            "client_name",
            "contract_number",
            "sales_rep_name",
            "branch_name",
        ]


class ContractReminderSerializer(serializers.ModelSerializer):
    """Serializer for ContractReminder model"""

    class Meta:
        model = ContractReminder
        fields = ["id", "date", "email", "description", "created_at"]
        read_only_fields = ["id", "created_at"]

    def create(self, validated_data):
        validated_data["contract_id"] = self.context["contract_id"]
        return ContractReminder.objects.create(**validated_data)


class ExchangeTransactionContractSerializer(serializers.ModelSerializer):
    transaction_type = serializers.SerializerMethodField()

    class Meta:
        model = Transaction
        fields = ["id", "reference_number", "transaction_type", "date"]

    def get_transaction_type(self, obj):
        return {
            "key": obj.transaction_type,
            "value": obj.get_transaction_type_display(),
        }


class ContractRetrieveSerializer(ContractListSerializer):
    elevators = ElevatorSerializer(many=True, read_only=True)
    phases = ContractPhaseSerializer(many=True, read_only=True)
    notes = ContractNoteSerializer(many=True, read_only=True)
    maintenance_contracts = MaintenanceContractSerializer(many=True, read_only=True)
    total_transactions = serializers.IntegerField(read_only=True)
    reminders = ContractReminderSerializer(many=True, read_only=True)
    installments = InstallmentListSerializer(many=True, read_only=True)
    installments_summary = serializers.SerializerMethodField()
    quotes = QuoteSerializer(many=True, read_only=True)
    available_elevators_for_maintenance_count = serializers.SerializerMethodField()
    value_change_logs = ContractValueChangeLogSerializer(many=True, read_only=True)
    stage_transition_requests = serializers.SerializerMethodField()
    manufacturing_requests = serializers.SerializerMethodField()

    class Meta(ContractListSerializer.Meta):
        fields = [
            *ContractListSerializer.Meta.fields,
            "signing_rejection_reason",
            "contract_value",
            "phases",
            "elevators",
            "maintenance_contracts",
            "notes",
            "total_transactions",
            "reminders",
            "installments",
            "installments_summary",
            "quotes",
            "value_change_logs",
            "available_elevators_for_maintenance_count",
            "stage_transition_requests",
            "manufacturing_requests",
        ]

    def get_installments_summary(self, obj) -> dict:
        summary = InstallmentService.get_contract_installment_summary(obj.id)
        return ContractInstallmentsSummarySerializer(summary).data

    def get_stage_transition_requests(self, obj):
        """Return stage transition requests for this contract"""
        from apps.contracts.serializers import StageTransitionRequestSerializer

        requests = (
            obj.stage_transition_requests.select_related("created_by", "responsed_by")
            .prefetch_related("attachments", "manufacturing_requests__attachments")
            .order_by("-created_at")
        )
        return StageTransitionRequestSerializer(requests, many=True).data

    def get_manufacturing_requests(self, obj):
        """Return manufacturing requests for this contract"""
        from apps.contracts.serializers import ManufacturingRequestSerializer

        requests = (
            obj.manufacturing_requests.select_related(
                "stage_transition_request",
                "created_by",
                "responsed_by",
                "contract__client__sales_rep__branch",
            )
            .prefetch_related("attachments")
            .order_by("-created_at")
        )
        return ManufacturingRequestSerializer(requests, many=True).data

    def get_available_elevators_for_maintenance_count(self, obj) -> int:
        """عدد المصاعد القابلة للنقل للصيانة"""
        from apps.contracts.models import (
            ElevatorMaintenanceTransferRequest,
            MaintenanceContract,
        )

        # المصاعد التي لها طلب معلق
        pending_ids = ElevatorMaintenanceTransferRequest.objects.filter(
            elevator__contract=obj,
            is_approved__isnull=True,
        ).values_list("elevator_id", flat=True)

        # المصاعد التي لها عقد صيانة سارٍ
        in_maintenance_ids = MaintenanceContract.objects.filter(
            elevator__contract=obj,
            is_active=True,
        ).values_list("elevator_id", flat=True)

        excluded_ids = set(pending_ids) | set(in_maintenance_ids)

        return obj.elevators.exclude(id__in=excluded_ids).count()


class ChangeContractStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            ContractStatus.PRE_STAGE_TWO,
            ContractStatus.STAGE_TWO,
            ContractStatus.PRE_STAGE_THREE,
            ContractStatus.STAGE_THREE,
        ]
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        status = attrs.get("status")
        contract = self.context["view"].get_object()

        # Check if contract is signed (True, not just truthy)
        if contract.signed is not True:
            raise serializers.ValidationError(
                _("Contract must be signed before changing status.")
            )

        ORDERED_STATUS = {
            status: idx for idx, status in enumerate(ContractStatus.values)
        }

        if ORDERED_STATUS[contract.status] >= ORDERED_STATUS[status]:
            raise serializers.ValidationError(
                _("You can't change contract status to a previous status.")
            )

        attrs["contract"] = contract
        return attrs

    def save(self, **kwargs):
        from apps.contracts.email import (
            send_pre_stage_two_request_notification,
            send_pre_stage_three_request_notification,
        )

        contract = self.validated_data["contract"]
        new_status = self.validated_data["status"]

        # Send email notifications for new stages
        try:
            if new_status == ContractStatus.PRE_STAGE_TWO:
                send_pre_stage_two_request_notification(contract)
            elif new_status == ContractStatus.PRE_STAGE_THREE:
                send_pre_stage_three_request_notification(contract)
        except Exception as e:
            print(f"Failed to send stage transition email: {e}")

        return contract.transition_to_status(new_status, triggered_by="change_status")


class SignContractSerializer(serializers.Serializer):
    signed = serializers.BooleanField(required=True)
    signing_rejection_reason = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        contract = self.context["view"].get_object()

        # Check if contract is already signed or rejected
        if contract.signed is not None:
            raise serializers.ValidationError(
                _("Contract has already been signed or rejected.")
            )

        # If rejecting (signed=False), signing_rejection_reason is required
        if not attrs.get("signed"):
            if not attrs.get("signing_rejection_reason"):
                raise serializers.ValidationError(
                    {
                        "signing_rejection_reason": _(
                            "Signing rejection reason is required when rejecting."
                        )
                    }
                )

        attrs["contract"] = contract
        return attrs

    def save(self, **kwargs):
        contract = self.validated_data["contract"]
        signed = self.validated_data["signed"]

        contract.signed = signed

        if not signed:
            contract.signing_rejection_reason = self.validated_data.get(
                "signing_rejection_reason", ""
            )
            contract.save(
                update_fields=["signed", "signing_rejection_reason", "updated_at"]
            )
        else:
            contract.save(update_fields=["signed", "updated_at"])

        # Send email notification to sales rep
        try:
            send_contract_signing_email(contract, signed)
        except Exception as e:
            # Log error but don't fail the request
            print(f"Failed to send contract signing email: {e}")

        return contract


class ClientForMaintenance(serializers.Serializer):
    """
    Serializer لبيانات العميل من عقد الصيانة
    يأخذ البيانات من أول عقد صيانة مع fallback للعميل الأصلي
    """

    id = serializers.SerializerMethodField()
    full_name_ar = serializers.SerializerMethodField()
    full_name_en = serializers.SerializerMethodField()
    address_ar = serializers.SerializerMethodField()
    address_en = serializers.SerializerMethodField()
    phone_number = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()
    region = serializers.SerializerMethodField()
    district = serializers.SerializerMethodField()
    city = serializers.SerializerMethodField()
    alternative_phone_1 = serializers.SerializerMethodField()
    alternative_phone_2 = serializers.SerializerMethodField()

    def _get_first_contract(self, subscription):
        """جلب أول عقد صيانة"""
        if hasattr(subscription, "_prefetched_first_contract"):
            return subscription._prefetched_first_contract
        return subscription.contracts.first()

    def get_id(self, subscription):
        client = subscription.client
        return client.id if client else None

    def get_full_name_ar(self, subscription):
        first_mc = self._get_first_contract(subscription)
        if first_mc and first_mc.client_name:
            return first_mc.client_name
        client = subscription.client
        return client.full_name_ar if client else None

    def get_full_name_en(self, subscription):
        client = subscription.client
        return client.full_name_en if client else None

    def get_address_ar(self, subscription):
        first_mc = self._get_first_contract(subscription)
        if first_mc and first_mc.address:
            return first_mc.address
        client = subscription.client
        return client.address_ar if client else None

    def get_address_en(self, subscription):
        client = subscription.client
        return client.address_en if client else None

    def get_phone_number(self, subscription):
        first_mc = self._get_first_contract(subscription)
        if first_mc and first_mc.client_phone:
            return first_mc.client_phone
        client = subscription.client
        return str(client.phone_number) if client and client.phone_number else None

    def get_location(self, subscription):
        first_mc = self._get_first_contract(subscription)
        if first_mc and first_mc.location:
            return first_mc.location
        client = subscription.client
        return client.location if client else None

    def get_region(self, subscription):
        first_mc = self._get_first_contract(subscription)
        if first_mc and first_mc.region:
            return first_mc.region
        if first_mc and first_mc.contract:
            return first_mc.contract.region
        return None

    def get_district(self, subscription):
        first_mc = self._get_first_contract(subscription)
        if first_mc and first_mc.district:
            return first_mc.district.name
        return None

    def get_city(self, subscription):
        first_mc = self._get_first_contract(subscription)
        if first_mc and first_mc.contract:
            return first_mc.contract.city
        client = subscription.client
        return client.city if client else None

    def get_alternative_phone_1(self, subscription):
        first_mc = self._get_first_contract(subscription)
        if first_mc:
            return first_mc.alternative_phone_1
        return None

    def get_alternative_phone_2(self, subscription):
        first_mc = self._get_first_contract(subscription)
        if first_mc:
            return first_mc.alternative_phone_2
        return None


class MaintenanceUserContractSerializer(serializers.ModelSerializer):
    client = serializers.SerializerMethodField()
    maintenance_contracts = MaintenanceContractForUserSerializer(
        many=True,
        read_only=True,
        source="contracts",
    )

    class Meta:
        model = MaintenanceSubscription
        fields = [
            "id",
            "subscription_no",
            "client",
            "maintenance_contracts",
        ]

    def get_client(self, subscription):
        return ClientForMaintenance(subscription).data


# Serializer


class TechnicianVisitSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(
        source="maintenance_contract.client_name", read_only=True
    )
    client_phone = serializers.CharField(
        source="maintenance_contract.client_phone", read_only=True
    )
    subscription_no = serializers.CharField(
        source="maintenance_contract.subscription.subscription_no",
        read_only=True,
        allow_null=True,
    )
    elevator_no = serializers.CharField(
        source="maintenance_contract.elevator.elevator_no",
        read_only=True,
        allow_null=True,
    )
    visit_type = serializers.SerializerMethodField()

    class Meta:
        model = MaintenanceVisit
        fields = [
            "id",
            "client_name",
            "client_phone",
            "subscription_no",
            "elevator_no",
            "visit_type",
            "visit_date",
            "pdf_file",
        ]

    def get_visit_type(self, obj):
        return as_key_value(MaintenanceVisitType(obj.visit_type))


class CostCenterSerializer(serializers.ModelSerializer):
    client = ClientSerializer(read_only=True)
    branch = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()

    class Meta:
        model = Contract
        fields = ["client", "id", "contract_number", "status", "branch"]

    def get_branch(self, obj) -> dict[str, Any]:
        return {
            "id": obj.client.sales_rep.branch.id,
            "name": obj.client.sales_rep.branch.name,
        }

    def get_status(self, obj):
        return as_key_value(ContractStatus(obj.status))


class ApproveNoteSerializer(serializers.Serializer):
    """Serializer for approving a contract note"""

    pass  # No additional fields required for approval


class RejectNoteSerializer(serializers.Serializer):
    """Serializer for rejecting a contract note"""

    rejection_reason = serializers.CharField(required=True)


class StageContractStageTransitionSerializer(serializers.ModelSerializer):
    """Serializer مبسط لطلبات النقل المرحلي ضمن stage-contracts"""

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
        return as_key_value(TransitionType(obj.transition_type))


class StageContractSerializer(serializers.ModelSerializer):
    """
    Serializer للعقود في المراحل:
    - Operation
    - Pre-Stage Two (ما قبل المرحلة الثانية)
    - Pre-Stage Three (ما قبل المرحلة الثالثة)
    - Pre-Maintenance
    """

    client = ClientSerializer(read_only=True)
    status = serializers.SerializerMethodField()
    sales_rep_name = serializers.CharField(
        source="client.sales_rep.full_name", read_only=True
    )
    branch_name = serializers.CharField(
        source="client.sales_rep.branch.name", read_only=True
    )
    stage_transition_requests = serializers.SerializerMethodField()

    class Meta:
        model = Contract
        fields = [
            "id",
            "contract_number",
            "contract_value",
            "elevators_quantity",
            "creating_date",
            "status",
            "city",
            "region",
            "client",
            "sales_rep_name",
            "branch_name",
            "stage_transition_requests",
            "created_at",
            "updated_at",
        ]

    def get_status(self, obj):
        return as_key_value(ContractStatus(obj.status))

    def get_stage_transition_requests(self, obj):
        # Use prefetched data (already ordered by -created_at from ViewSet)
        requests = obj.stage_transition_requests.all()
        return StageContractStageTransitionSerializer(requests, many=True).data


class ClearedContractCreateSerializer(serializers.ModelSerializer):
    """
    Serializer لإنشاء عقد في مرحلة خالصة مباشرة.
    يستخدم للصرف من المستودعات بدون المرور بالمراحل الأخرى.
    """

    client_name = serializers.CharField(write_only=True)
    city = serializers.CharField(write_only=True)

    class Meta:
        model = Contract
        fields = [
            "id",
            "contract_number",
            "client_name",
            "city",
        ]
        read_only_fields = ["id", "contract_number"]

    def validate_client_name(self, value):
        """التحقق من اسم العميل"""
        if not value or len(value.strip()) < 2:
            raise serializers.ValidationError(
                _("اسم العميل مطلوب ويجب أن يكون حرفين على الأقل")
            )
        return value.strip()

    @transaction.atomic
    def create(self, validated_data):
        import random
        from apps.authentication.models import User

        sales_rep = User.objects.filter(id=23).first()

        client_name = validated_data.pop("client_name")
        city = validated_data.pop("city")
        unique_phone = f"0{random.randint(100000000, 999999999)}"

        # إنشاء العميل الجديد بقيم افتراضية
        client = Client.objects.create(
            full_name_ar=client_name,
            full_name_en="-",
            phone_number=unique_phone,
            city=city,
            address_ar="-",
            address_en="-",
            source="other",
            type="individual",
            sales_rep=sales_rep,
            note="عميل مرحلة خالصة - للصرف من المستودعات",
        )

        # إنشاء العقد في مرحلة خالصة مباشرة
        contract = Contract.objects.create(
            client=client,
            contract_value=0,
            elevators_quantity=1,
            creating_date=timezone.now().date(),
            elevator_ownership="-",
            contract_termination="-",
            late_payment="-",
            status=ContractStatus.CLEARED,
            signed=True,
            contract_subject=[],
            contract_terms=[],
            first_party={},
            second_party={},
            payment_strategy=[],
            bank_accounts=[],
            install_comm_schedule=[],
            free_maintenance=[],
            warranty=[],
            supply_install_comm_period=[],
            validity_period=[],
            city="-",
            region="-",
        )

        # إنشاء المرحلة
        ContractPhase.objects.create(
            contract=contract,
            phase=Phase.CLEARED,
        )

        return contract


# ============= Stage Transition Request Serializers =============


class StageTransitionAttachmentSerializer(serializers.ModelSerializer):
    """Serializer for stage transition attachments"""

    filename = serializers.SerializerMethodField()

    class Meta:
        model = StageTransitionAttachment
        fields = ["id", "file", "filename"]

    def get_filename(self, obj):
        return os.path.basename(obj.file.name)


class StageTransitionRequestSerializer(serializers.ModelSerializer):
    """للقراءة فقط - عرض القائمة والتفاصيل"""

    attachments = StageTransitionAttachmentSerializer(many=True, read_only=True)
    transition_type = serializers.SerializerMethodField()
    client_name = serializers.CharField(
        source="contract.client.full_name_ar", read_only=True
    )
    client_phone = serializers.CharField(
        source="contract.client.phone_number", read_only=True
    )
    contract_number = serializers.CharField(
        source="contract.contract_number", read_only=True
    )
    contract_creating_date = serializers.DateField(
        source="contract.creating_date", read_only=True
    )
    created_by_name = serializers.CharField(
        source="created_by.full_name", read_only=True
    )
    responsed_by_name = serializers.CharField(
        source="responsed_by.full_name", read_only=True
    )
    manufacturing_requests = serializers.SerializerMethodField()

    class Meta:
        model = StageTransitionRequest
        fields = [
            "id",
            "contract_id",
            "contract_number",
            "contract_creating_date",
            "client_name",
            "client_phone",
            "transition_type",
            "action",
            "description",
            "is_approved",
            "responsed_at",
            "rejection_reason",
            "created_by_name",
            "responsed_by_name",
            "is_read_by_sales_rep",
            "attachments",
            "manufacturing_requests",
            "created_at",
            "updated_at",
        ]

    def get_transition_type(self, obj):
        return as_key_value(TransitionType(obj.transition_type))

    def get_manufacturing_requests(self, obj):
        """Return manufacturing requests for this stage transition"""
        requests = obj.manufacturing_requests.all().order_by("-created_at")
        return ManufacturingRequestSerializer(requests, many=True).data


class StageTransitionRequestCreateSerializer(serializers.ModelSerializer):
    """لإنشاء طلب نقل مرحلي جديد"""

    attachments = serializers.ListField(
        child=serializers.FileField(),
        required=False,
        write_only=True,
    )

    class Meta:
        model = StageTransitionRequest
        fields = ["id", "transition_type", "action", "description", "attachments"]

    @transaction.atomic
    def create(self, validated_data):
        from apps.contracts.services import StageTransitionService

        attachments = validated_data.pop("attachments", [])

        # Use service to create request (attachments are now handled inside the service)
        return StageTransitionService.create_transition_request(
            contract=self.context["contract"],
            transition_type=validated_data["transition_type"],
            action=validated_data["action"],
            description=validated_data["description"],
            created_by=self.context["request"].user,
            attachments=attachments,
        )


class RejectStageTransitionSerializer(serializers.Serializer):
    """لرفض طلب النقل المرحلي"""

    rejection_reason = serializers.CharField(required=True)


# ============= Manufacturing Request Serializers =============


class ManufacturingAttachmentSerializer(serializers.ModelSerializer):
    """Serializer for manufacturing request attachments"""

    filename = serializers.SerializerMethodField()

    class Meta:
        model = ManufacturingAttachment
        fields = ["id", "file", "filename"]

    def get_filename(self, obj):
        return os.path.basename(obj.file.name)


class ManufacturingRequestSerializer(serializers.ModelSerializer):
    """للقراءة فقط - عرض القائمة والتفاصيل"""

    attachments = ManufacturingAttachmentSerializer(many=True, read_only=True)
    client_name = serializers.CharField(
        source="contract.client.full_name_ar", read_only=True
    )
    contract_number = serializers.CharField(
        source="contract.contract_number", read_only=True
    )
    sales_rep_name = serializers.CharField(
        source="contract.client.sales_rep.full_name", read_only=True
    )
    branch_name = serializers.CharField(
        source="contract.client.sales_rep.branch.name", read_only=True
    )
    transition_type = serializers.SerializerMethodField()
    created_by_name = serializers.CharField(
        source="created_by.full_name", read_only=True
    )
    responsed_by_name = serializers.CharField(
        source="responsed_by.full_name", read_only=True
    )

    class Meta:
        model = ManufacturingRequest
        fields = [
            "id",
            "contract_id",
            "contract_number",
            "client_name",
            "sales_rep_name",
            "branch_name",
            "stage_transition_request_id",
            "transition_type",
            "action",
            "description",
            "is_executed",
            "executed_at",  # ✅ أضف
            "is_rejected",
            "is_approved",
            "responsed_at",
            "rejection_reason",
            "created_by_name",
            "responsed_by_name",
            "is_read_by_sales_rep",
            "attachments",
            "created_at",
            "updated_at",
        ]

    def get_transition_type(self, obj):
        return as_key_value(
            TransitionType(obj.stage_transition_request.transition_type)
        )


class ManufacturingRequestCreateSerializer(serializers.ModelSerializer):
    """لإنشاء طلب تصنيع جديد من طلب مرحلي معتمد (بواسطة stage_transition_request_id)"""

    stage_transition_request_id = serializers.IntegerField()
    attachments = serializers.ListField(
        child=serializers.FileField(),
        required=False,
        write_only=True,
    )

    class Meta:
        model = ManufacturingRequest
        fields = [
            "id",
            "stage_transition_request_id",
            "action",
            "description",
            "attachments",
        ]

    def validate_stage_transition_request_id(self, value):
        try:
            str_request = StageTransitionRequest.objects.get(id=value)
        except StageTransitionRequest.DoesNotExist:
            raise serializers.ValidationError("طلب النقل المرحلي غير موجود") from None

        if not str_request.is_approved:
            raise serializers.ValidationError(
                "يمكن إنشاء طلبات التصنيع فقط من الطلبات المعتمدة"
            )

        self.context["str_request"] = str_request
        return value

    @transaction.atomic
    def create(self, validated_data):
        from apps.contracts.models import ManufacturingAttachment
        from apps.contracts.services import ManufacturingRequestService

        attachments = validated_data.pop("attachments", [])
        str_request = self.context["str_request"]
        user = self.context["request"].user

        # Use service to create request
        mfg_request = ManufacturingRequestService.create_from_user_input(
            stage_transition_request=str_request,
            action=validated_data["action"],
            description=validated_data["description"],
            created_by=user,
        )

        # Create attachments
        if attachments:
            ManufacturingAttachment.objects.bulk_create(
                [
                    ManufacturingAttachment(manufacturing_request=mfg_request, file=att)
                    for att in attachments
                ]
            )

        return mfg_request


class ManufacturingRequestByTransitionTypeSerializer(serializers.ModelSerializer):
    """
    لإنشاء طلب تصنيع جديد بواسطة contract_id و transition_type

    النظام يجلب آخر طلب مرحلي مقبول لهذا العقد ونوع المرحلة تلقائياً
    """

    contract_id = serializers.IntegerField()
    transition_type = serializers.ChoiceField(choices=TransitionType.choices)
    attachments = serializers.ListField(
        child=serializers.FileField(),
        required=False,
        write_only=True,
    )

    class Meta:
        model = ManufacturingRequest
        fields = [
            "id",
            "contract_id",
            "transition_type",
            "action",
            "description",
            "attachments",
        ]

    def validate(self, attrs):
        contract_id = attrs.get("contract_id")
        transition_type = attrs.get("transition_type")

        # Find the last approved stage transition request for this contract and transition type
        str_request = (
            StageTransitionRequest.objects.filter(
                contract_id=contract_id,
                transition_type=transition_type,
                is_approved=True,
            )
            .order_by("-created_at")
            .first()
        )

        if not str_request:
            raise serializers.ValidationError(
                f"لا يوجد طلب مرحلي مقبول للعقد {contract_id} من نوع {transition_type}"
            )

        self.context["str_request"] = str_request
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        from apps.contracts.models import ManufacturingAttachment
        from apps.contracts.services import ManufacturingRequestService

        attachments = validated_data.pop("attachments", [])
        # Remove fields not needed for service
        validated_data.pop("contract_id", None)
        validated_data.pop("transition_type", None)

        str_request = self.context["str_request"]
        user = self.context["request"].user

        # Use service to create request
        mfg_request = ManufacturingRequestService.create_from_user_input(
            stage_transition_request=str_request,
            action=validated_data["action"],
            description=validated_data["description"],
            created_by=user,
        )

        # Create attachments
        if attachments:
            ManufacturingAttachment.objects.bulk_create(
                [
                    ManufacturingAttachment(manufacturing_request=mfg_request, file=att)
                    for att in attachments
                ]
            )

        return mfg_request


class RejectManufacturingRequestSerializer(serializers.Serializer):
    """لرفض طلب التصنيع"""

    rejection_reason = serializers.CharField(required=True)


# ============= Elevator Maintenance Transfer Request Serializers =============


class ElevatorMaintenanceTransferAttachmentSerializer(serializers.ModelSerializer):
    """Serializer لمرفقات طلب النقل"""

    class Meta:
        from apps.contracts.models import ElevatorMaintenanceTransferAttachment

        model = ElevatorMaintenanceTransferAttachment
        fields = ["id", "file", "description", "created_at"]
        read_only_fields = ["id", "created_at"]


class ElevatorMaintenanceTransferRequestSerializer(serializers.ModelSerializer):
    """Serializer لعرض طلب نقل المصعد للصيانة"""

    elevator_no = serializers.CharField(source="elevator.elevator_no", read_only=True)
    contract_number = serializers.CharField(
        source="contract.contract_number", read_only=True
    )
    client_name = serializers.CharField(
        source="contract.client.full_name_ar", read_only=True
    )
    client_phone = serializers.CharField(
        source="contract.client.phone_number", read_only=True
    )
    status_display = serializers.CharField(read_only=True)
    created_by_name = serializers.CharField(
        source="created_by.full_name", read_only=True
    )
    responsed_by_name = serializers.CharField(
        source="responsed_by.full_name", read_only=True
    )
    maintenance_contract_id = serializers.IntegerField(
        source="maintenance_contract.id", read_only=True
    )
    attachments = ElevatorMaintenanceTransferAttachmentSerializer(
        many=True, read_only=True
    )

    class Meta:
        from apps.contracts.models import ElevatorMaintenanceTransferRequest

        model = ElevatorMaintenanceTransferRequest
        fields = [
            "id",
            "elevator",
            "elevator_no",
            "contract",
            "contract_number",
            "client_name",
            "description",
            "client_phone",
            "is_approved",
            "status_display",
            "rejection_reason",
            "created_by",
            "created_by_name",
            "responsed_by",
            "responsed_by_name",
            "is_read_by_sales_rep",  # أضف هذا
            "attachments",  # أضف هذا
            "responsed_at",
            "maintenance_contract",
            "maintenance_contract_id",
            "created_at",
        ]
        read_only_fields = fields


class ElevatorMaintenanceTransferRequestCreateSerializer(serializers.Serializer):
    """Serializer لإنشاء طلب نقل مصعد للصيانة"""

    elevator_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        help_text="قائمة IDs المصاعد المراد نقلها",
    )

    description = serializers.CharField(
        required=False, allow_blank=True, default="", help_text="وصف طلب النقل"
    )

    def validate_elevator_ids(self, value):
        from apps.elevators.models import Elevator
        from apps.contracts.models import (
            ElevatorMaintenanceTransferRequest,
            MaintenanceContract,
        )

        contract = self.context.get("contract")
        errors = []

        for elevator_id in value:
            try:
                elevator = Elevator.objects.get(id=elevator_id)
                if elevator.contract != contract:
                    errors.append(f"المصعد {elevator_id} لا ينتمي لهذا العقد")
                    continue
            except Elevator.DoesNotExist:
                errors.append(f"المصعد {elevator_id} غير موجود")
                continue

            if ElevatorMaintenanceTransferRequest.objects.filter(
                elevator_id=elevator_id,
                is_approved__isnull=True,
            ).exists():
                errors.append(f"يوجد طلب معلق للمصعد {elevator.elevator_no}")

            if MaintenanceContract.objects.filter(
                elevator_id=elevator_id,
                is_active=True,
            ).exists():
                errors.append(f"يوجد عقد صيانة سارٍ للمصعد {elevator.elevator_no}")

        if errors:
            raise serializers.ValidationError(errors)

        return value

    @transaction.atomic
    def create(self, validated_data):
        from apps.elevators.models import Elevator
        from apps.contracts.services import MaintenanceContractService

        contract = self.context["contract"]
        user = self.context["request"].user
        attachments = self.context.get("attachments", [])
        # ✅ الصحيح: من validated_data أو context
        description = validated_data.get("description") or self.context.get(
            "description", ""
        )

        requests = []
        for elevator_id in validated_data["elevator_ids"]:
            elevator = Elevator.objects.get(id=elevator_id)

            for file in attachments:
                file.seek(0)

            transfer_request = MaintenanceContractService.create_transfer_request(
                elevator=elevator,
                description=description,  # ✅ تمرير الوصف
                created_by=user,
                attachments=attachments,
            )
            requests.append(transfer_request)

        return requests


class MaintenanceContractExtendedSerializer(serializers.ModelSerializer):
    """Serializer موسع لعقد الصيانة مع كل الحقول الجديدة"""

    client_name = serializers.SerializerMethodField()
    client_phone = serializers.SerializerMethodField()
    region = serializers.SerializerMethodField()
    address = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()
    district = serializers.SerializerMethodField()
    elevator_no = serializers.CharField(source="elevator.elevator_no", read_only=True)
    subscription_no = serializers.CharField(
        source="subscription.subscription_no", read_only=True
    )
    source_display = serializers.SerializerMethodField()
    maintenance_type = serializers.SerializerMethodField()
    maintenance_type_display = serializers.SerializerMethodField()
    status_display = serializers.CharField(read_only=True)

    # Properties
    completed_visits_count = serializers.IntegerField(read_only=True)
    remaining_visits = serializers.IntegerField(read_only=True)
    next_visit_date = serializers.DateField(read_only=True)
    days_overdue = serializers.IntegerField(read_only=True)
    last_completed_visit_date = serializers.DateField(read_only=True)
    total_visits = serializers.IntegerField(read_only=True)

    class Meta:
        model = MaintenanceContract
        fields = [
            "id",
            "subscription",
            "subscription_no",
            "elevator",
            "elevator_no",
            "contract",
            "source",
            "source_display",
            "maintenance_type",
            "maintenance_type_display",
            "value",
            "visit_frequency_months",
            "start_date",
            "end_date",
            "installation_complete_date",
            "free_maintenance_period_end_date",
            "is_active",
            "status_display",
            "is_important",
            "has_warranty",
            "alternative_phone_1",
            "alternative_phone_2",
            # Client info
            "client_name",
            "client_phone",
            "address",
            "location",
            "district",
            "region",
            # Computed fields
            "total_visits",
            "completed_visits_count",
            "remaining_visits",
            "next_visit_date",
            "days_overdue",
            "last_completed_visit_date",
            # Timestamps
            "created_at",
            "updated_at",
        ]

    def get_client_name(self, obj):
        if obj.client_name:
            return obj.client_name
        client = obj.client
        return client.full_name_ar if client else None

    def get_client_phone(self, obj):
        if obj.client_phone:
            return obj.client_phone
        client = obj.client
        return str(client.phone_number) if client and client.phone_number else None

    def get_region(self, obj):
        if obj.region:
            return obj.region
        if obj.contract:
            return obj.contract.region
        return None

    def get_address(self, obj):
        if obj.address:
            return obj.address
        client = obj.client
        return client.address_ar if client else None

    def get_location(self, obj):
        if obj.location:
            return obj.location
        if obj.contract:
            return obj.contract.location
        return None

    def get_district(self, obj):
        if obj.district:
            return {"id": obj.district.id, "name": obj.district.name}
        return None

    def get_source_display(self, obj):
        return {
            "key": obj.source,
            "value": "داخلي" if obj.source == "internal" else "خارجي",
        }

    def get_maintenance_type(self, maintenance_contract) -> dict[str, str]:
        return as_key_value(MaintenanceType(maintenance_contract.maintenance_type))

    def get_maintenance_type_display(self, obj):
        return {
            "key": obj.maintenance_type,
            "value": "مجاني" if obj.maintenance_type == "free" else "مدفوع",
        }


class RejectTransferRequestSerializer(serializers.Serializer):
    """لرفض طلب نقل المصعد"""

    rejection_reason = serializers.CharField(required=True)


# ============= External Maintenance Contract Serializers =============


class ElevatorInputSerializer(serializers.Serializer):
    """Serializer لبيانات المصعد عند إنشاء عقد خارجي"""

    elevator_no = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    note = serializers.CharField(required=False, allow_blank=True, default="")


class ExternalMaintenanceContractCreateSerializer(serializers.Serializer):
    """
    Serializer لإنشاء عقد صيانة خارجي
    """

    # بيانات العميل
    client_name = serializers.CharField(max_length=255, help_text="اسم العميل")
    client_phone = serializers.CharField(
        max_length=15,
        required=False,
        allow_blank=True,
        help_text="رقم هاتف العميل (اختياري - سيتم إنشاء رقم عشوائي إذا لم يُدخل)",
    )
    city = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default="-"
    )
    region = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    # ✅ جديد: الحي
    district = serializers.PrimaryKeyRelatedField(
        queryset=District.objects.all(),
        required=False,
        allow_null=True,
        default=None,
        help_text="الحي (اختياري) — ID الحي من جدول District",
    )
    location = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )

    # بيانات الاشتراك والمصاعد
    subscription_no = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        help_text="رقم الاشتراك - اختياري، إذا لم يُدخل سيُنشأ تلقائياً",
    )
    elevators = ElevatorInputSerializer(many=True)

    # بيانات عقد الصيانة
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    value = serializers.IntegerField(default=0)
    visit_frequency_months = serializers.IntegerField(
        min_value=1, max_value=3, default=1
    )
    maintenance_type = serializers.ChoiceField(
        choices=[("free", "Free"), ("paid", "Paid")], default="paid"
    )
    alternative_phone_1 = serializers.CharField(
        max_length=15, required=False, allow_blank=True, allow_null=True
    )
    alternative_phone_2 = serializers.CharField(
        max_length=15, required=False, allow_blank=True, allow_null=True
    )

    def validate_client_name(self, value):
        """التحقق من اسم العميل"""
        if not value or len(value.strip()) < 2:
            raise serializers.ValidationError(
                "اسم العميل مطلوب ويجب أن يكون حرفين على الأقل"
            )
        return value.strip()

    def validate_client_phone(self, value):
        """التحقق من رقم الهاتف"""
        from apps.clients.models import Client

        if value:
            value = value.strip()
            if Client.objects.filter(phone_number=value).exists():
                raise serializers.ValidationError(
                    f"رقم الهاتف '{value}' مسجل مسبقاً لعميل آخر"
                )
        return value

    def validate_elevators(self, value):
        """التحقق من المصاعد"""
        if not value or len(value) == 0:
            raise serializers.ValidationError("يجب إدخال مصعد واحد على الأقل")
        return value

    def validate(self, data):
        """التحقق من البيانات ككل"""
        errors = {}

        if data.get("end_date") and data.get("start_date"):
            if data["end_date"] <= data["start_date"]:
                errors["end_date"] = "تاريخ النهاية يجب أن يكون بعد تاريخ البداية"

        if data.get("value") is not None and data["value"] < 0:
            errors["value"] = "قيمة العقد لا يمكن أن تكون سالبة"

        # ✅ التحقق من تطابق الحي مع المنطقة
        district = data.get("district")
        region = data.get("region", "")
        if district and region and district.region != region:
            errors["district"] = (
                f"الحي '{district.name}' ينتمي لمنطقة '{district.region}' "
                f"وليس '{region}'"
            )

        if errors:
            raise serializers.ValidationError(errors)

        return data

    @transaction.atomic
    def create(self, validated_data):
        import random
        from apps.clients.models import Client
        from apps.authentication.models import User
        from apps.contracts.models import (
            Contract,
            ContractStatus,
            ContractPhase,
            Phase,
            MaintenanceSubscription,
            MaintenanceContract,
            MaintenanceContractSource,
            ScheduleVisit,
        )
        from apps.elevators.models import Elevator
        from django.utils import timezone
        from django.db import IntegrityError

        # استخراج البيانات
        client_name = validated_data.pop("client_name")
        client_phone = validated_data.pop("client_phone", None)
        city = validated_data.pop("city", "-")
        region = validated_data.pop("region", "")
        district = validated_data.pop("district", None)  # ✅ جديد
        subscription_no = validated_data.pop("subscription_no", None)
        elevators_data = validated_data.pop("elevators")
        location = validated_data.pop("location")

        # ✅ بناء العنوان مع اسم الحي
        if region and district:
            address = f"{region} - {district.name}"
        elif region:
            address = region
        else:
            address = ""

        try:
            # ========== 1. الحصول على المندوب (ID = 2) ==========
            sales_rep = User.objects.filter(id=23).first()
            if not sales_rep:
                raise serializers.ValidationError(
                    {"sales_rep": "لم يتم العثور على المندوب الافتراضي"}
                )

            # ========== 2. إنشاء العميل ==========
            if not client_phone:
                for _ in range(10):
                    random_phone = f"0{random.randint(100000000, 999999999)}"
                    if not Client.objects.filter(phone_number=random_phone).exists():
                        client_phone = random_phone
                        break
                else:
                    raise serializers.ValidationError(
                        {
                            "client_phone": "فشل في توليد رقم هاتف فريد، يرجى إدخال رقم يدوياً"
                        }
                    )

            try:
                client = Client.objects.create(
                    full_name_ar=client_name,
                    full_name_en="-",
                    phone_number=client_phone,
                    city=city or "-",
                    address_ar=address or "-",
                    address_en="-",
                    source="other",
                    type="individual",
                    sales_rep=sales_rep,
                    note="عميل صيانة خارجية",
                )
            except IntegrityError:
                raise serializers.ValidationError(
                    {"client_phone": f"رقم الهاتف '{client_phone}' مسجل مسبقاً"}
                )

            # ========== 3. إنشاء Contract ==========
            contract = Contract.objects.create(
                contract_number=subscription_no,
                client=client,
                contract_value=0,
                elevators_quantity=len(elevators_data),
                creating_date=timezone.now().date(),
                elevator_ownership="-",
                contract_termination="-",
                late_payment="-",
                status=ContractStatus.MAINTENANCE,
                signed=True,
                contract_subject=[],
                contract_terms=[],
                first_party={},
                second_party={},
                payment_strategy=[],
                bank_accounts=[],
                install_comm_schedule=[],
                free_maintenance=[],
                warranty=[],
                supply_install_comm_period=[],
                validity_period=[],
                city=city or "-",
                region=region or "-",
            )

            ContractPhase.objects.create(
                contract=contract,
                phase=Phase.MAINTENANCE,
            )

            # ========== 4. إنشاء MaintenanceSubscription ==========
            if subscription_no:
                subscription, _ = MaintenanceSubscription.objects.get_or_create(
                    subscription_no=subscription_no, defaults={"client": client}
                )
            else:
                subscription = MaintenanceSubscription.objects.create(client=client)

            # ========== 5. إنشاء Elevators و MaintenanceContracts ==========
            maintenance_contracts = []

            for idx, elevator_data in enumerate(elevators_data, start=1):
                elevator_no = (
                    elevator_data.get("elevator_no")
                    or f"{contract.contract_number}/{idx}"
                )

                elevator = Elevator.objects.create(
                    elevator_no=elevator_no,
                    note=elevator_data.get("note", ""),
                    contract=contract,
                )

                maintenance_contract = MaintenanceContract.objects.create(
                    subscription=subscription,
                    elevator=elevator,
                    contract=contract,
                    source=MaintenanceContractSource.EXTERNAL,
                    maintenance_type=validated_data.get("maintenance_type", "paid"),
                    value=validated_data.get("value", 0),
                    visit_frequency_months=validated_data.get(
                        "visit_frequency_months", 1
                    ),
                    start_date=validated_data.get("start_date"),
                    end_date=validated_data.get("end_date"),
                    alternative_phone_1=validated_data.get("alternative_phone_1"),
                    alternative_phone_2=validated_data.get("alternative_phone_2"),
                    is_active=True,
                    # ✅ الحقول الجديدة
                    city=city,
                    client_name=client_name,
                    client_phone=client_phone,
                    region=region,
                    district=district,  # ✅ الحي
                    address=address,
                    location=location,
                )
                from apps.contracts.services import MaintenanceContractService

                MaintenanceContractService.generate_schedule_visits(
                    maintenance_contract
                )
                maintenance_contracts.append(maintenance_contract)

            return maintenance_contracts

        except serializers.ValidationError:
            raise
        except Exception as e:
            raise serializers.ValidationError({"error": f"حدث خطأ غير متوقع: {str(e)}"})


class MaintenanceContractRenewSerializer(serializers.Serializer):
    new_start_date = serializers.DateField(required=True)
    new_end_date = serializers.DateField(required=True)
    value = serializers.IntegerField(required=False)
    maintenance_type = serializers.ChoiceField(
        choices=[("free", "Free"), ("paid", "Paid")],
        required=False,
    )
    visit_frequency_months = serializers.IntegerField(
        min_value=1,
        max_value=3,
        required=False,
    )

    def validate(self, data):
        mc = self.context["maintenance_contract"]

        # العقد لازم يكون ساري
        if not mc.is_active:
            raise serializers.ValidationError(_("Cannot renew an inactive contract"))

        # تاريخ النهاية بعد البداية
        if data["new_end_date"] <= data["new_start_date"]:
            raise serializers.ValidationError(_("End date must be after start date"))

        # التجديد يبدأ من بعد (أو عند) نهاية العقد الحالي
        if mc.end_date and data["new_start_date"] < mc.end_date:
            raise serializers.ValidationError(
                _(
                    "New start date must be on or after current contract end date "
                    f"({mc.end_date})"
                )
            )

        return data


###########
from rest_framework import serializers
from apps.contracts.models import District, Region


class DistrictSerializer(serializers.ModelSerializer):
    class Meta:
        model = District
        fields = ["id", "name", "region"]
        read_only_fields = ["id"]

    def validate_region(self, value):
        if value not in Region.values:
            raise serializers.ValidationError(
                f"المنطقة '{value}' غير موجودة. "
                f"المناطق المتاحة: {', '.join(Region.values)}"
            )
        return value

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("اسم الحي مطلوب")
        if District.objects.filter(name=value).exists():
            raise serializers.ValidationError(f"الحي '{value}' موجود مسبقاً")
        return value


class AddDistrictSerializer(serializers.Serializer):
    """Serializer لإضافة حي جديد — يظهر في Swagger"""

    name = serializers.CharField(max_length=100, help_text="اسم الحي")


class RegionSerializer(serializers.Serializer):
    value = serializers.CharField()
    label = serializers.CharField()
    districts_count = serializers.IntegerField()
