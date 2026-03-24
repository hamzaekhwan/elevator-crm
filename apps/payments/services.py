from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.payments.models import Installment, Payment
from apps.payments.pdf_service import generate_payment_pdf


class PaymentService:
    """Service for handling payment recording with installment overflow logic."""

    @classmethod
    @transaction.atomic
    def record_payment(
        cls,
        installment_id: int,
        amount: Decimal,
        amount_words: str,
        payment_date,
        payment_method: str,
        receiving_party: str,
        note: str = "",
    ) -> dict:
        """
        Record a payment and apply it to installments with overflow handling.
        """
        installment = Installment.objects.select_for_update().get(id=installment_id)

        # Create the payment record
        payment = Payment.objects.create(
            installment=installment,
            contract=installment.contract,
            client=installment.contract.client,
            amount=amount,
            amount_words=amount_words,
            payment_date=payment_date,
            payment_method=payment_method,
            receiving_party=receiving_party,
            note=note,
        )

        # Apply payment with overflow
        affected_installments = cls._apply_payment_with_overflow(installment, amount)

        # Refresh installment from database
        payment.installment.refresh_from_db()

        # Generate PDF
        generate_payment_pdf(payment)

        return {
            "payment": payment,
            "affected_installments": affected_installments,
        }

    @classmethod
    @transaction.atomic
    def delete_payment(cls, payment_id: int) -> dict:
        """
        Delete a payment and reverse its effect on installments.

        This method:
        1. Subtracts the payment amount from affected installments
        2. Reopens installments if they become unpaid
        3. Deletes the PDF file
        4. Deletes the payment record

        Args:
            payment_id: The ID of the payment to delete

        Returns:
            Dictionary with deletion info and affected installments
        """
        try:
            payment = Payment.objects.select_related("installment", "contract").get(
                id=payment_id
            )
        except Payment.DoesNotExist:
            raise ValidationError(_("Payment not found."))

        amount = payment.amount
        affected_installments = []

        # If payment is linked to an installment, reverse the payment
        if payment.installment:
            affected_installments = cls._reverse_payment_with_overflow(
                payment.installment, amount
            )

        # Delete PDF file if exists
        if payment.pdf_file:
            try:
                payment.pdf_file.delete(save=False)
            except Exception:
                pass  # Ignore file deletion errors

        # Store payment info before deletion
        payment_info = {
            "id": payment.id,
            "receipt_number": payment.receipt_number,
            "amount": str(amount),
            "client_id": payment.client_id,
            "contract_id": payment.contract_id if payment.contract else None,
        }

        # Delete the payment
        payment.delete()

        return {
            "deleted_payment": payment_info,
            "affected_installments": affected_installments,
        }

    @classmethod
    def _reverse_payment_with_overflow(
        cls,
        starting_installment: Installment,
        amount: Decimal,
    ) -> list[dict]:
        """
        Reverse payment amount from installments (opposite of overflow logic).

        Starts from the LAST affected installments and works backwards.
        """
        remaining_to_reverse = amount
        affected = []

        # Get all installments for this contract that might have been affected
        # We need to check from the starting installment onwards
        installments = (
            Installment.objects.filter(
                contract=starting_installment.contract,
                order__gte=starting_installment.order,
            )
            .order_by("-order")  # Reverse order - start from last
            .select_for_update()
        )

        for installment in installments:
            if remaining_to_reverse <= 0:
                break

            # How much was paid to this installment?
            if installment.paid_amount <= 0:
                continue

            # Amount to reverse from this installment
            amount_to_reverse = min(remaining_to_reverse, installment.paid_amount)

            # Update installment
            old_paid = installment.paid_amount
            old_is_closed = installment.is_closed

            installment.paid_amount -= amount_to_reverse

            # Reopen if it was closed and now has remaining balance
            if installment.is_closed and installment.paid_amount < installment.amount:
                installment.is_closed = False

            installment.save(update_fields=["paid_amount", "is_closed", "updated_at"])

            affected.append(
                {
                    "id": installment.id,
                    "description": installment.description,
                    "reversed_amount": str(amount_to_reverse),
                    "old_paid_amount": str(old_paid),
                    "new_paid_amount": str(installment.paid_amount),
                    "was_closed": old_is_closed,
                    "is_closed": installment.is_closed,
                }
            )

            remaining_to_reverse -= amount_to_reverse

        # Return in correct order (by installment order)
        return list(reversed(affected))

    @classmethod
    def _apply_payment_with_overflow(
        cls,
        starting_installment: Installment,
        amount: Decimal,
    ) -> list[dict]:
        """
        Apply payment amount to installments with overflow logic.
        """
        remaining_payment = amount
        affected = []

        installments = (
            Installment.objects.filter(
                contract=starting_installment.contract,
                is_closed=False,
                order__gte=starting_installment.order,
            )
            .order_by("order")
            .select_for_update()
        )

        for installment in installments:
            if remaining_payment <= 0:
                break

            installment_remaining = installment.remaining_amount

            if installment_remaining <= 0:
                continue

            amount_to_apply = min(remaining_payment, installment_remaining)

            installment.paid_amount += amount_to_apply
            installment.save(update_fields=["paid_amount", "updated_at"])

            if installment.paid_amount >= installment.amount:
                installment.is_closed = True
                installment.save(update_fields=["is_closed", "updated_at"])

            affected.append(
                {
                    "id": installment.id,
                    "description": installment.description,
                    "applied_amount": str(amount_to_apply),
                    "new_paid_amount": str(installment.paid_amount),
                    "is_closed": installment.is_closed,
                }
            )

            remaining_payment -= amount_to_apply

        return affected


class InstallmentService:
    """Service for installment management operations."""

    @classmethod
    def validate_installments_total(cls, installments_data: list[dict]) -> bool:
        total = sum(Decimal(str(item["percentage"])) for item in installments_data)

        if total != Decimal("100.00"):
            raise serializers.ValidationError(
                _(
                    "Installment percentages must total 100%%. Current total: %(total)s%%"
                )
                % {"total": total}
            )

        return True

    @classmethod
    def validate_unique_orders(cls, installments_data: list[dict]) -> bool:
        orders = [
            item.get("order", idx + 1) for idx, item in enumerate(installments_data)
        ]

        if len(orders) != len(set(orders)):
            raise ValidationError(
                _("Installment orders must be unique. Duplicate order values found.")
            )

        return True

    @classmethod
    @transaction.atomic
    def create_installments_for_contract(
        cls,
        contract,
        installments_data: list[dict],
    ) -> list[Installment]:
        cls.validate_installments_total(installments_data)
        cls.validate_unique_orders(installments_data)

        installments = []
        for idx, data in enumerate(installments_data):
            installment = Installment.objects.create(
                contract=contract,
                description=data["description"],
                percentage=Decimal(str(data["percentage"])),
                order=data.get("order", idx + 1),
                amount_text=data.get("amount_text", ""),
            )
            installments.append(installment)

        return installments

    @classmethod
    def get_contract_installment_summary(cls, contract_id: int) -> dict:
        from django.db.models import Sum

        installments = Installment.objects.filter(
            contract_id=contract_id
        ).select_related("contract")

        if not installments.exists():
            return {
                "total_amount": Decimal("0.00"),
                "total_paid": Decimal("0.00"),
                "total_remaining": Decimal("0.00"),
                "installment_count": 0,
                "closed_count": 0,
                "open_count": 0,
            }

        contract = installments.first().contract
        contract_value = contract.contract_value

        summary = installments.aggregate(total_paid=Sum("paid_amount"))

        total_paid = summary["total_paid"] or Decimal("0.00")

        return {
            "total_amount": contract_value,
            "total_paid": total_paid,
            "total_remaining": contract_value - total_paid,
            "installment_count": installments.count(),
            "closed_count": installments.filter(is_closed=True).count(),
            "open_count": installments.filter(is_closed=False).count(),
        }
