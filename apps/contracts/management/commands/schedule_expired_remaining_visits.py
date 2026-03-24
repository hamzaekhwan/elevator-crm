"""
Management Command: schedule_expired_remaining_visits
======================================================
جدولة الزيارات المتبقية للعقود المنتهية التي لم تكتمل زياراتها.

المنطق:
  1. يقرأ ملف Excel الذي يحتوي على العقود المنتهية
  2. لكل عقد: يحسب الزيارات المتبقية = المفترضة - الفعلية
  3. يبحث عن آخر زيارة مكتملة (ScheduleVisit) في النظام
  4. يجدول الزيارات المتبقية بناءً على:
     - تاريخ آخر زيارة مكتملة + التردد
     - أو تاريخ بداية العقد + التردد إذا لا يوجد زيارات

الاستخدام:
    python manage.py schedule_expired_remaining_visits /path/to/expired.xlsx --dry-run
    python manage.py schedule_expired_remaining_visits /path/to/expired.xlsx
"""

import os
from collections import defaultdict
from datetime import date

import pandas as pd
from dateutil.relativedelta import relativedelta
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max, Q


class Command(BaseCommand):
    help = "Schedule remaining visits for expired contracts that have incomplete visits"

    def add_arguments(self, parser):
        parser.add_argument(
            "file_path",
            type=str,
            help="Path to the expired contracts Excel file",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show summary without saving",
        )

    def handle(self, *args, **options):
        from apps.contracts.models import (
            MaintenanceContract,
            MaintenanceSubscription,
            ScheduleVisit,
        )

        file_path = options["file_path"]
        dry_run = options["dry_run"]

        if not os.path.isfile(file_path):
            raise CommandError(f"File not found: {file_path}")

        if dry_run:
            self.stdout.write(self.style.WARNING("=== DRY RUN MODE ===\n"))

        # ══════════════════════════════════════════
        # 1. Read expired contracts from Excel
        # ══════════════════════════════════════════
        self.stdout.write("[1/4] Reading expired contracts from Excel...")
        records = self._read_excel(file_path)
        self.stdout.write(f"  → {len(records)} contracts with remaining visits")
        total_remaining = sum(r["remaining"] for r in records)
        self.stdout.write(f"  → {total_remaining} total remaining visits to schedule")

        # ══════════════════════════════════════════
        # 2. Match with DB contracts
        # ══════════════════════════════════════════
        self.stdout.write("\n[2/4] Matching with database contracts...")

        sub_to_contracts = defaultdict(list)
        for mc in (
            MaintenanceContract.objects.filter(subscription__isnull=False)
            .select_related("subscription")
            .order_by("subscription_id", "id")
            .iterator()
        ):
            sub_to_contracts[mc.subscription.subscription_no].append(mc)

        self.stdout.write(f"  → {len(sub_to_contracts)} subscriptions loaded")

        # ══════════════════════════════════════════
        # 3. Get last completed visit for each contract
        # ══════════════════════════════════════════
        self.stdout.write("\n[3/4] Finding last completed visit for each contract...")

        # Get last completion_date per maintenance_contract
        last_completed = dict(
            ScheduleVisit.objects.filter(completion_date__isnull=False)
            .values("maintenance_contract_id")
            .annotate(last_date=Max("completion_date"))
            .values_list("maintenance_contract_id", "last_date")
        )

        # Get max visit_number per maintenance_contract
        max_visit_numbers = dict(
            ScheduleVisit.objects.values("maintenance_contract_id")
            .annotate(max_num=Max("visit_number"))
            .values_list("maintenance_contract_id", "max_num")
        )

        # ✅ Get existing pending visits count per contract
        from django.db.models import Count

        existing_pending = dict(
            ScheduleVisit.objects.filter(completion_date__isnull=True)
            .values("maintenance_contract_id")
            .annotate(pending_count=Count("id"))
            .values_list("maintenance_contract_id", "pending_count")
        )

        self.stdout.write(f"  → {len(last_completed)} contracts have completed visits")
        self.stdout.write(
            f"  → {len(existing_pending)} contracts already have pending visits"
        )

        # ══════════════════════════════════════════
        # 4. Build schedule visits
        # ══════════════════════════════════════════
        self.stdout.write("\n[4/4] Building schedule visits...")

        schedule_visits_to_create = []
        stats = {
            "matched": 0,
            "not_found": 0,
            "skipped_no_date": 0,
            "skipped_has_pending": 0,
            "visits_created": 0,
            "used_last_visit": 0,
            "used_start_date": 0,
        }
        not_found_contracts = []

        for record in records:
            contract_no = record["contract_no"]
            mc_list = sub_to_contracts.get(contract_no, [])

            if not mc_list:
                stats["not_found"] += 1
                not_found_contracts.append(contract_no)
                continue

            mc = mc_list[0]
            stats["matched"] += 1

            # Determine reference date
            last_date = last_completed.get(mc.id)
            if last_date:
                reference_date = last_date
                stats["used_last_visit"] += 1
            elif mc.start_date:
                reference_date = mc.start_date
                stats["used_start_date"] += 1
            else:
                stats["skipped_no_date"] += 1
                continue

            # Get current max visit number
            current_max = max_visit_numbers.get(mc.id, 0) or 0
            next_number = current_max + 1

            # Schedule remaining visits (subtract already pending)
            freq_months = record["freq_months"]
            already_pending = existing_pending.get(mc.id, 0)
            remaining = max(0, record["remaining"] - already_pending)

            if remaining == 0:
                stats["skipped_has_pending"] += 1
                continue

            next_date = reference_date + relativedelta(months=freq_months)

            # ✅ Skip dates that already have a pending visit
            existing_pending_dates = set(
                ScheduleVisit.objects.filter(
                    maintenance_contract=mc,
                    completion_date__isnull=True,
                ).values_list("visit_date", flat=True)
            )

            for _ in range(remaining):
                # Skip if this date (or ±3 days) already has a pending visit
                has_conflict = any(
                    abs((next_date - d).days) <= 3 for d in existing_pending_dates
                )
                if has_conflict:
                    next_date += relativedelta(months=freq_months)
                    next_number += 1
                    continue

                schedule_visits_to_create.append(
                    ScheduleVisit(
                        maintenance_contract=mc,
                        visit_date=next_date,
                        completion_date=None,
                        visit_number=next_number,
                        maintenance=None,
                    )
                )
                stats["visits_created"] += 1
                next_date += relativedelta(months=freq_months)
                next_number += 1

        # ══════════════════════════════════════════
        # Print summary
        # ══════════════════════════════════════════
        self.stdout.write("")
        self.stdout.write("=" * 55)
        self.stdout.write("  SUMMARY")
        self.stdout.write("=" * 55)
        self.stdout.write(f"  Contracts in file:       {len(records)}")
        self.stdout.write(f"  Matched in DB:           {stats['matched']}")
        self.stdout.write(f"  Not found:               {stats['not_found']}")
        self.stdout.write(f"  Skipped (no date):       {stats['skipped_no_date']}")
        self.stdout.write(f"  Skipped (has pending):   {stats['skipped_has_pending']}")
        self.stdout.write(f"  Reference date source:")
        self.stdout.write(f"    Last completed visit:  {stats['used_last_visit']}")
        self.stdout.write(f"    Start date:            {stats['used_start_date']}")
        self.stdout.write(f"  ScheduleVisits to create: {stats['visits_created']}")

        if not_found_contracts:
            self.stdout.write(
                self.style.WARNING(
                    f"\n  ⚠ {len(not_found_contracts)} contracts not found in DB:"
                )
            )
            for cno in not_found_contracts[:20]:
                self.stdout.write(self.style.WARNING(f"    - {cno}"))
            if len(not_found_contracts) > 20:
                self.stdout.write(
                    self.style.WARNING(
                        f"    ... and {len(not_found_contracts) - 20} more"
                    )
                )

        if dry_run:
            self.stdout.write(self.style.WARNING(f"\nDry run complete. No data saved."))
            return

        # ══════════════════════════════════════════
        # Save to DB
        # ══════════════════════════════════════════
        self.stdout.write("\n  Saving to database...")
        with transaction.atomic():
            ScheduleVisit.objects.bulk_create(
                schedule_visits_to_create, batch_size=1000
            )

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=" * 55))
        self.stdout.write(self.style.SUCCESS("  COMPLETED ✓"))
        self.stdout.write(self.style.SUCCESS("=" * 55))
        self.stdout.write(f"  ScheduleVisits created: {stats['visits_created']}")

    def _read_excel(self, file_path: str) -> list[dict]:
        """Read expired contracts from Excel file"""
        df = pd.read_excel(file_path, header=None)
        records = []

        for _, row in df.iterrows():
            if pd.isna(row[10]) or "رقم العقد" in str(row[10]):
                continue

            contract_no = str(row[10]).strip()
            if contract_no.endswith(".0"):
                contract_no = contract_no[:-2]

            try:
                actual = int(float(row[1])) if pd.notna(row[1]) else 0
                expected = int(float(row[2])) if pd.notna(row[2]) else 0
                freq_days = int(float(row[4])) if pd.notna(row[4]) else 60
            except (ValueError, TypeError):
                continue

            remaining = expected - actual
            if remaining <= 0:
                continue

            if freq_days <= 45:
                freq_months = 1
            elif freq_days <= 75:
                freq_months = 2
            else:
                freq_months = 3

            records.append(
                {
                    "contract_no": contract_no,
                    "actual": actual,
                    "expected": expected,
                    "remaining": remaining,
                    "freq_days": freq_days,
                    "freq_months": freq_months,
                }
            )

        return records
