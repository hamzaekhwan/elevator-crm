from decimal import ROUND_HALF_UP, Decimal
from typing import Self

from django.core import validators
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.fields import AutoReferenceField
from apps.core.models import TimeStampedModel
from apps.core.query import RoleBasedQuerySet


class InstallmentStatus(models.TextChoices):
    UNPAID = "unpaid", _("غير مدفوع")
    PARTIALLY_PAID = "partially_paid", _("مدفوع جزئياً")
    PAID = "paid", _("مدفوع")


class InstallmentQuerySet(RoleBasedQuerySet):
    def for_contract(self, contract_id) -> Self:
        return self.filter(contract_id=contract_id)

    def open_installments(self) -> Self:
        return self.filter(is_closed=False).order_by("order")

    def for_admin(self) -> Self:
        return self.all()

    def for_accountant(self) -> Self:
        return self.all()

    def for_sales_coord(self, sales_coord) -> Self:
        return self.filter(
            contract__client__sales_rep__team_member__team__coordinator=sales_coord
        )

    def for_sales_rep(self, sales_rep) -> Self:
        return self.filter(contract__client__sales_rep=sales_rep)

    def for_maintenance(self) -> Self:
        return self.none()

    def for_warehouse_keeper(self) -> Self:
        return self.none()

    def for_factory_manager(self) -> Self:
        return self.none()

    def for_sub_warehouse_manager(self, user) -> Self:
        return self.none()


class InstallmentManager(models.Manager):
    def get_queryset(self) -> InstallmentQuerySet:
        return InstallmentQuerySet(self.model, using=self._db)

    def for_user(self, user) -> InstallmentQuerySet:
        return self.get_queryset().for_user(user)


class Installment(TimeStampedModel):
    contract = models.ForeignKey(
        "contracts.Contract",
        on_delete=models.CASCADE,
        related_name="installments",
        verbose_name=_("contract"),
    )
    description = models.CharField(
        _("description"),
        max_length=200,
        help_text=_("e.g., 'دفعة عند التعاقد', 'دفعة عند التوريد'"),
    )
    percentage = models.DecimalField(
        _("percentage"),
        max_digits=5,
        decimal_places=2,
        validators=[
            validators.MinValueValidator(Decimal("0.01")),
            validators.MaxValueValidator(Decimal("100.00")),
        ],
    )
    paid_amount = models.DecimalField(
        _("paid amount"),
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    amount_text = models.CharField(
        _("amount in words"),
        max_length=300,
        blank=True,
    )
    is_closed = models.BooleanField(
        _("is closed"),
        default=False,
        db_index=True,
    )
    order = models.PositiveSmallIntegerField(
        _("order"),
        default=0,
        help_text=_("Order for payment overflow logic"),
    )

    objects = InstallmentManager()

    class Meta:
        db_table = "installments"
        verbose_name = _("installment")
        verbose_name_plural = _("installments")
        ordering = ["order", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["contract", "order"],
                name="unique_contract_installment_order",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.contract.contract_number} - {self.description} ({self.percentage}%)"
        )

    @property
    def amount(self) -> Decimal:
        """Calculate installment amount from contract value."""
        # Use annotated value if available (optimized)
        if hasattr(self, "_amount") and self._amount is not None:
            return self._amount
        # Fallback to calculation
        return (self.contract.contract_value * self.percentage / 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    @property
    def remaining_amount(self) -> Decimal:
        """Calculate remaining amount to be paid."""
        # Use annotated value if available (optimized)
        if hasattr(self, "_remaining_amount") and self._remaining_amount is not None:
            return self._remaining_amount
        # Fallback to calculation
        return max(Decimal("0.00"), self.amount - self.paid_amount)

    @property
    def status(self) -> str:
        """Determine installment status based on payment."""
        if self.is_closed or self.paid_amount >= self.amount:
            return InstallmentStatus.PAID
        if self.paid_amount > 0:
            return InstallmentStatus.PARTIALLY_PAID
        return InstallmentStatus.UNPAID

    def close_if_paid(self) -> bool:
        """Close installment if fully paid. Returns True if closed."""
        if self.paid_amount >= self.amount and not self.is_closed:
            self.is_closed = True
            self.save(update_fields=["is_closed", "updated_at"])
            return True
        return False


class PaymentQuerySet(RoleBasedQuerySet):
    def for_admin(self) -> Self:
        return self.all()

    def for_accountant(self) -> Self:
        return self.all()

    def for_sales_coord(self, sales_coord) -> Self:
        return self.filter(
            client__sales_rep__team_member__team__coordinator=sales_coord
        )

    def for_sales_rep(self, sales_rep) -> Self:
        return self.filter(client__sales_rep=sales_rep)

    def for_maintenance(self) -> Self:
        return self.none()

    def for_warehouse_keeper(self) -> Self:
        return self.none()

    def for_factory_manager(self) -> Self:
        return self.none()

    def for_sub_warehouse_manager(self, user) -> Self:
        return self.none()


class PaymentManager(models.Manager):
    def get_queryset(self) -> PaymentQuerySet:
        return PaymentQuerySet(self.model, using=self._db)

    def for_user(self, user) -> PaymentQuerySet:
        return self.get_queryset().for_user(user)


class Payment(TimeStampedModel):
    receipt_number = AutoReferenceField(
        prefix="REC",
        verbose_name=_("receipt number"),
    )
    amount = models.DecimalField(_("amount"), max_digits=10, decimal_places=2)
    amount_words = models.CharField(_("amount words"), max_length=200)
    payment_date = models.DateField(_("payment date"))
    payment_method = models.CharField(
        _("payment method"),
        max_length=50,
    )
    receiving_party = models.CharField(_("receiving party"), max_length=100)
    note = models.TextField(_("note"))
    pdf_file = models.FileField(
        _("PDF file"),
        upload_to="payments/pdfs",
        blank=True,
        validators=[validators.FileExtensionValidator(["pdf"])],
    )
    contract = models.ForeignKey(
        "contracts.Contract",
        on_delete=models.SET_NULL,
        related_name="payments",
        null=True,
        blank=True,
        verbose_name=_("contract"),
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.CASCADE,
        related_name="payments",
        verbose_name=_("client"),
    )
    installment = models.ForeignKey(
        "payments.Installment",
        on_delete=models.SET_NULL,
        related_name="payments",
        null=True,
        blank=True,
        verbose_name=_("installment"),
        help_text=_("The installment this payment is applied to"),
    )
    is_read_by_accountant = models.BooleanField(
        _("read by accountant"),
        default=False,
    )

    objects = PaymentManager()

    class Meta:
        db_table = "payments"
        verbose_name = _("payment")
        verbose_name_plural = _("payments")
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
