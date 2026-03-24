# apps/contracts/management/commands/deactivate_expired_contracts.py

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.contracts.models import MaintenanceContract


class Command(BaseCommand):
    help = "Deactivate maintenance contracts that have passed their end_date"

    def handle(self, *args, **options):
        today = timezone.now().date()

        expired = MaintenanceContract.objects.filter(
            is_active=True,
            end_date__lt=today,
        )

        count = expired.count()

        if count == 0:
            self.stdout.write(self.style.SUCCESS("No expired contracts found."))
            return

        updated = expired.update(is_active=False)

        self.stdout.write(
            self.style.SUCCESS(
                f"Deactivated {updated} expired maintenance contract(s)."
            )
        )
