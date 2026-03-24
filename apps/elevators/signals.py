from django.apps import apps
from django.db.models import signals
from django.dispatch import receiver

from apps.elevators.models import Elevator
from apps.contracts.models import ContractStatus

Contract = apps.get_model("contracts", "Contract")


@receiver(signals.post_save, sender=Contract)
def create_elevators(sender, instance, created, **kwargs) -> None:
    if created and instance.status != ContractStatus.MAINTENANCE:
        quantity = instance.elevators_quantity
        contract_number = instance.contract_number
        Elevator.objects.bulk_create(
            [
                Elevator(
                    contract=instance,
                    # elevator_no=f"{contract_number}/{i}",
                    elevator_no=f"{i}",
                )
                for i in range(1, quantity + 1)
            ]
        )
