import re
from typing import Self

from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Exists, OuterRef
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel
from apps.core.query import RoleBasedQuerySet
from apps.core.utils import get_current_date


class ClientSource(models.TextChoices):
    FORMER_CLIENT = "former_client", _("Former Client")
    REFERRAL = "referral", _("Referral")
    SOCIAL_MEDIA = "social_media", _("Social Media")
    WEBSITE = "website", _("Website")
    NEW_CLIENT = "new_client", _("New Client")
    OTHER = "other", _("Other")


class ClientType(models.TextChoices):
    BROKER = "broker", _("Broker")
    COMPANY = "company", _("Company")
    INDIVIDUAL = "individual", _("Individual")


class ClientQuerySet(RoleBasedQuerySet):
    def with_related_data(self) -> Self:
        """Optimize queries by selecting related sales rep data."""
        return self.select_related("sales_rep__branch")

    def with_reminder_today(self) -> Self:
        """Annotate queryset with whether client has a reminder today."""
        today = timezone.now().date()
        return self.annotate(
            has_reminder_today=Exists(
                Reminder.objects.filter(client_id=OuterRef("pk"), date=today)
            )
        ).order_with_default("-has_reminder_today")

    def for_admin(self) -> Self:
        """ADMIN has full access to all clients."""
        return self.with_related_data().all()

    def for_accountant(self) -> Self:
        """ACCOUNTANT has full access to all clients."""
        return self.with_related_data().all()

    def for_sales_coord(self, sales_coord) -> Self:
        """SALES_COORD can access only clients from their team members."""
        return (
            self.with_related_data()
            .filter(sales_rep__team_member__team__coordinator=sales_coord)
            .all()
        )

    def for_sales_rep(self, sales_rep) -> Self:
        """SALES_REP can access only their own clients."""
        return self.with_related_data().filter(sales_rep=sales_rep).all()

    def for_maintenance(self) -> Self:
        """MAINTENANCE has no access to clients."""
        return self.none()

    def for_warehouse_keeper(self) -> Self:
        """WAREHOUSE_KEEPER has no access to clients."""
        return self.with_related_data().all()

    def for_factory_manager(self) -> Self:
        """FACTORY_MANAGER has no access to clients."""
        return self.with_related_data().all()

    def for_sub_warehouse_manager(self, user) -> Self:
        """SUB_WAREHOUSE_MANAGER has no access to clients."""
        return self.none()


class ClientManager(models.Manager):
    def get_queryset(self) -> ClientQuerySet:
        return ClientQuerySet(self.model, using=self._db)

    def for_user(self, user) -> ClientQuerySet:
        return self.get_queryset().for_user(user)


class Client(TimeStampedModel):
    full_name_ar = models.CharField(_("full name ar"), max_length=150)
    full_name_en = models.CharField(_("full name en"), max_length=150)
    phone_number = models.CharField(
        _("phone number"),
        max_length=15,
        unique=True,
        error_messages={"unique": _("A client with this phone number already exists.")},
    )
    city = models.CharField(_("city ar"), max_length=50)
    address_ar = models.CharField(_("address ar"), max_length=150)
    address_en = models.CharField(_("address en"), max_length=150)
    source = models.CharField(_("source"), max_length=20, choices=ClientSource.choices)
    type = models.CharField(_("type"), max_length=20, choices=ClientType.choices)
    date_joined = models.DateField(_("date joined"), default=get_current_date)
    sales_rep = models.ForeignKey(
        "authentication.SalesRep",
        on_delete=models.SET_NULL,
        null=True,
        related_name="clients",
        verbose_name=_("sales rep"),
    )
    note = models.TextField(_("note"), blank=True)
    location = models.URLField(_("location"), blank=True)

    objects = ClientManager()

    class Meta:
        db_table = "clients"
        verbose_name = _("client")
        verbose_name_plural = _("clients")
        constraints = [
            models.UniqueConstraint(
                fields=["full_name_ar", "phone_number", "source", "type"],
                name="unique_client",
                violation_error_message=_("A client with this info already exists."),
            )
        ]

    def __str__(self) -> str:
        return self.full_name_ar

    def save(self, *args, **kwargs):
        self.full_name_ar = re.sub(r"\s+", " ", self.full_name_ar.strip())
        self.full_name_en = re.sub(r"\s+", " ", self.full_name_en.strip())
        super().save(*args, **kwargs)


class ClientActivity(TimeStampedModel):
    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="activities",
        verbose_name=_("client"),
    )
    action = models.CharField(_("action"), max_length=50)
    description = models.TextField(_("description"))

    class Meta:
        db_table = "client_activities"
        verbose_name = _("client activity")
        verbose_name_plural = _("client activities")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.description


class Attachment(TimeStampedModel):
    activity = models.ForeignKey(
        ClientActivity,
        on_delete=models.CASCADE,
        related_name="attachments",
        verbose_name=_("activity"),
    )
    file = models.FileField(
        upload_to="clients/attachments",
        blank=True,
        null=True,
        validators=[FileExtensionValidator(["pdf", "xlsx", "docx", "pptx"])],
    )

    class Meta:
        db_table = "attachments"
        verbose_name = _("attachment")
        verbose_name_plural = _("attachments")

    def __str__(self) -> str:
        return self.file.name


class Reminder(TimeStampedModel):
    date = models.DateField(_("date"))
    email = models.EmailField(_("email address"))
    description = models.TextField(_("description"))
    client = models.ForeignKey(
        Client,
        on_delete=models.CASCADE,
        related_name="reminders",
        verbose_name=_("client"),
    )

    class Meta:
        db_table = "reminders"
        verbose_name = _("reminder")
        verbose_name_plural = _("reminders")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.description
