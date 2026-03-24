import logging

from dateutil.relativedelta import relativedelta
from django.db.models import signals
from django.dispatch import receiver

from apps.contracts.models import (
    Contract,
    ContractPhase,
    ContractStatus,
    MaintenanceContract,
    ScheduleVisit,
)
from apps.contracts.signals import contract_status_changed
from datetime import timedelta

logger = logging.getLogger(__name__)


@receiver(signals.post_save, sender=Contract)
def create_contract_phase(sender, instance, created, **kwargs) -> None:
    if created:
        ContractPhase.objects.create(contract=instance)


@receiver(contract_status_changed, sender=Contract)
def handle_contract_status_transition(
    sender, instance, old_status, new_status, **kwargs
) -> None:
    PHASES_MAP = {status: idx for idx, status in enumerate(ContractStatus.values)}

    old_phase = PHASES_MAP.get(old_status)
    new_phase = PHASES_MAP.get(new_status)

    if new_phase > old_phase:
        complete_phase = kwargs.get("complete_phase", False)
        ContractPhase.objects.create_next_phase(instance, new_phase, complete_phase)


# @receiver(signals.post_save, sender=MaintenanceContract)
# def handle_maintenance_contract_status_transition(
#     sender, instance, created, **kwargs
# ) -> None:
#     if created:
#         instance.contract.transition_to_status(
#             ContractStatus.MAINTENANCE, complete_phase=True
#         )
#         # Schedule visits automatically
#         schedule_maintenance_visits(instance)


def schedule_maintenance_visits(maintenance_contract: MaintenanceContract) -> None:
    """
    إنشاء الزيارات المجدولة بناءً على تكرار الزيارات.

    مثال: عقد سنة بزيارة كل شهر = 12 زيارة
    مثال: عقد سنة بزيارة كل شهرين = 6 زيارات
    """
    if not maintenance_contract.start_date or not maintenance_contract.end_date:
        return

    visits = []
    current_date = maintenance_contract.start_date
    visit_number = 1  # ✅ ترقيم تسلسلي

    while current_date < maintenance_contract.end_date:
        visits.append(
            ScheduleVisit(
                maintenance_contract=maintenance_contract,
                visit_date=current_date,
                visit_number=visit_number,  # ✅ ترقيم صحيح
                maintenance=None,
            )
        )
        current_date += timedelta(days=maintenance_contract.visit_frequency_months * 30)
        visit_number += 1

    if visits:
        ScheduleVisit.objects.bulk_create(visits)
        logger.info(
            f"Created {len(visits)} scheduled visits for "
            f"maintenance contract {maintenance_contract.id}"
        )
