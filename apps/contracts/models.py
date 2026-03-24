from typing import Self

from django.core import validators
from django.db import models, transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.contracts.signals import contract_status_changed
from apps.core.fields import AutoReferenceField
from apps.core.models import TimeStampedModel
from apps.core.query import RoleBasedQuerySet
import math
from dateutil.relativedelta import relativedelta


class ContractStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    STAGE_ONE = "stage_one", _("Stage one")
    PRE_STAGE_TWO = "pre_stage_two", _("ما قبل المرحلة الثانية")
    STAGE_TWO = "stage_two", _("Stage two")
    PRE_STAGE_THREE = "pre_stage_three", _("ما قبل المرحلة الثالثة")
    STAGE_THREE = "stage_three", _("Stage three")
    PRE_MAINTENANCE = "pre_maintenance", _("Pre-Maintenance")
    MAINTENANCE = "maintenance", _("Maintenance")
    CLEARED = "cleared", _("مرحلة خالصة")


class ContractQuerySet(RoleBasedQuerySet):
    def with_related_data(self) -> Self:
        return self.select_related("client")

    def for_admin(self) -> Self:
        return self.with_related_data()

    def for_accountant(self) -> Self:
        return self.with_related_data()

    def for_sales_coord(self, sales_coord) -> Self:
        return self.with_related_data().filter(
            client__sales_rep__team_member__team__coordinator=sales_coord
        )

    def for_sales_rep(self, sales_rep) -> Self:
        return self.with_related_data().filter(client__sales_rep=sales_rep)

    def for_maintenance(self) -> Self:
        return self.with_related_data().filter(status=ContractStatus.MAINTENANCE)

    def for_warehouse_keeper(self) -> Self:
        return self.none()

    def for_factory_manager(self) -> Self:
        return self.with_related_data()

    def for_sub_warehouse_manager(self, user) -> Self:
        return self.none()


class ContractManager(models.Manager):
    def get_queryset(self) -> ContractQuerySet:
        return ContractQuerySet(self.model, using=self._db)

    def for_user(self, user) -> ContractQuerySet:
        return self.get_queryset().for_user(user)


class Contract(TimeStampedModel):
    contract_number = AutoReferenceField(
        prefix="CT",
        verbose_name=_("contract number"),
    )
    contract_value = models.DecimalField(
        _("contract value"), max_digits=10, decimal_places=2
    )
    elevators_quantity = models.PositiveSmallIntegerField(_("elevators quantity"))
    creating_date = models.DateField(_("creating date"))
    elevator_ownership = models.TextField(_("elevator ownership"))
    contract_termination = models.TextField(_("contract termination"))
    late_payment = models.TextField(_("late payment"))
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=ContractStatus.choices,
        default=ContractStatus.PENDING,
    )
    contract_subject = models.JSONField(_("contract subject"), default=list)
    contract_terms = models.JSONField(_("contract terms"), default=list, blank=True)
    first_party = models.JSONField(_("first party"), default=dict)
    second_party = models.JSONField(_("second party"), default=dict)
    payment_strategy = models.JSONField(_("payment strategy"), default=list)
    bank_accounts = models.JSONField(_("bank accounts"), default=list)
    install_comm_schedule = models.JSONField(_("install comm schedule"), default=list)
    free_maintenance = models.JSONField(_("free maintenance"), default=list)
    warranty = models.JSONField(_("warranty"), default=list)
    supply_install_comm_period = models.JSONField(
        _("supply install comm period"), default=list
    )
    validity_period = models.JSONField(_("validity period"), default=list)
    signed = models.BooleanField(
        _("signed"),
        null=True,
        blank=True,
        default=None,
        help_text=_(
            "Whether the contract is signed. None=pending, True=signed, False=rejected."
        ),
    )
    signing_rejection_reason = models.TextField(
        _("signing rejection reason"), blank=True
    )
    pdf_file = models.FileField(
        _("PDF file"),
        upload_to="contracts/pdfs",
        blank=True,
        validators=[validators.FileExtensionValidator(["pdf"])],
    )
    city = models.CharField(  # noqa: DJ001
        _("city"),
        max_length=100,
        blank=True,
        null=True,
        help_text=_("City where the contract is located"),
    )
    region = models.CharField(  # noqa: DJ001
        _("region"),
        max_length=100,
        blank=True,
        null=True,
        help_text=_("Region where the contract is located"),
    )
    location = models.CharField(
        _("location"),
        blank=True,
        null=True,
        help_text=_("Location URL (e.g., Google Maps link)"),
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.CASCADE,  # ✅ Changed: لا يُحذف العميل إذا كان له عقود
        related_name="contracts",
        verbose_name=_("client"),
    )
    quotes = models.ManyToManyField(
        "quotes.Quote",
        related_name="contracts",
        verbose_name=_("quotes"),
        blank=True,
    )

    is_imported = models.BooleanField(
        _("is imported"),
        default=False,
        null=True,  # أضف هذا مؤقتاً
        help_text=_("Legacy imported contract - used as cost center only"),
    )
    objects = ContractManager()

    class Meta:
        db_table = "contracts"
        verbose_name = _("contract")
        verbose_name_plural = _("contracts")

    def __str__(self) -> str:
        return self.contract_number

    @transaction.atomic
    def transition_to_status(self, new_status: ContractStatus, **kwargs) -> Self:
        old_status = self.status
        self.status = new_status
        self.save(update_fields=["status", "updated_at"])
        contract_status_changed.send(
            sender=self.__class__,
            instance=self,
            old_status=old_status,
            new_status=new_status,
            **kwargs,
        )
        return self


class ContractReminder(TimeStampedModel):
    date = models.DateField(_("date"))
    email = models.EmailField(_("email address"))
    description = models.TextField(_("description"))
    contract = models.ForeignKey(
        Contract,
        on_delete=models.CASCADE,
        related_name="reminders",
        verbose_name=_("contract"),
    )

    class Meta:
        db_table = "contract_reminders"
        verbose_name = _("reminder")
        verbose_name_plural = _("reminders")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.description


class Phase(models.IntegerChoices):
    PENDING = 0, _("Pending")
    STAGE_ONE = 1, _("Stage one")
    PRE_STAGE_TWO = 2, _("ما قبل المرحلة الثانية")
    STAGE_TWO = 3, _("Stage two")
    PRE_STAGE_THREE = 4, _("ما قبل المرحلة الثالثة")
    STAGE_THREE = 5, _("Stage three")
    PRE_MAINTENANCE = 6, _("Pre-Maintenance")
    MAINTENANCE = 7, _("Maintenance")
    CLEARED = 8, _("مرحلة خالصة")


class ContractPhaseManager(models.Manager):
    @transaction.atomic
    def create_next_phase(self, contract, phase, complete_phase=False):
        today = timezone.now().date()
        last_phase = self._get_last_phase(contract)
        phases = [
            self.model(contract=contract, phase=ph, end_date=today)
            for ph in range(last_phase.phase + 1, phase)
        ]
        new_phase = self.model(
            contract=contract, phase=phase, end_date=today if complete_phase else None
        )
        phases.append(new_phase)
        self.bulk_create(phases, ignore_conflicts=True)
        last_phase.complete_phase()
        return new_phase

    def _get_last_phase(self, contract):
        return self.filter(contract=contract).order_by("phase").last()


class ContractPhase(TimeStampedModel):
    contract = models.ForeignKey(
        Contract,
        on_delete=models.CASCADE,
        related_name="phases",
        verbose_name=_("contract"),
    )
    phase = models.SmallIntegerField(
        _("phase"),
        choices=Phase.choices,
        default=Phase.PENDING,
    )
    start_date = models.DateField(_("started at"), auto_now_add=True)
    end_date = models.DateField(_("ended at"), blank=True, null=True)
    objects = ContractPhaseManager()

    class Meta:
        db_table = "contracts_phases"
        verbose_name = _("contract phase")
        verbose_name_plural = _("contracts phases")
        constraints = [
            models.UniqueConstraint(
                fields=["contract", "phase"],
                name="unique_contract_phase",
                violation_error_message=_("This phase is already exists."),
            )
        ]

    def __str__(self) -> str:
        return f"{self.contract_id} - {Phase(self.phase).label}"

    def complete_phase(self) -> Self:
        self.end_date = timezone.now()
        self.save(update_fields=["end_date", "updated_at"])
        return self

    def reactivate_phase(self) -> Self:
        self.end_date = None
        self.save(update_fields=["end_date", "updated_at"])
        return self


class MaintenanceSubscription(TimeStampedModel):
    """
    رقم الاشتراك - يجمع عقود صيانة متعددة تحت مظلة واحدة
    يُستخدم لربط عقود صيانة متعددة (لكل مصعد عقد) تحت رقم اشتراك واحد
    """

    subscription_no = models.CharField(
        _("subscription number"),
        max_length=50,
        unique=True,
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.CASCADE,
        related_name="maintenance_subscriptions",
        verbose_name=_("client"),
    )

    class Meta:
        db_table = "maintenance_subscriptions"
        verbose_name = _("maintenance subscription")
        verbose_name_plural = _("maintenance subscriptions")

    def __str__(self) -> str:
        return self.subscription_no

    @property
    def elevators_count(self) -> int:
        """عدد المصاعد في هذا الاشتراك"""
        return self.contracts.values("elevator").distinct().count()

    @property
    def active_contracts_count(self) -> int:
        """عدد العقود السارية"""
        return self.contracts.filter(is_active=True).count()

    @property
    def total_value(self):
        """إجمالي قيمة العقود السارية"""
        return (
            self.contracts.filter(is_active=True).aggregate(total=models.Sum("value"))[
                "total"
            ]
            or 0
        )


class ElevatorMaintenanceTransferRequest(TimeStampedModel):
    """
    طلب نقل مصعد للصيانة
    - المندوب يرسل طلب لكل مصعد
    - المحاسب يوافق أو يرفض
    - عند الموافقة يُنشأ عقد صيانة فارغ
    """

    elevator = models.ForeignKey(
        "elevators.Elevator",
        on_delete=models.CASCADE,  # ✅ Changed: لا يُحذف المصعد إذا كان له طلب نقل
        related_name="maintenance_transfer_requests",
        verbose_name=_("elevator"),
    )
    contract = models.ForeignKey(
        "Contract",
        on_delete=models.CASCADE,  # ✅ Changed: لا يُحذف العقد إذا كان له طلبات نقل
        related_name="elevator_maintenance_requests",
        verbose_name=_("installation contract"),
    )
    # Three-state approval pattern
    is_approved = models.BooleanField(
        _("is approved"),
        null=True,
        blank=True,
        default=None,
        help_text=_("None=pending, True=approved, False=rejected"),
    )
    description = models.TextField(
        _("description"),
        null=True,
        blank=True,
    )
    rejection_reason = models.TextField(_("rejection reason"), blank=True)
    # Timestamps
    responsed_at = models.DateTimeField(
        _("responsed at"),
        null=True,
        blank=True,
    )
    # User tracking
    created_by = models.ForeignKey(
        "authentication.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_maintenance_transfers",
        verbose_name=_("created by"),
    )
    responsed_by = models.ForeignKey(
        "authentication.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="responsed_maintenance_transfers",
        verbose_name=_("responsed by"),
    )
    # الـ MaintenanceContract الناتج عن الموافقة
    maintenance_contract = models.OneToOneField(
        "MaintenanceContract",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transfer_request",
        verbose_name=_("maintenance contract"),
    )
    is_read_by_sales_rep = models.BooleanField(
        _("is read by sales rep"),
        default=True,  # المندوب أنشأه فهو قرأه
        help_text=_("Whether the sales rep has read this request after response"),
    )

    class Meta:
        db_table = "elevator_maintenance_transfer_requests"
        verbose_name = _("elevator maintenance transfer request")
        verbose_name_plural = _("elevator maintenance transfer requests")
        ordering = ["-created_at"]
        # منع تكرار الطلب لنفس المصعد إذا كان هناك طلب معلق
        constraints = [
            models.UniqueConstraint(
                fields=["elevator"],
                condition=models.Q(is_approved__isnull=True),
                name="unique_pending_transfer_per_elevator",
            )
        ]

    def __str__(self) -> str:
        return f"Transfer Request: {self.elevator.elevator_no}"

    @property
    def status_display(self) -> str:
        if self.is_approved is None:
            return "بانتظار المحاسبة"
        elif self.is_approved:
            return "مقبول"
        else:
            return "مرفوض"


class ElevatorMaintenanceTransferAttachment(TimeStampedModel):
    """مرفق طلب نقل المصعد للصيانة - ملف استلام العميل"""

    transfer_request = models.ForeignKey(
        ElevatorMaintenanceTransferRequest,
        on_delete=models.CASCADE,
        related_name="attachments",
        verbose_name=_("transfer request"),
    )
    file = models.FileField(
        upload_to="contracts/maintenance_transfers/%Y/%m/",
        verbose_name=_("file"),
        validators=[validators.FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
    )
    description = models.CharField(
        _("description"),
        max_length=255,
        blank=True,
        default="ملف استلام العميل",
    )

    class Meta:
        db_table = "elevator_maintenance_transfer_attachments"
        verbose_name = _("transfer attachment")
        verbose_name_plural = _("transfer attachments")

    def __str__(self) -> str:
        return f"Attachment for {self.transfer_request}"


class MaintenanceContractSource(models.TextChoices):
    """مصدر عقد الصيانة"""

    INTERNAL = "internal", _("Internal")  # من عقد تركيب
    EXTERNAL = "external", _("External")  # شركة خارجية


class MaintenanceType(models.TextChoices):
    FREE = "free", _("Free")
    PAID = "paid", _("Paid")


class Region(models.TextChoices):
    """المناطق المتاحة"""

    NORTH = "شمال الرياض", _("شمال الرياض")
    EAST = "شرق الرياض", _("شرق الرياض")
    CENTER = "وسط الرياض", _("وسط الرياض")
    WEST = "غرب الرياض", _("غرب الرياض")
    SOUTH = "جنوب الرياض", _("جنوب الرياض")
    # ── مدن / محافظات خارجية ──
    AL_KHARJ = "الخرج", _("الخرج")
    AL_SULAYYIL = "السليل", _("السليل")
    AL_GHAT = "الغاط", _("الغاط")
    AL_QUWAIYAH = "القويعية", _("القويعية")
    AL_MAJMAAH = "المجمعة", _("المجمعة")
    JALAJIL = "جلاجل", _("جلاجل")
    HARADH = "حرض", _("حرض")
    HURAYMILA = "حريملاء", _("حريملاء")
    HAWTAT_BANI_TAMIM = "حوطة بني تميم", _("حوطة بني تميم")
    RUMAH = "رماح", _("رماح")
    SUDAYR = "سدير", _("سدير")
    SHAQRA = "شقراء", _("شقراء")
    UNAYZAH = "عنيزه", _("عنيزه")
    AL_NAMAS = "نماص", _("نماص")


class District(TimeStampedModel):
    name = models.CharField(_("district name"), max_length=150, unique=True)
    region = models.CharField(
        _("region"),
        max_length=100,
        choices=Region.choices,
        blank=True,
        null=True,
        db_index=True,
    )

    class Meta:
        db_table = "districts"
        ordering = ["region", "name"]
        verbose_name = _("district")
        verbose_name_plural = _("districts")

    def __str__(self) -> str:
        return f"{self.name} ({self.region})"


class MaintenanceContract(TimeStampedModel):
    """
    عقد صيانة - مرتبط بمصعد واحد
    - يُنشأ فارغ عند موافقة المحاسب على طلب النقل
    - مدير الصيانة يُكمل البيانات ويربط بالاشتراك
    """

    # ===== الحقول الرئيسية =====
    subscription = models.ForeignKey(
        MaintenanceSubscription,
        on_delete=models.SET_NULL,
        related_name="contracts",
        verbose_name=_("subscription"),
        null=True,
        blank=True,
        help_text=_("يُضاف لاحقاً بواسطة مدير الصيانة"),
    )
    elevator = models.ForeignKey(
        "elevators.Elevator",
        on_delete=models.CASCADE,  # ✅ Changed: لا يُحذف المصعد إذا كان له عقد صيانة
        related_name="maintenance_contracts",
        verbose_name=_("elevator"),
        blank=True,
        null=True,
    )
    source = models.CharField(
        _("contract source"),
        max_length=10,
        choices=MaintenanceContractSource.choices,
        default=MaintenanceContractSource.INTERNAL,
    )
    contract = models.ForeignKey(
        Contract,
        on_delete=models.CASCADE,
        related_name="maintenance_contracts",
        verbose_name=_("installation contract"),
        null=True,
        blank=True,
    )

    client_name = models.CharField(
        _("client name"),
        max_length=255,
        blank=True,
        null=True,
        help_text=_("اسم العميل - يُملأ تلقائياً من العقد الأصلي"),
    )
    client_phone = models.CharField(
        _("client phone"),
        max_length=20,
        blank=True,
        null=True,
        help_text=_("رقم هاتف العميل"),
    )
    city = models.CharField(
        _("city"),
        max_length=255,
        blank=True,
        null=True,
        help_text=_("المدينة"),
    )
    region = models.CharField(
        _("region"),
        max_length=255,
        blank=True,
        null=True,
        help_text=_("المنطقة"),
    )
    address = models.TextField(
        _("address"),
        blank=True,
        null=True,
        help_text=_("العنوان التفصيلي"),
    )
    location = models.CharField(
        _("location"),
        max_length=500,
        blank=True,
        null=True,
        help_text=_("رابط الموقع (Google Maps)"),
    )
    district = models.ForeignKey(
        District,
        on_delete=models.SET_NULL,
        related_name="maintenance_contracts",
        verbose_name=_("district"),
        null=True,
        blank=True,
    )
    # ===== حقول التجديد =====
    # renewal_number = models.PositiveSmallIntegerField(
    #     _("renewal number"),
    #     default=0,
    #     help_text=_("0 = original, 1 = first renewal, etc."),
    # )
    # ===== بيانات العقد =====
    maintenance_type = models.CharField(
        _("maintenance type"),
        max_length=10,
        choices=MaintenanceType.choices,
        default=MaintenanceType.FREE,
    )
    value = models.PositiveBigIntegerField(_("value"), default=0)
    visit_frequency_months = models.PositiveSmallIntegerField(
        _("visit frequency months"),
        validators=[
            validators.MinValueValidator(1),
            validators.MaxValueValidator(3),
        ],
        default=1,
        help_text=_("Number of months between each maintenance visit (1-3)"),
    )
    start_date = models.DateField(_("start date"), null=True, blank=True)
    end_date = models.DateField(_("end date"), null=True, blank=True)
    installation_complete_date = models.DateField(
        _("installation complete date"), blank=True, null=True
    )
    free_maintenance_period_end_date = models.DateField(
        _("free maintenance period end date"), blank=True, null=True
    )
    is_important = models.BooleanField(
        _("is important"),
        default=False,
        help_text=_("Mark this maintenance contract as important"),
    )
    is_active = models.BooleanField(
        _("is active"),
        default=True,
        help_text=_("Whether this maintenance contract is active"),
    )
    alternative_phone_1 = models.CharField(  # noqa
        _("alternative phone 1"),
        max_length=15,
        null=True,
        blank=True,
        help_text=_("First alternative phone number"),
    )
    alternative_phone_2 = models.CharField(  # noqa
        _("alternative phone 2"),
        max_length=15,
        null=True,
        blank=True,
        help_text=_("Second alternative phone number"),
    )
    # has_warranty = models.BooleanField(
    #     _("has warranty"),
    #     default=True,
    #     help_text=_("Whether this maintenance contract has warranty"),
    # )

    is_data_complete = models.BooleanField(
        _("is data complete"),
        default=False,
        help_text=_("Whether maintenance manager has completed the contract data"),
    )

    class Meta:
        db_table = "maintenance_contracts"
        verbose_name = _("maintenance contract")
        verbose_name_plural = _("maintenance contracts")

    def __str__(self) -> str:
        if self.subscription:
            return f"{self.subscription.subscription_no}/{self.elevator.elevator_no}"
        return f"MC-{self.id}/{self.elevator.elevator_no}"

    @property
    def contract_no(self) -> str:
        """رقم العقد - من رقم الاشتراك"""
        if self.subscription:
            return self.subscription.subscription_no
        return f"MC-{self.id}"

    @property
    def no_of_visits_per_year(self) -> int:
        """Calculate number of visits per year based on visit frequency."""
        return 12 // self.visit_frequency_months

    @property
    def total_visits(self) -> int:
        return self.schedule_visits.count()

    @property
    def last_completed_visit_date(self):
        """Get the date of the last completed scheduled maintenance visit."""
        last_visit = (
            self.schedule_visits.filter(completion_date__isnull=False)
            .order_by("-completion_date")
            .first()
        )
        return last_visit.completion_date if last_visit else None

    # ===== Properties جديدة =====
    @property
    def completed_visits_count(self) -> int:
        """عدد الزيارات المنفذة"""
        return self.schedule_visits.filter(completion_date__isnull=False).count()

    @property
    def remaining_visits(self) -> int:
        """عدد الزيارات المتبقية"""
        return max(0, self.total_visits - self.completed_visits_count)

    @property
    def next_visit_date(self):
        """تاريخ الزيارة القادمة"""
        next_visit = (
            self.schedule_visits.filter(completion_date__isnull=True)
            .order_by("visit_date")
            .first()
        )
        return next_visit.visit_date if next_visit else None

    @property
    def days_overdue(self) -> int:
        """عدد أيام التأخير للزيارة القادمة"""
        next_visit = (
            self.schedule_visits.filter(completion_date__isnull=True)
            .order_by("visit_date")
            .first()
        )
        if not next_visit:
            return 0
        today = timezone.now().date()
        if next_visit.visit_date < today:
            return (today - next_visit.visit_date).days
        return 0

    @property
    def status_display(self) -> str:
        """ساري / غير ساري"""
        return "ساري" if self.is_active else "غير ساري"

    @property
    def has_warranty(self) -> bool:
        """
        الضمان ساري إذا:
        - قيمة العقد = 0 (صيانة مجانية)
        - التاريخ الحالي لم يتجاوز تاريخ نهاية العقد
        """
        if self.value > 0:
            return False
        if not self.end_date:
            return False
        return timezone.now().date() <= self.end_date

    @property
    def client(self):
        """الوصول للعميل من خلال الاشتراك أو عقد التركيب"""
        if self.subscription:
            return self.subscription.client
        if self.contract:
            return self.contract.client
        return None

    @transaction.atomic
    def renew(self, new_start_date, new_end_date, **kwargs):
        from apps.contracts.services import MaintenanceContractService

        return MaintenanceContractService.renew_contract(
            maintenance_contract=self,
            new_start_date=new_start_date,
            new_end_date=new_end_date,
            **kwargs,
        )


class ScheduleVisit(TimeStampedModel):
    visit_number = models.PositiveSmallIntegerField(
        _("visit number"),
        default=1,
    )
    visit_date = models.DateField(_("visit date"))
    completion_date = models.DateField(_("completion date"), blank=True, null=True)
    maintenance_contract = models.ForeignKey(
        MaintenanceContract,
        on_delete=models.CASCADE,
        related_name="schedule_visits",
        verbose_name=_("maintenance contract"),
    )
    maintenance = models.ForeignKey(
        "authentication.Maintenance",
        on_delete=models.SET_NULL,
        related_name="schedule_visits",
        verbose_name=_("maintenance user"),
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "schedule_visits"
        verbose_name = _("schedule visit")
        verbose_name_plural = _("schedule visits")
        ordering = ["visit_number"]

    def __str__(self) -> str:
        return f"{self.maintenance_contract_id} - {self.visit_date}"

    @property
    def is_overdue(self) -> bool:
        """هل الزيارة متأخرة؟"""
        if self.completion_date:
            return False
        return self.visit_date < timezone.now().date()

    @property
    def days_overdue(self) -> int:
        """عدد أيام التأخير"""
        if self.completion_date or self.visit_date >= timezone.now().date():
            return 0
        return (timezone.now().date() - self.visit_date).days

    @transaction.atomic
    def complete_and_schedule_next(self, completion_date=None, technician=None):
        """
        إكمال الزيارة وإنشاء الزيارة التالية تلقائياً
        """
        from datetime import timedelta

        # تسجيل الإكمال
        self.completion_date = completion_date or timezone.now().date()
        if technician:
            self.maintenance = technician
        self.save(update_fields=["completion_date", "maintenance", "updated_at"])
        # حساب موعد الزيارة التالية
        contract = self.maintenance_contract
        next_visit_date = self.completion_date + timedelta(
            days=contract.visit_frequency_months * 30
        )
        # التحقق أن التاريخ لا يتجاوز نهاية العقد
        if contract.end_date and next_visit_date <= contract.end_date:
            return ScheduleVisit.objects.create(
                visit_date=next_visit_date,
                visit_number=self.visit_number + 1,
                maintenance_contract=contract,
            )
        return None


class MaintenanceVisitType(models.TextChoices):
    REGULAR = "regular", _("Regular")
    EMERGENCY = "emergency", _("Emergency")


class MaintenanceVisit(TimeStampedModel):
    items = models.JSONField(_("items"), default=list)
    note = models.TextField(_("note"), blank=True)
    replaced_parts = models.TextField(_("replaced parts"), blank=True)
    visit_type = models.CharField(
        _("visit type"),
        max_length=10,
        choices=MaintenanceVisitType.choices,
    )
    # visit_date = models.DateField(_("visit date"), auto_now_add=True)
    visit_date = models.DateField(_("visit date"), default=timezone.now)
    pdf_file = models.FileField(
        _("PDF file"),
        upload_to="maintenance_visits/pdfs",
        blank=True,
        validators=[validators.FileExtensionValidator(["pdf"])],
    )
    client_signature = models.ImageField(
        _("client signature"),
        upload_to="maintenance_visits/signatures",
        blank=True,
        null=True,
        validators=[validators.FileExtensionValidator(["jpg", "png"])],
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.CASCADE,  # ✅ Changed: لا يُحذف العميل إذا كان له زيارات صيانة
        related_name="visits",
        verbose_name=_("client"),
    )
    maintenance = models.ForeignKey(
        "authentication.Maintenance",
        on_delete=models.CASCADE,  # ✅ Changed: لا يُحذف الفني إذا كان له زيارات منفذة
        related_name="visits",
        verbose_name=_("maintenance user"),
    )
    maintenance_contract = models.ForeignKey(
        MaintenanceContract,
        on_delete=models.CASCADE,  # ✅ Changed: لا يُحذف عقد الصيانة إذا كان له زيارات منفذة
        related_name="visits",
        verbose_name=_("maintenance contract"),
    )
    schedule_visit = models.OneToOneField(
        ScheduleVisit,
        on_delete=models.SET_NULL,
        related_name="completed_visit",
        null=True,
        blank=True,
        verbose_name=_("schedule visit"),
        help_text=_("The scheduled visit that this maintenance visit completes"),
    )

    class Meta:
        db_table = "maintenance_visits"
        verbose_name = _("maintenance visit")
        verbose_name_plural = _("maintenance visits")


class MaintenanceContractNote(TimeStampedModel):
    """Model for storing notes on maintenance contracts"""

    maintenance_contract = models.ForeignKey(
        MaintenanceContract,
        on_delete=models.CASCADE,
        related_name="notes",
        verbose_name=_("maintenance contract"),
    )
    note = models.TextField(_("note"))
    date = models.DateTimeField(_("date"), auto_now_add=True)

    class Meta:
        db_table = "maintenance_contract_notes"
        verbose_name = _("maintenance contract note")
        verbose_name_plural = _("maintenance contract notes")
        ordering = ["-date"]

    def __str__(self):
        return f"Note for {self.maintenance_contract} - {self.date}"


class ContractNote(TimeStampedModel):
    """
    نموذج عام للملاحظات على العقود
    Generic notes model for contracts
    """

    contract = models.ForeignKey(
        Contract,
        on_delete=models.CASCADE,
        related_name="notes",
        verbose_name=_("contract"),
    )
    action = models.CharField(_("action"), max_length=150)
    description = models.TextField(_("description"))
    is_approved = models.BooleanField(
        _("is approved"),
        null=True,
        blank=True,
        default=None,
        help_text=_("None=pending, True=approved, False=rejected"),
    )
    approval_rejection_reason = models.TextField(
        _("approval rejection reason"), blank=True
    )
    is_executed = models.BooleanField(
        _("is executed"),
        default=False,
        help_text=_("Whether this note has been executed"),
    )

    class Meta:
        db_table = "contracts_notes"
        verbose_name = _("contract note")
        verbose_name_plural = _("contracts notes")


class ContractAttachment(TimeStampedModel):
    contract_note = models.ForeignKey(
        ContractNote,
        on_delete=models.CASCADE,
        related_name="attachments",
        verbose_name=_("contract note"),
    )
    file = models.FileField(
        upload_to="contracts/attachments",
        blank=True,
        null=True,
        validators=[validators.FileExtensionValidator(["pdf", "xlsx", "docx", "pptx"])],
    )

    class Meta:
        db_table = "contracts_attachments"
        verbose_name = _("contract attachment")
        verbose_name_plural = _("contracts attachments")


class ContractValueChangeLog(TimeStampedModel):
    """Audit log for contract value changes."""

    contract = models.ForeignKey(
        Contract,
        on_delete=models.CASCADE,
        related_name="value_change_logs",
        verbose_name=_("contract"),
    )
    old_value = models.DecimalField(
        _("old value"),
        max_digits=10,
        decimal_places=2,
    )
    new_value = models.DecimalField(
        _("new value"),
        max_digits=10,
        decimal_places=2,
    )
    total_received = models.DecimalField(
        _("total received"),
        max_digits=12,
        decimal_places=2,
        help_text=_("Sum of paid_amounts before reset (for refund reference)"),
    )
    changed_by = models.ForeignKey(
        "authentication.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="contract_value_changes",
        verbose_name=_("changed by"),
    )

    class Meta:
        db_table = "contract_value_change_logs"
        verbose_name = _("contract value change log")
        verbose_name_plural = _("contract value change logs")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.contract} - {self.old_value} → {self.new_value}"


class TransitionType(models.TextChoices):
    """أنواع طلبات النقل المرحلي الثابتة"""

    STAGE_ONE = "stage_one", _("نقل إلى المرحلة الأولى")
    STAGE_TWO = "stage_two", _("نقل إلى المرحلة الثانية")
    STAGE_THREE = "stage_three", _("نقل إلى المرحلة الثالثة")
    STAGE_ONE_TWO = "stage_one_two", _("نقل إلى المرحلة الأولى + الثانية")
    STAGE_TWO_THREE = "stage_two_three", _("نقل إلى المرحلة الثانية + الثالثة")
    STAGE_ONE_TWO_THREE = (
        "stage_one_two_three",
        _("نقل إلى المرحلة الأولى + الثانية + الثالثة"),
    )


class StageTransitionRequest(TimeStampedModel):
    """طلب النقل المرحلي - للموافقات المالية/الإدارية"""

    contract = models.ForeignKey(
        Contract,
        on_delete=models.CASCADE,  # ✅ Changed: لا يُحذف العقد إذا كان له طلبات نقل مرحلي
        related_name="stage_transition_requests",
        verbose_name=_("contract"),
    )
    transition_type = models.CharField(
        _("transition type"),
        max_length=30,
        choices=TransitionType.choices,
    )
    action = models.CharField(_("action"), max_length=150)
    description = models.TextField(_("description"))
    # Three-state approval pattern
    is_approved = models.BooleanField(
        _("is approved"),
        null=True,
        blank=True,
        default=None,
        help_text=_("None=pending, True=approved, False=rejected"),
    )
    responsed_at = models.DateTimeField(
        _("responsed at"),
        null=True,
        blank=True,
    )
    rejection_reason = models.TextField(_("rejection reason"), blank=True)
    # User tracking
    created_by = models.ForeignKey(
        "authentication.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_stage_transitions",
        verbose_name=_("created by"),
    )
    responsed_by = models.ForeignKey(
        "authentication.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="responsed_stage_transitions",
        verbose_name=_("responsed by"),
    )
    is_read_by_sales_rep = models.BooleanField(
        default=True,  # True لأن المندوب هو اللي أنشأه (شافه)
        verbose_name="مقروء من المندوب",
    )

    class Meta:
        db_table = "stage_transition_requests"
        verbose_name = _("stage transition request")
        verbose_name_plural = _("stage transition requests")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.contract.contract_number} - {self.get_transition_type_display()}"


class StageTransitionAttachment(TimeStampedModel):
    """ملفات مرفقة لطلبات النقل المرحلي"""

    stage_transition_request = models.ForeignKey(
        StageTransitionRequest,
        on_delete=models.CASCADE,
        related_name="attachments",
        verbose_name=_("stage transition request"),
    )
    file = models.FileField(
        upload_to="contracts/stage_transitions/%Y/%m/",
        validators=[
            validators.FileExtensionValidator(
                ["pdf", "xlsx", "docx", "pptx", "jpg", "png"]
            )
        ],
    )

    class Meta:
        db_table = "stage_transition_attachments"
        verbose_name = _("stage transition attachment")
        verbose_name_plural = _("stage transition attachments")


class ManufacturingRequest(TimeStampedModel):
    """طلب التصنيع - للتنفيذ التشغيلي في المصنع"""

    contract = models.ForeignKey(
        Contract,
        on_delete=models.CASCADE,  # يمنع حذف العقد إذا كان له طلبات تصنيع
        related_name="manufacturing_requests",
        verbose_name=_("contract"),
    )
    stage_transition_request = models.ForeignKey(
        StageTransitionRequest,
        on_delete=models.CASCADE,
        related_name="manufacturing_requests",
        verbose_name=_("stage transition request"),
    )
    # Independent fields (user must enter new data when creating new request)
    action = models.CharField(_("action"), max_length=150)
    description = models.TextField(_("description"))
    # Approval/Rejection state
    is_approved = models.BooleanField(
        _("is approved"),
        null=True,
        blank=True,
        default=None,
        help_text=_("None=pending, True=approved, False=not approved"),
    )
    is_rejected = models.BooleanField(
        _("is rejected"),
        null=True,
        blank=True,
        default=None,
        help_text=_("None=pending, True=rejected, False=not rejected"),
    )
    # Execution state (after approval)
    is_executed = models.BooleanField(
        _("is executed"),
        null=True,
        blank=True,
        default=None,
        help_text=_("None=pending, True=executed, False=not executed"),
    )
    executed_at = models.DateTimeField(
        _("executed at"),
        null=True,
        blank=True,
        help_text=_("Date and time when the request was executed"),
    )
    responsed_at = models.DateTimeField(
        _("responsed at"),
        null=True,
        blank=True,
    )
    rejection_reason = models.TextField(_("rejection reason"), blank=True)
    # User tracking
    created_by = models.ForeignKey(
        "authentication.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_manufacturing_requests",
        verbose_name=_("created by"),
    )
    responsed_by = models.ForeignKey(
        "authentication.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="responsed_manufacturing_requests",
        verbose_name=_("responsed by"),
    )
    # ✅ أضف هذا الحقل
    is_read_by_sales_rep = models.BooleanField(
        default=True,
        verbose_name="مقروء من المندوب",
    )

    class Meta:
        db_table = "manufacturing_requests"
        verbose_name = _("manufacturing request")
        verbose_name_plural = _("manufacturing requests")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.contract.contract_number} - Manufacturing Request #{self.id}"


class ManufacturingAttachment(TimeStampedModel):
    """ملفات مرفقة لطلبات التصنيع"""

    manufacturing_request = models.ForeignKey(
        ManufacturingRequest,
        on_delete=models.CASCADE,  # ✅ Changed: المرفق تابع لطلب التصنيع ويُحذف معه
        related_name="attachments",
        verbose_name=_("manufacturing request"),
    )
    file = models.FileField(
        upload_to="contracts/manufacturing_requests/%Y/%m/",
        validators=[
            validators.FileExtensionValidator(
                ["pdf", "xlsx", "docx", "pptx", "jpg", "png"]
            )
        ],
    )

    class Meta:
        db_table = "manufacturing_attachments"
        verbose_name = _("manufacturing attachment")
        verbose_name_plural = _("manufacturing attachments")
