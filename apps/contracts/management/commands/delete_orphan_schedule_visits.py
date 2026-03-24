"""
Management Command: delete_orphan_schedule_visits
===================================================
حذف الزيارات المجدولة (ScheduleVisit) للعقود التي لا تملك أي زيارة مكتملة.

المنطق:
  - يبحث عن عقود صيانة فعّالة (is_active=True)
  - التي عندها ScheduleVisit معلّقة (completion_date IS NULL)
  - لكن ليس لديها أي ScheduleVisit مكتملة (completion_date IS NOT NULL)
  - يحذف كل الـ ScheduleVisit المعلّقة لهذه العقود

الاستخدام:
    python manage.py delete_orphan_schedule_visits
    python manage.py delete_orphan_schedule_visits --dry-run
"""

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Count, Q


class Command(BaseCommand):
    help = "Delete pending ScheduleVisits for contracts that have zero completed visits"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would be deleted without actually deleting",
        )

    def handle(self, *args, **options):
        from apps.contracts.models import MaintenanceContract, ScheduleVisit

        dry_run = options["dry_run"]

        if dry_run:
            self.stdout.write(self.style.WARNING("=== DRY RUN MODE ===\n"))

        # Find active contracts that have pending visits but ZERO completed visits
        contracts = (
            MaintenanceContract.objects.filter(is_active=True)
            .annotate(
                completed_count=Count(
                    "schedule_visits",
                    filter=Q(schedule_visits__completion_date__isnull=False),
                ),
                pending_count=Count(
                    "schedule_visits",
                    filter=Q(schedule_visits__completion_date__isnull=True),
                ),
            )
            .filter(
                completed_count=0,
                pending_count__gt=0,
            )
        )

        total_contracts = contracts.count()
        self.stdout.write(
            f"Found {total_contracts} contracts with pending visits but zero completed visits"
        )

        if total_contracts == 0:
            self.stdout.write(self.style.SUCCESS("Nothing to delete ✓"))
            return

        # Collect contract IDs
        contract_ids = list(contracts.values_list("id", flat=True))

        # Count visits to delete
        visits_to_delete = ScheduleVisit.objects.filter(
            maintenance_contract_id__in=contract_ids,
            completion_date__isnull=True,
        )
        total_visits = visits_to_delete.count()

        self.stdout.write(f"Total pending ScheduleVisits to delete: {total_visits}")

        # Show sample
        self.stdout.write("\nSample contracts:")
        for mc in contracts.select_related("subscription")[:10]:
            sub_no = mc.subscription.subscription_no if mc.subscription else "—"
            pending = mc.pending_count
            self.stdout.write(
                f"  Contract ID={mc.id} | Sub={sub_no} | "
                f"Pending visits={pending} | freq={mc.visit_frequency_months}mo"
            )

        if dry_run:
            self.stdout.write(
                self.style.WARNING(
                    f"\nDry run: would delete {total_visits} ScheduleVisits from {total_contracts} contracts"
                )
            )
            return

        # Delete
        with transaction.atomic():
            deleted_count = visits_to_delete.delete()[0]

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=" * 50))
        self.stdout.write(self.style.SUCCESS("  DELETION COMPLETED ✓"))
        self.stdout.write(self.style.SUCCESS("=" * 50))
        self.stdout.write(f"  Contracts affected:     {total_contracts}")
        self.stdout.write(f"  ScheduleVisits deleted: {deleted_count}")
