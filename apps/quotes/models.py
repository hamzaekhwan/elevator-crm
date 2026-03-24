from typing import Self

from django.core import validators
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.fields import AutoReferenceField
from apps.core.models import TimeStampedModel
from apps.core.query import RoleBasedQuerySet


class QuoteQuerySet(RoleBasedQuerySet):
    def with_related_data(self) -> Self:
        return self.select_related("client__sales_rep")

    def for_admin(self) -> Self:
        return self.with_related_data()

    def for_sales_coord(self, sales_coord) -> Self:
        return self.with_related_data().filter(
            client__sales_rep__team_member__team__coordinator=sales_coord
        )

    def for_sales_rep(self, sales_rep) -> Self:
        return self.with_related_data().filter(client__sales_rep=sales_rep)

    def for_accountant(self) -> Self:
        return self.with_related_data()

    def for_factory_manager(self) -> Self:
        return self.with_related_data()

    def for_maintenance(self) -> Self:
        return self.none()

    def for_warehouse_keeper(self) -> Self:
        return self.none()

    def for_sub_warehouse_manager(self, user) -> Self:
        return self.none()


class QuoteManager(models.Manager):
    def get_queryset(self) -> QuoteQuerySet:
        return QuoteQuerySet(self.model, using=self._db)

    def for_user(self, user) -> QuoteQuerySet:
        return self.get_queryset().for_user(user)


class Quote(TimeStampedModel):
    quote_number = AutoReferenceField(
        prefix="JO",
        verbose_name=_("quote number"),
    )
    creating_date = models.DateField(_("creating date"))
    concerned = models.CharField(_("concerned"), max_length=50)
    address = models.CharField(_("city"), max_length=50)
    project_type = models.CharField(_("project type"), max_length=50)
    submitted_by = models.CharField(_("submitted by"), max_length=50)
    valid_until = models.DateField(_("valid until"))
    price_before_tax = models.DecimalField(
        _("Price before tax"),
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        help_text=_("Price before 15% tax"),
    )
    price_after_tax = models.DecimalField(
        _("Price after tax"),
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        help_text=_("Price after adding 15% tax"),
    )
    price_after_discount = models.DecimalField(
        _("Price after discount"),
        max_digits=10,
        decimal_places=2,
        blank=True,
        null=True,
        help_text=_("Final price after discount"),
    )
    discount_type = models.CharField(
        _("Discount type"),
        max_length=255,
        blank=True,
        default="",
        help_text=_("Discount description (e.g., special discount, seasonal offer)"),
    )
    show_price_before_tax = models.BooleanField(
        _("Show price before tax in PDF"),
        default=False,
        help_text=_("Display price before tax (without 15%) in PDF"),
    )
    show_price_after_tax = models.BooleanField(
        _("Show price after tax in PDF"),
        default=True,
        help_text=_("Display price after adding 15% tax in PDF"),
    )
    show_price_after_discount = models.BooleanField(
        _("Show price after discount in PDF"),
        default=False,
        help_text=_("Display final price after discount in PDF"),
    )
    tax_number = models.CharField(_("tax number"), max_length=100)
    contain = models.TextField(_("contain"))
    pdf_file = models.FileField(
        _("PDF file"),
        upload_to="quotes/pdfs/",
        blank=True,
        validators=[validators.FileExtensionValidator(["pdf"])],
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.CASCADE,
        related_name="quotes",
        verbose_name=_("client"),
    )

    objects = QuoteManager()

    class Meta:
        db_table = "quotes"
        verbose_name = _("quote")
        verbose_name_plural = _("quotes")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.quote_number


class QuoteItem(TimeStampedModel):
    quote = models.ForeignKey(
        Quote,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name=_("quote"),
    )
    elevator_spec = models.JSONField(_("elevator spec"), default=dict)
    room_spec = models.JSONField(_("room spec"), default=dict)
    security_spec = models.JSONField(_("security spec"), default=list)
    work_requirements = models.JSONField(_("work requirements"), default=list)
    civil_works_on_owner = models.BooleanField(
        _("Civil works on owner"),
        default=True,
        help_text=_(
            "If True, civil works are owner's responsibility. "
            "If False, Jood company will handle them."
        ),
    )
    civil_works_price = models.CharField(max_length=100, blank=True, default="")
    maintainance_warranty = models.JSONField(_("maintainance warranty"), default=list)
    optional_requirements = models.JSONField(_("optional requirements"), default=list)
    payment_strategy = models.JSONField(_("payment strategy"), default=list)
    duration = models.JSONField(_("duration"), default=list)

    class Meta:
        db_table = "quote_items"
        verbose_name = _("quote item")
        verbose_name_plural = _("quote items")
        ordering = ["-created_at"]
