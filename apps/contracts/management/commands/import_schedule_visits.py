"""
Management Command: import_schedule_visits
============================================
استيراد مواعيد زيارات الصيانة من 3 ملفات Excel:
  1. تقرير مواعيد زيارات العملاء   → زيارات مكتملة + قادمة (تواريخ دقيقة)
  2. العملاء المتأخرين عليهم        → تردد الزيارات الدقيق (30/60 يوم)
  3. عقود زياراتها لم تكتمل         → عقود إضافية + عدد زيارات فعلية/مفترضة

يجب تشغيل import_maintenance_data أولاً.

الاستخدام:
    python manage.py import_schedule_visits visits.xlsx overdue.xlsx incomplete.xlsx
    python manage.py import_schedule_visits visits.xlsx overdue.xlsx incomplete.xlsx --dry-run
"""

import logging
from collections import defaultdict
from datetime import datetime

import pandas as pd
from dateutil.relativedelta import relativedelta
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Import schedule visits from legacy Excel files"

    def add_arguments(self, parser):
        parser.add_argument(
            "visits_file",
            type=str,
            help="تقرير مواعيد زيارات العملاء",
        )
        parser.add_argument(
            "overdue_file",
            type=str,
            help="العملاء المتأخرين عليهم",
        )
        parser.add_argument(
            "incomplete_file",
            type=str,
            help="عقود زياراتها لم تكتمل",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate without saving",
        )

    def handle(self, *args, **options):
        self.dry_run = options["dry_run"]

        if self.dry_run:
            self.stdout.write(self.style.WARNING("=== DRY RUN MODE ==="))

        # ══════════════════════════════════════════
        # 1. Read all 3 files
        # ══════════════════════════════════════════
        self.stdout.write("\n[1/5] Reading overdue file...")
        freq_map = self._read_overdue(options["overdue_file"])
        self.stdout.write(f"  → {len(freq_map)} contracts with frequency")

        self.stdout.write("\n[2/5] Reading visits file...")
        visits_data = self._read_visits(options["visits_file"])
        self.stdout.write(f"  → {len(visits_data)} visit records")

        self.stdout.write("\n[3/5] Reading incomplete file...")
        incomplete_data = self._read_incomplete(options["incomplete_file"])
        self.stdout.write(f"  → {len(incomplete_data)} incomplete contracts")

        # ══════════════════════════════════════════
        # 2. Determine which contracts are covered
        # ══════════════════════════════════════════
        visits_contracts = set(r["contract_no"] for r in visits_data)
        incomplete_contracts = set(r["contract_no"] for r in incomplete_data)

        # Incomplete contracts NOT already in visits file
        new_from_incomplete = incomplete_contracts - visits_contracts
        self.stdout.write(
            f"\n  Visits file covers:      {len(visits_contracts)} contracts"
        )
        self.stdout.write(
            f"  Incomplete file covers:  {len(incomplete_contracts)} contracts"
        )
        self.stdout.write(
            f"  New from incomplete:     {len(new_from_incomplete)} contracts"
        )

        # ══════════════════════════════════════════
        # 3. Merge frequency into visits_data
        # ══════════════════════════════════════════
        self.stdout.write("\n[4/5] Merging frequency data...")

        incomplete_freq = {r["contract_no"]: r["freq_months"] for r in incomplete_data}

        self._merge_frequency(visits_data, freq_map, incomplete_freq)

        # ══════════════════════════════════════════
        # 4. Validate
        # ══════════════════════════════════════════
        self.stdout.write("\n  Validating...")
        errors = self._validate(visits_data)
        if errors:
            for err in errors[:20]:
                self.stdout.write(self.style.ERROR(f"  ✗ {err}"))
            if len(errors) > 20:
                self.stdout.write(
                    self.style.ERROR(f"  ... and {len(errors) - 20} more")
                )
            raise CommandError(f"Validation failed with {len(errors)} errors")

        self.stdout.write(self.style.SUCCESS("  Validation passed ✓"))

        # ══════════════════════════════════════════
        # 5. Import or dry-run
        # ══════════════════════════════════════════
        if self.dry_run:
            self._print_summary(
                visits_data, incomplete_data, new_from_incomplete, freq_map
            )
            self.stdout.write(self.style.WARNING("\nDry run complete. No data saved."))
            return

        self.stdout.write("\n[5/5] Importing...")
        self._import(
            visits_data, incomplete_data, new_from_incomplete, freq_map, incomplete_freq
        )

    # ═══════════════════════════════════════════════════════════
    # READ: Overdue file → freq_map
    # ═══════════════════════════════════════════════════════════

    def _read_overdue(self, file_path: str) -> dict:
        """Returns {contract_no: visit_frequency_months}"""
        df = pd.read_excel(file_path, header=None)
        data = df[df.iloc[:, 8].notna() & (df.iloc[:, 8] != "رقم العقد")].copy()

        freq_map = {}
        for _, r in data.iterrows():
            contract_no = self._clean_no(r[8])
            try:
                freq_days = int(float(r[6]))
            except (ValueError, TypeError):
                continue

            freq_map[contract_no] = self._days_to_months(freq_days)

        return freq_map

    # ═══════════════════════════════════════════════════════════
    # READ: Visits file → visits_data
    # ═══════════════════════════════════════════════════════════

    def _read_visits(self, file_path: str) -> list[dict]:
        df = pd.read_excel(file_path, header=None)
        data = df[df.iloc[:, 6].notna() & (df.iloc[:, 6] != "رقم العقد")].copy()

        # Find branch headers
        branch_rows = {}
        for i in range(len(df)):
            if pd.notna(df.iloc[i][6]) and df.iloc[i][6] == "رقم العقد":
                if i > 0 and pd.notna(df.iloc[i - 1][1]):
                    branch_rows[i] = str(df.iloc[i - 1][1]).strip()

        rows = []
        for idx, r in data.iterrows():
            branch = ""
            for header_idx, branch_name in sorted(branch_rows.items()):
                if idx > header_idx:
                    branch = branch_name

            contract_no = self._clean_no(r[6])
            last_visit = self._parse_date(r[2])
            next_visit = self._parse_date(r[1])

            # Infer frequency
            inferred_freq = None
            if last_visit and next_visit:
                diff = (next_visit - last_visit).days
                if diff <= 35:
                    inferred_freq = 1
                elif diff <= 65:
                    inferred_freq = 2
                elif diff <= 95:
                    inferred_freq = 3

            rows.append(
                {
                    "contract_no": contract_no,
                    "last_visit_date": last_visit,
                    "next_visit_date": next_visit,
                    "branch": branch,
                    "inferred_freq": inferred_freq,
                    "freq_months": None,
                }
            )

        return rows

    # ═══════════════════════════════════════════════════════════
    # READ: Incomplete file → incomplete_data
    # ═══════════════════════════════════════════════════════════

    def _read_incomplete(self, file_path: str) -> list[dict]:
        df = pd.read_excel(file_path, header=None)
        data = df[df.iloc[:, 10].notna() & (df.iloc[:, 10] != "رقم العقد")].copy()

        rows = []
        for _, r in data.iterrows():
            contract_no = self._clean_no(r[10])

            try:
                actual_visits = int(float(r[1]))
            except (ValueError, TypeError):
                actual_visits = 0

            try:
                expected_visits = int(float(r[2]))
            except (ValueError, TypeError):
                expected_visits = 0

            try:
                freq_days = int(float(r[4]))
            except (ValueError, TypeError):
                freq_days = 30

            contract_date = self._parse_date(r[6])

            rows.append(
                {
                    "contract_no": contract_no,
                    "actual_visits": actual_visits,
                    "expected_visits": expected_visits,
                    "freq_months": self._days_to_months(freq_days),
                    "contract_date": contract_date,
                }
            )

        return rows

    # ═══════════════════════════════════════════════════════════
    # Merge Frequency
    # ═══════════════════════════════════════════════════════════

    def _merge_frequency(self, visits_data, freq_map, incomplete_freq):
        """
        Priority: overdue (exact) > incomplete > inferred from dates > default(1)
        """
        src = {"overdue": 0, "incomplete": 0, "inferred": 0, "default": 0}

        for row in visits_data:
            cno = row["contract_no"]
            if cno in freq_map:
                row["freq_months"] = freq_map[cno]
                src["overdue"] += 1
            elif cno in incomplete_freq:
                row["freq_months"] = incomplete_freq[cno]
                src["incomplete"] += 1
            elif row["inferred_freq"]:
                row["freq_months"] = row["inferred_freq"]
                src["inferred"] += 1
            else:
                row["freq_months"] = 1
                src["default"] += 1

        self.stdout.write(f"  Frequency sources for visits file:")
        self.stdout.write(f"    From overdue (exact):    {src['overdue']}")
        self.stdout.write(f"    From incomplete:         {src['incomplete']}")
        self.stdout.write(f"    From date inference:     {src['inferred']}")
        self.stdout.write(f"    Default (1 month):       {src['default']}")

    # ═══════════════════════════════════════════════════════════
    # Validation
    # ═══════════════════════════════════════════════════════════

    def _validate(self, visits_data):
        errors = []
        for row in visits_data:
            if not row["contract_no"]:
                errors.append("Missing contract_no")
            if not row["next_visit_date"]:
                errors.append(f"contract {row['contract_no']}: missing next_visit_date")
        return errors

    # ═══════════════════════════════════════════════════════════
    # Import
    # ═══════════════════════════════════════════════════════════

    @transaction.atomic
    def _import(
        self,
        visits_data,
        incomplete_data,
        new_from_incomplete,
        freq_map,
        incomplete_freq,
    ):
        from apps.contracts.models import (
            MaintenanceContract,
            MaintenanceSubscription,
            ScheduleVisit,
        )

        stats = {
            "matched": 0,
            "not_found": 0,
            "completed_visits": 0,
            "pending_visits": 0,
            "freq_updated": 0,
            "incomplete_matched": 0,
            "incomplete_not_found": 0,
            "generated_completed": 0,
            "generated_pending": 0,
        }

        # ── Pre-load subscriptions → contracts ──
        self.stdout.write("  Loading subscriptions...")
        sub_to_contracts = defaultdict(list)
        for sub in MaintenanceSubscription.objects.prefetch_related("contracts"):
            for mc in sub.contracts.all():
                sub_to_contracts[sub.subscription_no].append(mc)

        schedule_visits_to_create = []
        contracts_to_update = []
        updated_mc_ids = set()

        # ══════════════════════════════════════════
        # Part A: Visits file (exact dates)
        # ══════════════════════════════════════════
        self.stdout.write("  Part A: Processing visits file...")

        visits_by_contract = defaultdict(list)
        for row in visits_data:
            visits_by_contract[row["contract_no"]].append(row)

        for contract_no, rows in visits_by_contract.items():
            mc_list = sub_to_contracts.get(contract_no, [])
            if not mc_list:
                stats["not_found"] += 1
                continue

            for i, row in enumerate(rows):
                mc = mc_list[i] if i < len(mc_list) else mc_list[-1]
                stats["matched"] += 1
                visit_number = 1

                # Update frequency
                if (
                    row["freq_months"]
                    and mc.visit_frequency_months != row["freq_months"]
                ):
                    mc.visit_frequency_months = row["freq_months"]
                    if mc.id not in updated_mc_ids:
                        contracts_to_update.append(mc)
                        updated_mc_ids.add(mc.id)
                    stats["freq_updated"] += 1

                # Completed visit
                if row["last_visit_date"]:
                    schedule_visits_to_create.append(
                        ScheduleVisit(
                            maintenance_contract=mc,
                            visit_date=row["last_visit_date"],
                            completion_date=row["last_visit_date"],
                            visit_number=visit_number,
                        )
                    )
                    visit_number += 1
                    stats["completed_visits"] += 1

                # Pending visit
                if row["next_visit_date"]:
                    schedule_visits_to_create.append(
                        ScheduleVisit(
                            maintenance_contract=mc,
                            visit_date=row["next_visit_date"],
                            completion_date=None,
                            visit_number=visit_number,
                        )
                    )
                    stats["pending_visits"] += 1

        # ══════════════════════════════════════════
        # Part B: Incomplete file (generated dates)
        # Only for contracts NOT in visits file
        # ══════════════════════════════════════════
        self.stdout.write("  Part B: Processing incomplete contracts...")

        incomplete_by_no = {r["contract_no"]: r for r in incomplete_data}

        for contract_no in new_from_incomplete:
            row = incomplete_by_no[contract_no]
            mc_list = sub_to_contracts.get(contract_no, [])

            if not mc_list:
                stats["incomplete_not_found"] += 1
                continue

            mc = mc_list[0]
            stats["incomplete_matched"] += 1

            # Update frequency
            if row["freq_months"] and mc.visit_frequency_months != row["freq_months"]:
                mc.visit_frequency_months = row["freq_months"]
                if mc.id not in updated_mc_ids:
                    contracts_to_update.append(mc)
                    updated_mc_ids.add(mc.id)
                stats["freq_updated"] += 1

            # Generate visit dates from start_date + frequency
            start = row["contract_date"] or mc.start_date
            if not start:
                self.stdout.write(
                    self.style.WARNING(
                        f"  ⚠ {contract_no}: no start date, skipping visits"
                    )
                )
                continue

            freq = row["freq_months"]
            actual = row["actual_visits"]
            expected = row["expected_visits"]
            total = max(actual, expected)

            for v in range(1, total + 1):
                visit_date = start + relativedelta(months=freq * (v - 1))
                is_completed = v <= actual

                schedule_visits_to_create.append(
                    ScheduleVisit(
                        maintenance_contract=mc,
                        visit_date=visit_date,
                        completion_date=visit_date if is_completed else None,
                        visit_number=v,
                    )
                )

                if is_completed:
                    stats["generated_completed"] += 1
                else:
                    stats["generated_pending"] += 1

        # ══════════════════════════════════════════
        # Part C: Update frequency for remaining
        # contracts from overdue/incomplete files
        # ══════════════════════════════════════════
        all_freq = {**incomplete_freq, **freq_map}  # overdue overrides incomplete
        for cno, freq in all_freq.items():
            mc_list = sub_to_contracts.get(cno, [])
            for mc in mc_list:
                if mc.id not in updated_mc_ids and mc.visit_frequency_months != freq:
                    mc.visit_frequency_months = freq
                    contracts_to_update.append(mc)
                    updated_mc_ids.add(mc.id)
                    stats["freq_updated"] += 1

        # ══════════════════════════════════════════
        # Bulk save
        # ══════════════════════════════════════════
        self.stdout.write("  Saving to database...")

        if contracts_to_update:
            MaintenanceContract.objects.bulk_update(
                contracts_to_update, ["visit_frequency_months"], batch_size=500
            )

        if schedule_visits_to_create:
            ScheduleVisit.objects.bulk_create(schedule_visits_to_create, batch_size=500)

        # ══════════════════════════════════════════
        # Summary
        # ══════════════════════════════════════════
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=" * 55))
        self.stdout.write(self.style.SUCCESS("  Import completed successfully! ✓"))
        self.stdout.write(self.style.SUCCESS("=" * 55))
        self.stdout.write("")
        self.stdout.write("  Part A — Visits file (exact dates):")
        self.stdout.write(f"    Contracts matched:       {stats['matched']}")
        self.stdout.write(f"    Contracts not found:     {stats['not_found']}")
        self.stdout.write(f"    Completed visits:        {stats['completed_visits']}")
        self.stdout.write(f"    Pending visits:          {stats['pending_visits']}")
        self.stdout.write("")
        self.stdout.write("  Part B — Incomplete file (generated dates):")
        self.stdout.write(f"    Contracts matched:       {stats['incomplete_matched']}")
        self.stdout.write(
            f"    Contracts not found:     {stats['incomplete_not_found']}"
        )
        self.stdout.write(
            f"    Generated completed:     {stats['generated_completed']}"
        )
        self.stdout.write(f"    Generated pending:       {stats['generated_pending']}")
        self.stdout.write("")
        self.stdout.write(f"  Frequency updates:         {stats['freq_updated']}")
        total_sv = (
            stats["completed_visits"]
            + stats["pending_visits"]
            + stats["generated_completed"]
            + stats["generated_pending"]
        )
        self.stdout.write(f"  Total ScheduleVisits:      {total_sv}")

    # ═══════════════════════════════════════════════════════════
    # Dry-run Summary
    # ═══════════════════════════════════════════════════════════

    def _print_summary(
        self, visits_data, incomplete_data, new_from_incomplete, freq_map
    ):
        has_last = sum(1 for r in visits_data if r["last_visit_date"])
        has_next = sum(1 for r in visits_data if r["next_visit_date"])

        gen_completed = 0
        gen_pending = 0
        for r in incomplete_data:
            if r["contract_no"] in new_from_incomplete:
                gen_completed += r["actual_visits"]
                gen_pending += max(0, r["expected_visits"] - r["actual_visits"])

        freq_1 = sum(1 for r in visits_data if r["freq_months"] == 1)
        freq_2 = sum(1 for r in visits_data if r["freq_months"] == 2)
        freq_3 = sum(1 for r in visits_data if r["freq_months"] == 3)

        self.stdout.write("")
        self.stdout.write("=" * 55)
        self.stdout.write("  IMPORT SUMMARY (dry run)")
        self.stdout.write("=" * 55)
        self.stdout.write("")
        self.stdout.write("  Part A — Visits file (exact dates):")
        self.stdout.write(f"    Total rows:              {len(visits_data)}")
        self.stdout.write(
            f"    Unique contracts:        {len(set(r['contract_no'] for r in visits_data))}"
        )
        self.stdout.write(f"    With last visit:         {has_last}")
        self.stdout.write(f"    With next visit:         {has_next}")
        self.stdout.write(f"    No last visit:           {len(visits_data) - has_last}")
        self.stdout.write(f"    → Completed SVs:         {has_last}")
        self.stdout.write(f"    → Pending SVs:           {has_next}")
        self.stdout.write("")
        self.stdout.write("  Part B — Incomplete file (generated dates):")
        self.stdout.write(f"    Total in file:           {len(incomplete_data)}")
        self.stdout.write(f"    New (not in visits):     {len(new_from_incomplete)}")
        self.stdout.write(f"    → Generated completed:   {gen_completed}")
        self.stdout.write(f"    → Generated pending:     {gen_pending}")
        self.stdout.write("")
        self.stdout.write("  Frequency distribution (visits file):")
        self.stdout.write(f"    Every 1 month:           {freq_1}")
        self.stdout.write(f"    Every 2 months:          {freq_2}")
        self.stdout.write(f"    Every 3 months:          {freq_3}")
        self.stdout.write("")
        self.stdout.write(f"  Frequency from overdue:    {len(freq_map)}")
        self.stdout.write("")
        total = has_last + has_next + gen_completed + gen_pending
        self.stdout.write(f"  TOTAL ScheduleVisits:      {total}")

    # ═══════════════════════════════════════════════════════════
    # Helpers
    # ═══════════════════════════════════════════════════════════

    def _clean_no(self, val) -> str:
        s = str(val).strip()
        if s.endswith(".0"):
            s = s[:-2]
        return s

    def _days_to_months(self, days: int) -> int:
        if days <= 30:
            return 1
        elif days <= 60:
            return 2
        return 3

    def _parse_date(self, val):
        if pd.isna(val) or val is None:
            return None
        if isinstance(val, str):
            val = val.strip()
            if val in ("لا يوجد", ""):
                return None
            try:
                return pd.to_datetime(val).date()
            except Exception:
                return None
        if isinstance(val, datetime):
            return val.date()
        try:
            return pd.to_datetime(val).date()
        except Exception:
            return None
