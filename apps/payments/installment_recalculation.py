"""
Installment Recalculation Service

Handles recalculation of installments when contract value changes.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from django.db import transaction

from apps.payments.models import Installment


class RecalculationResult(NamedTuple):
    """Result of installment recalculation."""

    old_contract_value: Decimal
    new_contract_value: Decimal
    total_paid: Decimal
    overflow_amount: Decimal
    affected_installments: list[dict]
    has_excess_payment: bool  # True if total paid > new contract value


class InstallmentRecalculationService:
    """
    Service for recalculating installments when contract value changes.

    Key behaviors:
    1. Preserves paid_amount - never resets actual payments
    2. Recalculates installment amounts based on new contract value
    3. Applies overflow logic when paid exceeds new amount
    4. Updates is_closed status based on new calculations
    """

    @classmethod
    @transaction.atomic
    def recalculate_on_value_change(
        cls,
        contract,
        new_value: Decimal,
    ) -> RecalculationResult:
        """
        Recalculate all installments when contract value changes.

        Args:
            contract: Contract instance
            new_value: New contract value

        Returns:
            RecalculationResult with details of what changed
        """
        old_value = contract.contract_value

        # Get all installments ordered by their order field
        installments = list(
            Installment.objects.filter(contract=contract)
            .order_by("order")
            .select_for_update()
        )

        if not installments:
            return RecalculationResult(
                old_contract_value=old_value,
                new_contract_value=new_value,
                total_paid=Decimal("0"),
                overflow_amount=Decimal("0"),
                affected_installments=[],
                has_excess_payment=False,
            )

        # Calculate total paid across all installments
        total_paid = sum(inst.paid_amount for inst in installments)

        # Check if total paid exceeds new contract value
        has_excess_payment = total_paid > new_value

        # Process each installment
        affected = []
        overflow = Decimal("0")  # Overflow from previous installment

        for installment in installments:
            old_amount = cls._calculate_amount(old_value, installment.percentage)
            new_amount = cls._calculate_amount(new_value, installment.percentage)

            old_paid = installment.paid_amount
            old_is_closed = installment.is_closed

            # Add any overflow from previous installment
            new_paid = old_paid + overflow
            overflow = Decimal("0")  # Reset overflow

            # Check if paid exceeds new amount (creates overflow)
            if new_paid > new_amount:
                overflow = new_paid - new_amount
                new_paid = new_amount  # Cap at max amount

            # Update installment
            installment.paid_amount = new_paid

            # Update closed status
            if new_paid >= new_amount:
                installment.is_closed = True
            else:
                installment.is_closed = False

            installment.save(update_fields=["paid_amount", "is_closed", "updated_at"])

            # Track changes
            affected.append(
                {
                    "id": installment.id,
                    "description": installment.description,
                    "percentage": str(installment.percentage),
                    "old_amount": str(old_amount),
                    "new_amount": str(new_amount),
                    "old_paid": str(old_paid),
                    "new_paid": str(new_paid),
                    "overflow_added": str(old_paid + (new_paid - old_paid) - old_paid)
                    if new_paid > old_paid
                    else "0",
                    "overflow_to_next": str(overflow) if overflow > 0 else "0",
                    "was_closed": old_is_closed,
                    "is_closed": installment.is_closed,
                    "status_changed": old_is_closed != installment.is_closed,
                }
            )

        # Handle any remaining overflow (shouldn't happen if percentages = 100%)
        final_overflow = overflow

        return RecalculationResult(
            old_contract_value=old_value,
            new_contract_value=new_value,
            total_paid=total_paid,
            overflow_amount=final_overflow,
            affected_installments=affected,
            has_excess_payment=has_excess_payment,
        )

    @classmethod
    def _calculate_amount(cls, contract_value: Decimal, percentage: Decimal) -> Decimal:
        """Calculate installment amount from contract value and percentage."""
        return (contract_value * percentage / 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    @classmethod
    def preview_recalculation(
        cls,
        contract,
        new_value: Decimal,
    ) -> RecalculationResult:
        """
        Preview what would happen if contract value changes.
        Does NOT save any changes - for UI preview only.

        Args:
            contract: Contract instance
            new_value: Proposed new contract value

        Returns:
            RecalculationResult showing what would change
        """
        old_value = contract.contract_value

        installments = list(
            Installment.objects.filter(contract=contract).order_by("order")
        )

        if not installments:
            return RecalculationResult(
                old_contract_value=old_value,
                new_contract_value=new_value,
                total_paid=Decimal("0"),
                overflow_amount=Decimal("0"),
                affected_installments=[],
                has_excess_payment=False,
            )

        total_paid = sum(inst.paid_amount for inst in installments)
        has_excess_payment = total_paid > new_value

        affected = []
        overflow = Decimal("0")

        for installment in installments:
            old_amount = cls._calculate_amount(old_value, installment.percentage)
            new_amount = cls._calculate_amount(new_value, installment.percentage)

            old_paid = installment.paid_amount
            new_paid = old_paid + overflow
            overflow = Decimal("0")

            if new_paid > new_amount:
                overflow = new_paid - new_amount
                new_paid = new_amount

            new_is_closed = new_paid >= new_amount

            affected.append(
                {
                    "id": installment.id,
                    "description": installment.description,
                    "percentage": str(installment.percentage),
                    "old_amount": str(old_amount),
                    "new_amount": str(new_amount),
                    "old_paid": str(old_paid),
                    "new_paid": str(new_paid),
                    "was_closed": installment.is_closed,
                    "will_be_closed": new_is_closed,
                    "status_will_change": installment.is_closed != new_is_closed,
                }
            )

        return RecalculationResult(
            old_contract_value=old_value,
            new_contract_value=new_value,
            total_paid=total_paid,
            overflow_amount=overflow,
            affected_installments=affected,
            has_excess_payment=has_excess_payment,
        )
