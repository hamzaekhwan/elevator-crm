"""
Management Command: import_visits_final
========================================
استيراد زيارات الصيانة من مصادر متعددة:
  1. schedule_visit.xlsx → التردد الدقيق من فرق التواريخ (2,349 عقد) ← الأعلى أولوية
  2. overdue_clients.xlsx → التردد الدقيق (605 عقد)
  3. tech-visit/*.xlsx → الزيارات المكتملة (3,731 عقد)
  4. حساب التردد للعقود الناقصة من فترات الزيارات الفعلية

كل ملف إكسل يُنسب لفني بناءً على اسم الملف:
  - tech-1.xlsx → فني 1 (tech1@example.com)
  - tech-2.xlsx → فني 2 (tech2@example.com)
  - tech-3.xlsx → فني 3 (tech3@example.com)
  - tech-4.xlsx → فني 4 (tech4@example.com)
  - tech-5.xlsx → فني 5 (tech5@example.com)

الاستخدام:
    python manage.py import_visits_final /path/to/schedule.xlsx /path/to/overdue.xlsx /path/to/tech-visit/
    python manage.py import_visits_final /path/to/schedule.xlsx /path/to/overdue.xlsx /path/to/tech-visit/ --dry-run
"""

from datetime import timedelta

import logging
import os
from collections import defaultdict
from datetime import date

import pandas as pd
from dateutil.relativedelta import relativedelta
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
import math

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════
# Mapping: actual file name (without .xlsx) → technician email
# ═══════════════════════════════════════════════════════════
FILE_TO_EMAIL = {
    "tech-1": "tech1@example.com",  # فني 1
    "tech-2": "tech2@example.com",  # فني 2
    "tech-3": "tech3@example.com",  # فني 3
    "tech-4": "tech4@example.com",  # فني 4
    "tech-5": "tech5@example.com",  # فني 5
}


class Command(BaseCommand):
    help = (
        "Import schedule visits from schedule file, overdue file and technician files"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "schedule_file",
            type=str,
            help="Path to schedule_visit.xlsx (highest priority frequency data)",
        )
        parser.add_argument(
            "overdue_file",
            type=str,
            help="Path to overdue_clients.xlsx (for frequency data)",
        )
        parser.add_argument(
            "tech_dir",
            type=str,
            help="Directory containing technician Excel files",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate and show summary without saving",
        )
        parser.add_argument(
            "--fallback-technician-id",
            type=int,
            default=None,
            help="Fallback Maintenance user ID for unmatched files (optional)",
        )

    def handle(self, *args, **options):
        self.dry_run = options["dry_run"]
        self.fallback_technician_id = options.get("fallback_technician_id")
        schedule_file = options["schedule_file"]
        overdue_file = options["overdue_file"]
        tech_dir = options["tech_dir"]

        # Validate paths
        if not os.path.isfile(schedule_file):
            raise CommandError(f"File not found: {schedule_file}")
        if not os.path.isfile(overdue_file):
            raise CommandError(f"File not found: {overdue_file}")
        if not os.path.isdir(tech_dir):
            raise CommandError(f"Directory not found: {tech_dir}")

        if self.dry_run:
            self.stdout.write(self.style.WARNING("=== DRY RUN MODE ===\n"))

        # ══════════════════════════════════════════
        # 0. Load technician users from DB
        # ══════════════════════════════════════════
        self.stdout.write("[0/7] Loading technician users...")
        self.technician_map = self._load_technicians()
        self.stdout.write(f"  → {len(self.technician_map)} technicians loaded")

        # Verify files in directory match our mapping
        self._verify_files(tech_dir)

        # ══════════════════════════════════════════
        # 1. Read frequency from schedule_visit file (HIGHEST PRIORITY)
        # ══════════════════════════════════════════
        self.stdout.write("\n[1/7] Reading frequency from schedule_visit file...")
        schedule_freq_map = self._read_schedule_frequency(schedule_file)
        self.stdout.write(f"  → {len(schedule_freq_map)} contracts with frequency")

        # ══════════════════════════════════════════
        # 2. Read frequency from overdue file
        # ══════════════════════════════════════════
        self.stdout.write("\n[2/7] Reading frequency from overdue file...")
        overdue_freq_map = self._read_frequency(overdue_file)
        self.stdout.write(f"  → {len(overdue_freq_map)} contracts with frequency")

        # ══════════════════════════════════════════
        # 3. Read ALL visits from technician files
        # ══════════════════════════════════════════
        self.stdout.write("\n[3/7] Reading visits from technician files...")
        all_visits = self._read_tech_files(tech_dir)
        regular_count = sum(1 for v in all_visits if v["is_regular"])
        emergency_count = len(all_visits) - regular_count
        self.stdout.write(f"  → {len(all_visits)} total visits")
        self.stdout.write(f"    Regular (دورية):   {regular_count}")
        self.stdout.write(f"    Emergency (أعطال): {emergency_count}")

        # ══════════════════════════════════════════
        # 4. Group by (contract, elevator)
        # ══════════════════════════════════════════
        self.stdout.write("\n[4/7] Grouping visits by contract + elevator...")
        by_contract_elevator = self._group_all_visits(all_visits)
        self.stdout.write(
            f"  → {len(by_contract_elevator)} unique (contract, elevator) pairs"
        )

        # ══════════════════════════════════════════
        # 5. Build contracts_info with frequency
        # ══════════════════════════════════════════
        self.stdout.write("\n[5/7] Assigning frequency to contracts...")
        contracts_info = self._build_contracts_info(
            by_contract_elevator, schedule_freq_map, overdue_freq_map
        )
        self._print_frequency_stats(contracts_info)

        # ══════════════════════════════════════════
        # 6. Dry run or import
        # ══════════════════════════════════════════
        if self.dry_run:
            self._print_dry_run_summary(contracts_info)
            self.stdout.write(self.style.WARNING("\nDry run complete. No data saved."))
            return

        self.stdout.write("\n[6/7] Importing to database...")
        self._import(contracts_info)

    # ═══════════════════════════════════════════════════════════
    # LOAD: Technician users
    # ═══════════════════════════════════════════════════════════

    def _load_technicians(self) -> dict:
        """
        Load technician users from DB.
        Returns: {file_key: Maintenance instance}
        """
        from apps.authentication.models import Maintenance

        technician_map = {}

        for file_key, email in FILE_TO_EMAIL.items():
            try:
                user = Maintenance.objects.get(email=email)
                technician_map[file_key] = user
                self.stdout.write(
                    f"  ✅ {file_key}.xlsx → {user.full_name} (ID: {user.id})"
                )
            except Maintenance.DoesNotExist:
                self.stdout.write(
                    self.style.WARNING(f"  ⚠ {file_key}.xlsx → {email} NOT FOUND!")
                )

        # Load fallback if provided
        if self.fallback_technician_id:
            try:
                fallback = Maintenance.objects.get(id=self.fallback_technician_id)
                self.fallback_technician = fallback
                self.stdout.write(
                    f"  🔄 Fallback: {fallback.full_name} (ID: {fallback.id})"
                )
            except Maintenance.DoesNotExist:
                self.stdout.write(
                    self.style.WARNING(
                        f"  ⚠ Fallback ID {self.fallback_technician_id} not found"
                    )
                )
                self.fallback_technician = None
        else:
            self.fallback_technician = None

        return technician_map

    def _verify_files(self, tech_dir: str):
        """Verify all xlsx files in directory have a matching technician"""
        self.stdout.write("\n  Verifying files in directory:")
        for fname in sorted(os.listdir(tech_dir)):
            if not fname.endswith(".xlsx"):
                continue
            file_key = fname.replace(".xlsx", "").strip().lower()
            if file_key in self.technician_map:
                self.stdout.write(
                    f"    ✅ {fname} → {self.technician_map[file_key].full_name}"
                )
            elif file_key in FILE_TO_EMAIL:
                self.stdout.write(
                    self.style.WARNING(f"    ⚠ {fname} → mapped but user not in DB")
                )
            else:
                self.stdout.write(
                    self.style.WARNING(f"    ❌ {fname} → NO MAPPING FOUND")
                )

    def _get_technician_for_file(self, file_key: str):
        """Get technician for a file key, with fallback"""
        tech = self.technician_map.get(file_key)
        if tech:
            return tech
        if self.fallback_technician:
            return self.fallback_technician
        return None

    # ═══════════════════════════════════════════════════════════
    # READ: Frequency from schedule_visit file (HIGHEST PRIORITY)
    # ═══════════════════════════════════════════════════════════

    def _read_schedule_frequency(self, file_path: str) -> dict:
        """
        Read frequency data from schedule_visit.xlsx.
        Calculates frequency from the gap between last_visit and next_visit dates.
        Returns: {contract_no: freq_months}
        """
        df = pd.read_excel(file_path, header=None)
        freq_map = {}

        for _, row in df.iterrows():
            # Skip non-data rows (headers, district labels, empty rows)
            if pd.isna(row[1]) or pd.isna(row[2]) or pd.isna(row[6]):
                continue

            # Skip header rows
            if "تاريخ" in str(row[1]):
                continue

            contract_no = self._clean_contract_no(row[6])

            try:
                next_visit = pd.to_datetime(row[1])
                last_visit = pd.to_datetime(row[2])
            except Exception:
                continue

            gap_days = (next_visit - last_visit).days

            if gap_days <= 0:
                continue

            # Convert days to months
            if gap_days <= 45:
                freq_months = 1
            elif gap_days <= 75:
                freq_months = 2
            else:
                freq_months = 3

            # If duplicate contract, keep first occurrence (they're consistent)
            if contract_no not in freq_map:
                freq_map[contract_no] = freq_months

        return freq_map

    # ═══════════════════════════════════════════════════════════
    # READ: Frequency from overdue file
    # ═══════════════════════════════════════════════════════════

    def _read_frequency(self, file_path: str) -> dict:
        """Read frequency data from overdue_clients.xlsx"""
        df = pd.read_excel(file_path, header=None)
        freq_map = {}

        for _, row in df.iterrows():
            contract_no = row[8]  # رقم العقد
            freq_days = row[6]  # زيارة كل - يوم

            if pd.isna(contract_no) or contract_no == "رقم العقد":
                continue

            contract_no = self._clean_contract_no(contract_no)

            try:
                freq_days = int(float(freq_days))
                if freq_days <= 45:
                    freq_months = 1
                elif freq_days <= 75:
                    freq_months = 2
                else:
                    freq_months = 3
                freq_map[contract_no] = freq_months
            except (ValueError, TypeError):
                continue

        return freq_map

    # ═══════════════════════════════════════════════════════════
    # READ: Visits from technician files
    # ═══════════════════════════════════════════════════════════

    def _read_tech_files(self, tech_dir: str) -> list[dict]:
        """Read all visits from technician Excel files, with technician assignment"""
        all_visits = []

        for fname in sorted(os.listdir(tech_dir)):
            if not fname.endswith(".xlsx"):
                continue

            file_key = fname.replace(".xlsx", "").strip().lower()
            file_path = os.path.join(tech_dir, fname)

            # Get technician for this file
            technician = self._get_technician_for_file(file_key)
            tech_label = (
                f"{technician.full_name} (ID:{technician.id})"
                if technician
                else "⚠ NO MATCH"
            )

            self.stdout.write(f"  Reading {fname} → {tech_label}")

            if not technician:
                self.stdout.write(
                    self.style.WARNING(
                        f"    ⚠ Skipping {fname} — no matching technician"
                    )
                )
                continue

            try:
                df = pd.read_excel(file_path, header=None)
            except Exception as e:
                self.stdout.write(self.style.WARNING(f"    ⚠ Error: {e}"))
                continue

            # Find header row
            header_row = None
            for i, row in df.iterrows():
                if "رقم العقد" in str(row.values):
                    header_row = i
                    break

            if header_row is None:
                self.stdout.write(self.style.WARNING("    ⚠ Header not found"))
                continue

            # Read data rows
            data = df.iloc[header_row + 1 :]
            file_visits = 0

            for _, row in data.iterrows():
                contract_no = row[20]  # رقم العقد
                elevator_no = row[18]  # المتسلسل
                visit_date = row[11]  # التاريخ
                visit_type = row[8]  # سبب الزيارة

                if pd.isna(contract_no) or pd.isna(visit_date):
                    continue

                contract_no = self._clean_contract_no(contract_no)
                elevator_no = self._parse_elevator_no(elevator_no)
                parsed_date = self._parse_date(visit_date)

                if not parsed_date:
                    continue

                is_regular = (
                    "دورية" in str(visit_type) if pd.notna(visit_type) else False
                )

                all_visits.append(
                    {
                        "tech": file_key,
                        "technician": technician,
                        "contract_no": contract_no,
                        "elevator_no": elevator_no,
                        "date": parsed_date,
                        "is_regular": is_regular,
                    }
                )
                file_visits += 1

            self.stdout.write(f"    → {file_visits} visits")

        return all_visits

    # ═══════════════════════════════════════════════════════════
    # GROUP: ALL Visits by (contract, elevator)
    # ═══════════════════════════════════════════════════════════

    def _group_all_visits(self, all_visits: list) -> dict:
        """Group ALL visits by (contract_no, elevator_no), sorted by date"""
        by_contract_elevator = defaultdict(lambda: {"regular": [], "emergency": []})

        for v in all_visits:
            key = (v["contract_no"], v["elevator_no"])
            if v["is_regular"]:
                by_contract_elevator[key]["regular"].append(v)
            else:
                by_contract_elevator[key]["emergency"].append(v)

        # Sort by date
        for key in by_contract_elevator:
            by_contract_elevator[key]["regular"].sort(key=lambda x: x["date"])
            by_contract_elevator[key]["emergency"].sort(key=lambda x: x["date"])

        return dict(by_contract_elevator)

    # ═══════════════════════════════════════════════════════════
    # BUILD: Contracts info with frequency (4-level priority)
    # ═══════════════════════════════════════════════════════════

    def _build_contracts_info(
        self,
        by_contract_elevator: dict,
        schedule_freq_map: dict,
        overdue_freq_map: dict,
    ) -> dict:
        """
        Build contracts_info with frequency from multiple sources.
        Priority:
          1. schedule_visit.xlsx  (most accurate — exact date gaps)
          2. overdue_clients.xlsx (explicit frequency in days)
          3. Calculated from regular visit patterns
          4. Default = 1 month
        """
        contracts_info = {}

        for key, visits_dict in by_contract_elevator.items():
            contract_no, elevator_no = key
            regular_visits = visits_dict["regular"]
            emergency_visits = visits_dict["emergency"]

            # Priority 1: Frequency from schedule_visit file (HIGHEST)
            if contract_no in schedule_freq_map:
                freq = schedule_freq_map[contract_no]
                freq_source = "schedule_visit"
            # Priority 2: Frequency from overdue file
            elif contract_no in overdue_freq_map:
                freq = overdue_freq_map[contract_no]
                freq_source = "overdue_file"
            else:
                # Priority 3: Calculate from regular visit patterns
                freq = self._calc_frequency(regular_visits)
                if freq:
                    freq_source = "calculated"
                else:
                    # Priority 4: Default
                    freq = 1
                    freq_source = "default"

            last_regular_visit = regular_visits[-1]["date"] if regular_visits else None

            contracts_info[key] = {
                "contract_no": contract_no,
                "elevator_no": elevator_no,
                "freq": freq,
                "freq_source": freq_source,
                "regular_visits": regular_visits,
                "emergency_visits": emergency_visits,
                "regular_count": len(regular_visits),
                "emergency_count": len(emergency_visits),
                "last_regular_visit": last_regular_visit,
            }

        return contracts_info

    def _calc_frequency(self, visits: list) -> int | None:
        """Calculate frequency from visit gaps"""
        if len(visits) < 2:
            return None

        gaps = []
        for i in range(1, len(visits)):
            gap_days = (visits[i]["date"] - visits[i - 1]["date"]).days
            if 15 <= gap_days <= 120:
                gaps.append(gap_days)

        if not gaps:
            return None

        avg_days = sum(gaps) / len(gaps)

        if avg_days <= 45:
            return 1
        elif avg_days <= 75:
            return 2
        return 3

    def _print_frequency_stats(self, contracts_info: dict):
        """Print frequency statistics"""
        freq_dist = defaultdict(int)
        source_dist = defaultdict(int)
        elevator_dist = defaultdict(int)
        tech_dist = defaultdict(lambda: {"regular": 0, "emergency": 0})
        total_regular = 0
        total_emergency = 0

        for info in contracts_info.values():
            freq_dist[info["freq"]] += 1
            source_dist[info["freq_source"]] += 1
            elevator_dist[info["elevator_no"]] += 1
            total_regular += info["regular_count"]
            total_emergency += info["emergency_count"]

            for v in info["regular_visits"]:
                tech_dist[v["tech"]]["regular"] += 1
            for v in info["emergency_visits"]:
                tech_dist[v["tech"]]["emergency"] += 1

        self.stdout.write("  Frequency distribution:")
        self.stdout.write(f"    1 month:  {freq_dist[1]}")
        self.stdout.write(f"    2 months: {freq_dist[2]}")
        self.stdout.write(f"    3 months: {freq_dist[3]}")
        self.stdout.write("  Frequency source:")
        self.stdout.write(f"    From schedule_visit: {source_dist['schedule_visit']}")
        self.stdout.write(f"    From overdue file:   {source_dist['overdue_file']}")
        self.stdout.write(f"    Calculated:          {source_dist['calculated']}")
        self.stdout.write(f"    Default:             {source_dist['default']}")
        self.stdout.write("  Visit types:")
        self.stdout.write(f"    Regular (دورية):   {total_regular}")
        self.stdout.write(f"    Emergency (أعطال): {total_emergency}")

        self.stdout.write("  Per-technician visits:")
        for tech_key in sorted(tech_dist.keys()):
            counts = tech_dist[tech_key]
            tech = self.technician_map.get(tech_key)
            name = tech.full_name if tech else tech_key
            total = counts["regular"] + counts["emergency"]
            self.stdout.write(
                f"    {name:<12} ({tech_key}.xlsx): {counts['regular']:>5} regular, {counts['emergency']:>5} emergency = {total:>5} total"
            )

    # ═══════════════════════════════════════════════════════════
    # IMPORT: To database
    # ═══════════════════════════════════════════════════════════

    @transaction.atomic
    def _import(self, contracts_info: dict):
        from apps.authentication.models import Maintenance
        from apps.contracts.models import (
            MaintenanceContract,
            MaintenanceSubscription,
            MaintenanceVisit,
            MaintenanceVisitType,
            ScheduleVisit,
        )

        stats = {
            "matched": 0,
            "not_found": 0,
            "schedule_deleted": 0,
            "maintenance_deleted": 0,
            "schedule_completed": 0,
            "schedule_pending": 0,
            "maintenance_regular": 0,
            "maintenance_emergency": 0,
            "freq_updated": 0,
            "per_tech": defaultdict(lambda: {"schedule": 0, "maintenance": 0}),
        }

        # Load subscriptions → contracts
        self.stdout.write("  Loading subscriptions...")
        sub_to_contracts = defaultdict(list)
        sub_to_client = {}

        for sub in MaintenanceSubscription.objects.select_related("client").iterator():
            sub_to_client[sub.id] = sub.client
            sub_to_contracts[sub.subscription_no] = []

        for mc in (
            MaintenanceContract.objects.filter(subscription__isnull=False)
            .select_related("subscription", "contract__client")
            .order_by("subscription_id", "id")
            .iterator()
        ):
            sub_to_contracts[mc.subscription.subscription_no].append(mc)

        self.stdout.write(f"  → Loaded {len(sub_to_contracts)} subscriptions")

        schedule_visits_to_create = []
        maintenance_visits_to_create = []
        contracts_to_update = []
        contracts_to_delete_visits = set()
        updated_mc_ids = set()

        self.stdout.write("  Processing contracts...")

        for key, info in contracts_info.items():
            contract_no = info["contract_no"]
            elevator_no = info["elevator_no"]

            mc_list = sub_to_contracts.get(contract_no, [])
            if not mc_list:
                stats["not_found"] += 1
                continue

            mc_index = elevator_no - 1
            mc = mc_list[mc_index] if mc_index < len(mc_list) else mc_list[-1]

            stats["matched"] += 1
            contracts_to_delete_visits.add(mc.id)

            # Get client
            client = None
            if mc.subscription:
                client = sub_to_client.get(mc.subscription_id)
            if not client and mc.contract:
                client = mc.contract.client

            if not client:
                self.stdout.write(
                    self.style.WARNING(
                        f"  ⚠ No client for {contract_no}, skipping MaintenanceVisit"
                    )
                )

            # Update frequency
            if (
                mc.id not in updated_mc_ids
                and mc.visit_frequency_months != info["freq"]
            ):
                mc.visit_frequency_months = info["freq"]
                contracts_to_update.append(mc)
                updated_mc_ids.add(mc.id)
                stats["freq_updated"] += 1

            # ── ScheduleVisit for REGULAR visits (completed) ──
            for i, visit in enumerate(info["regular_visits"], start=1):
                technician = visit["technician"]

                sv = ScheduleVisit(
                    maintenance_contract=mc,
                    visit_date=visit["date"],
                    completion_date=visit["date"],
                    visit_number=i,
                    maintenance=technician,
                )
                schedule_visits_to_create.append(sv)
                stats["schedule_completed"] += 1
                stats["per_tech"][visit["tech"]]["schedule"] += 1

                if client:
                    maintenance_visits_to_create.append(
                        {
                            "mc": mc,
                            "client": client,
                            "technician": technician,
                            "visit_date": visit["date"],
                            "visit_type": MaintenanceVisitType.REGULAR,
                            "tech_key": visit["tech"],
                        }
                    )
                    stats["maintenance_regular"] += 1
                    stats["per_tech"][visit["tech"]]["maintenance"] += 1

            # ── ScheduleVisit for PENDING visits ──
            if (
                mc.is_active
                and mc.end_date
                and mc.start_date
                and info["last_regular_visit"]
            ):
                freq_days = info["freq"] * 30
                completed = len(info["regular_visits"])
                next_number = completed + 1

                # كم زيارة لازم تكون بالفترة الحالية
                total_days = (mc.end_date - mc.start_date).days
                total_for_period = max(total_days // freq_days, 1)

                # كم زيارة فعلياً ضمن الفترة الحالية
                completed_in_period = sum(
                    1 for v in info["regular_visits"] if v["date"] >= mc.start_date
                )

                remaining = max(0, total_for_period - completed_in_period)

                next_date = info["last_regular_visit"] + timedelta(days=freq_days)
                for _ in range(remaining):
                    schedule_visits_to_create.append(
                        ScheduleVisit(
                            maintenance_contract=mc,
                            visit_date=next_date,
                            completion_date=None,
                            visit_number=next_number,
                            maintenance=None,
                        )
                    )
                    stats["schedule_pending"] += 1
                    next_date += timedelta(days=freq_days)
                    next_number += 1

            # ── MaintenanceVisit for EMERGENCY visits ──
            if client:
                for visit in info["emergency_visits"]:
                    technician = visit["technician"]

                    maintenance_visits_to_create.append(
                        {
                            "mc": mc,
                            "client": client,
                            "technician": technician,
                            "visit_date": visit["date"],
                            "visit_type": MaintenanceVisitType.EMERGENCY,
                            "tech_key": visit["tech"],
                        }
                    )
                    stats["maintenance_emergency"] += 1
                    stats["per_tech"][visit["tech"]]["maintenance"] += 1

        # ══════════════════════════════════════════
        # Delete existing visits
        # ══════════════════════════════════════════
        self.stdout.write("  Deleting existing visits...")
        contract_ids = list(contracts_to_delete_visits)
        batch_size = 500

        for i in range(0, len(contract_ids), batch_size):
            batch = contract_ids[i : i + batch_size]
            count = ScheduleVisit.objects.filter(
                maintenance_contract_id__in=batch
            ).delete()[0]
            stats["schedule_deleted"] += count
            count = MaintenanceVisit.objects.filter(
                maintenance_contract_id__in=batch
            ).delete()[0]
            stats["maintenance_deleted"] += count

        # ══════════════════════════════════════════
        # Bulk save
        # ══════════════════════════════════════════
        self.stdout.write("  Saving to database...")

        if contracts_to_update:
            MaintenanceContract.objects.bulk_update(
                contracts_to_update, ["visit_frequency_months"], batch_size=500
            )

        if schedule_visits_to_create:
            ScheduleVisit.objects.bulk_create(
                schedule_visits_to_create, batch_size=1000
            )

        self.stdout.write("  Creating MaintenanceVisits...")
        mv_objects = []
        for mv_data in maintenance_visits_to_create:
            visit_type_ar = "دورية" if mv_data["visit_type"] == "regular" else "طوارئ"
            mv_objects.append(
                MaintenanceVisit(
                    maintenance_contract=mv_data["mc"],
                    client=mv_data["client"],
                    maintenance=mv_data["technician"],
                    visit_type=mv_data["visit_type"],
                    visit_date=mv_data["visit_date"],
                    items=[],
                    note=f"تم استيراده من النظام القديم | نوع: {visit_type_ar}",
                )
            )

        for i in range(0, len(mv_objects), 1000):
            batch = mv_objects[i : i + 1000]
            MaintenanceVisit.objects.bulk_create(batch, batch_size=1000)

        self._print_import_summary(stats)

    def _print_import_summary(self, stats: dict):
        """Print import summary"""
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=" * 60))
        self.stdout.write(self.style.SUCCESS("  IMPORT COMPLETED SUCCESSFULLY ✓"))
        self.stdout.write(self.style.SUCCESS("=" * 60))
        self.stdout.write("")
        self.stdout.write("  Contracts:")
        self.stdout.write(f"    Matched:           {stats['matched']}")
        self.stdout.write(f"    Not found:         {stats['not_found']}")
        self.stdout.write(f"    Frequency updated: {stats['freq_updated']}")
        self.stdout.write("")
        self.stdout.write("  Deleted (old):")
        self.stdout.write(f"    ScheduleVisit:     {stats['schedule_deleted']}")
        self.stdout.write(f"    MaintenanceVisit:  {stats['maintenance_deleted']}")
        self.stdout.write("")
        self.stdout.write("  ScheduleVisit created:")
        self.stdout.write(f"    Completed (دورية): {stats['schedule_completed']}")
        self.stdout.write(f"    Pending (معلقة):   {stats['schedule_pending']}")
        self.stdout.write(
            f"    Total:             {stats['schedule_completed'] + stats['schedule_pending']}"
        )
        self.stdout.write("")
        self.stdout.write("  MaintenanceVisit created:")
        self.stdout.write(f"    Regular (دورية):   {stats['maintenance_regular']}")
        self.stdout.write(f"    Emergency (أعطال): {stats['maintenance_emergency']}")
        self.stdout.write(
            f"    Total:             {stats['maintenance_regular'] + stats['maintenance_emergency']}"
        )

        # Per-technician breakdown
        self.stdout.write("")
        self.stdout.write("  Per-technician breakdown:")
        self.stdout.write(
            f"    {'Name':<12} {'File':<18} {'Schedule':>10} {'Maintenance':>13}"
        )
        self.stdout.write(f"    {'─' * 12} {'─' * 18} {'─' * 10} {'─' * 13}")
        for tech_key in sorted(stats["per_tech"].keys()):
            counts = stats["per_tech"][tech_key]
            tech = self.technician_map.get(tech_key)
            name = tech.full_name if tech else tech_key
            self.stdout.write(
                f"    {name:<12} {tech_key + '.xlsx':<18} {counts['schedule']:>10} {counts['maintenance']:>13}"
            )

    # ═══════════════════════════════════════════════════════════
    # DRY RUN: Summary
    # ═══════════════════════════════════════════════════════════

    def _print_dry_run_summary(self, contracts_info: dict):
        """Print dry run summary"""
        from apps.contracts.models import MaintenanceContract, MaintenanceSubscription

        sub_to_contracts = defaultdict(list)

        for mc in (
            MaintenanceContract.objects.filter(subscription__isnull=False)
            .select_related("subscription")
            .order_by("subscription_id", "id")
            .iterator()
        ):
            sub_to_contracts[mc.subscription.subscription_no].append(mc)

        matched = 0
        not_found = 0
        not_found_contracts = set()
        total_schedule_completed = 0
        total_schedule_pending = 0
        total_maintenance_regular = 0
        total_maintenance_emergency = 0
        tech_dist = defaultdict(lambda: {"regular": 0, "emergency": 0})

        for key, info in contracts_info.items():
            contract_no = info["contract_no"]
            elevator_no = info["elevator_no"]

            mc_list = sub_to_contracts.get(contract_no, [])
            if not mc_list:
                not_found += 1
                not_found_contracts.add(contract_no)
                continue

            mc_index = elevator_no - 1
            mc = mc_list[mc_index] if mc_index < len(mc_list) else mc_list[-1]

            matched += 1
            total_schedule_completed += info["regular_count"]
            total_maintenance_regular += info["regular_count"]
            total_maintenance_emergency += info["emergency_count"]

            for v in info["regular_visits"]:
                tech_dist[v["tech"]]["regular"] += 1
            for v in info["emergency_visits"]:
                tech_dist[v["tech"]]["emergency"] += 1

            if mc.is_active and mc.end_date and info["last_regular_visit"]:
                freq_days = info["freq"] * 30
                total_days = (mc.end_date - mc.start_date).days
                total_for_period = max(total_days // freq_days, 1)
                completed_in_period = sum(
                    1 for v in info["regular_visits"] if v["date"] >= mc.start_date
                )
                remaining = max(0, total_for_period - completed_in_period)
                total_schedule_pending += remaining
        if not_found_contracts:
            self.stdout.write("")
            self.stdout.write(
                self.style.WARNING(
                    f"  ⚠ {len(not_found_contracts)} unique contracts not found:"
                )
            )
            for cno in sorted(not_found_contracts)[:50]:
                self.stdout.write(self.style.WARNING(f"    - {cno}"))
            if len(not_found_contracts) > 50:
                self.stdout.write(
                    self.style.WARNING(
                        f"    ... and {len(not_found_contracts) - 50} more"
                    )
                )

        self.stdout.write("")
        self.stdout.write("=" * 60)
        self.stdout.write("  DRY RUN SUMMARY")
        self.stdout.write("=" * 60)
        self.stdout.write("")
        self.stdout.write("  Contracts:")
        self.stdout.write(f"    In tech files:     {len(contracts_info)}")
        self.stdout.write(f"    Will match:        {matched}")
        self.stdout.write(f"    Not found:         {not_found}")
        self.stdout.write("")
        self.stdout.write("  ScheduleVisit to create:")
        self.stdout.write(f"    Completed (دورية): {total_schedule_completed}")
        self.stdout.write(f"    Pending (معلقة):   {total_schedule_pending}")
        self.stdout.write(
            f"    Total:             {total_schedule_completed + total_schedule_pending}"
        )
        self.stdout.write("")
        self.stdout.write("  MaintenanceVisit to create:")
        self.stdout.write(f"    Regular (دورية):   {total_maintenance_regular}")
        self.stdout.write(f"    Emergency (أعطال): {total_maintenance_emergency}")
        self.stdout.write(
            f"    Total:             {total_maintenance_regular + total_maintenance_emergency}"
        )

        self.stdout.write("")
        self.stdout.write("  Per-technician breakdown:")
        for tech_key in sorted(tech_dist.keys()):
            counts = tech_dist[tech_key]
            tech = self.technician_map.get(tech_key)
            name = tech.full_name if tech else tech_key
            total = counts["regular"] + counts["emergency"]
            self.stdout.write(
                f"    {name:<12} ({tech_key}.xlsx): {counts['regular']:>5} regular, {counts['emergency']:>5} emergency = {total:>5} total"
            )

    # ═══════════════════════════════════════════════════════════
    # HELPERS
    # ═══════════════════════════════════════════════════════════

    def _clean_contract_no(self, val) -> str:
        """Clean contract number"""
        s = str(val).strip()
        if s.endswith(".0"):
            s = s[:-2]
        return s

    def _parse_elevator_no(self, val) -> int:
        """Parse elevator number, default to 1"""
        try:
            return int(float(val)) if pd.notna(val) else 1
        except (ValueError, TypeError):
            return 1

    def _parse_date(self, val) -> date | None:
        """Parse date from various formats"""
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

        if hasattr(val, "date"):
            return val.date()

        try:
            return pd.to_datetime(val).date()
        except Exception:
            return None
