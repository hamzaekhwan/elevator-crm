"""
Management Command: import_maintenance_data
============================================
استيراد بيانات عقود الصيانة القديمة من ملف Excel
مع دعم التردد الدقيق من ملف schedule_visit.xlsx
"""

import logging
import re
from datetime import datetime
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

DEFAULT_SALES_REP_ID = 2

RIYADH_NEIGHBORHOODS = {
    "شمال الرياض": [
        "حطين",
        "الازدهار",
        "الأمانة",
        "التخصصي",
        "الخزامة",
        "الربيع",
        "الصحافة",
        "العقيق",
        "الغدير",
        "الملقا",
        "النخيل",
        "المصيف",
        "الصفرة",
        "الياسمين",
        "تلال الرياض",
        "تلال موسى",
        "النزهة",
        "الندى",
        "التعاون",
        "النفل",
        "المروج",
        "الخليج",
        "المرسلات",
        "العليا",
        "المونسية",
        "مخرج 2",
        "الثمامة",
        "مخرج 6",
        "الراحة",
        "مخرج 7",
        "مخرج 4",
        "الدرعية",
        "حي القيروان",
        "العارض",
        "المحمدية",
        "القيروان",
        "الوادي",
        "العمارية",
        "بنبان",
        "صلبوغ",
        "النرجس",
    ],
    "شرق الرياض": [
        "حي الملك سلمان",
        "اشبيليا",
        "الشهداء",
        "اليرموك",
        "الأندلس",
        "القدس",
        "الحمراء",
        "الفلاح",
        "المعيزلة",
        "الريان",
        "قرطبة",
        "غرناطة",
        "الفيحاء",
        "مخرج 10",
        "مخرج 24",
        "حزام",
        "مخرج 15",
        "الروضة",
        "مخرج 12",
        "الواحة",
        "النسيم",
        "مخرج 11",
        "مخرج 8",
        "مخرج 14",
        "مخرج 9",
        "مخرج 13",
        "مخرج 17",
        "الربوة",
        "النظيم",
        "مخرج 16",
        "حي الملك فيصل",
        "الجزيرة",
        "النهضة",
        "الروابي",
        "المغرزات",
        "الرمال",
        "المنار",
        "حي الملك عبدالله",
        "السعادة",
        "القادسية",
        "حي الملك فهد",
        "البيان",
        "حي صلاح الدين",
        "الصفاء",
        "السلام",
        "المعيزلية",
        "مخرج 24 خريص",
        "مخرج 8 الفحص الدوري",
    ],
    "وسط الرياض": [
        "السليمانية",
        "الملز",
        "الوشم",
        "النموذجية",
        "الورود",
        "الضباب",
        "حي المؤتمرات",
        "العروبة",
        "الفاروق",
        "الرحمانية",
        "السفارات",
    ],
    "غرب الرياض": [
        "البديعة",
        "أم الحمام",
        "لبن",
        "الروضة",
        "السويدي الغربي",
        "المربع",
        "الرفيعة",
        "الناصرية",
        "عرقة",
        "مخرج 32",
        "العوالي",
        "المعذر",
        "المهدية",
        "الرائد",
        "طويق",
        "الجبيلة",
        "الأحمدية",
        "الرحاب",
        "الهدي",
    ],
    "جنوب الرياض": [
        "العزيزية",
        "الشفا",
        "مخرج 25",
        "مخرج 29",
        "مخرج 27",
        "مخرج 28",
        "الشميسي",
        "مخرج 26",
        "الفرابي",
        "الدار البيضاء",
        "صناعية الخرج",
        "المنصورة",
        "مخرج 21",
        "المنفوحة",
        "الحزم",
        "خنشلية",
        "شبرا",
        "المدينة الصناعية",
        "الصناعية الثانية",
        "عريضة",
        "المناخ",
    ],
    "الخرج": ["الخرج"],
    "السليل": ["السليل"],
    "الغاط": ["الغاط"],
    "القويعية": ["القويعية"],
    "المجمعة": ["المجمعة"],
    "جلاجل": ["جلاجل"],
    "حرض": ["حرض"],
    "حريملاء": ["حريملاء"],
    "حوطة بني تميم": ["حوطة بني تميم"],
    "رماح": ["رماح"],
    "سدير": ["سدير"],
    "شقراء": ["شقراء"],
    "عنيزه": ["عنيزه"],
    "نماص": ["نماص"],
}

FUZZY_MATCH_THRESHOLD = 0.75


def _normalize_arabic(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"[\u0610-\u061A\u064B-\u065F\u0670]", "", text)
    text = re.sub(r"[أإآ]", "ا", text)
    text = text.replace("ة", "ه")
    text = text.replace("ى", "ي")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^حي\s+", "", text)
    return text


def _build_region_lookup(neighborhoods: dict) -> dict:
    lookup = {}
    for region, districts in neighborhoods.items():
        for district in districts:
            normalized = _normalize_arabic(district)
            lookup[normalized] = (region, district)
    return lookup


def _find_region(district_name: str, lookup: dict) -> tuple[str, str] | None:
    if not district_name or not district_name.strip():
        return None

    normalized = _normalize_arabic(district_name)

    if normalized in lookup:
        return lookup[normalized]

    best_match = None
    best_score = 0.0
    for key, value in lookup.items():
        score = SequenceMatcher(None, normalized, key).ratio()
        if score > best_score:
            best_score = score
            best_match = value

    if best_score >= FUZZY_MATCH_THRESHOLD:
        return best_match

    return None


def _read_schedule_frequency(file_path: str) -> dict:
    """
    Read frequency data from schedule_visit.xlsx.
    Calculates frequency from the gap between last_visit and next_visit dates.
    Returns: {contract_no: freq_months}
    """
    df = pd.read_excel(file_path, header=None)
    freq_map = {}

    for _, row in df.iterrows():
        if pd.isna(row[1]) or pd.isna(row[2]) or pd.isna(row[6]):
            continue
        if "تاريخ" in str(row[1]):
            continue

        contract_no = str(row[6]).strip()
        if contract_no.endswith(".0"):
            contract_no = contract_no[:-2]

        try:
            next_visit = pd.to_datetime(row[1])
            last_visit = pd.to_datetime(row[2])
        except Exception:
            continue

        gap_days = (next_visit - last_visit).days
        if gap_days <= 0:
            continue

        if gap_days <= 45:
            freq_months = 1
        elif gap_days <= 75:
            freq_months = 2
        else:
            freq_months = 3

        if contract_no not in freq_map:
            freq_map[contract_no] = freq_months

    return freq_map


class Command(BaseCommand):
    help = "Import maintenance contracts from legacy Excel file"

    def add_arguments(self, parser):
        parser.add_argument("file_path", type=str, help="Path to the Excel file")
        parser.add_argument(
            "--schedule-file",
            type=str,
            default=None,
            help="Path to schedule_visit.xlsx (for accurate frequency data)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate data without saving to database",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=500,
            help="Batch size for bulk_create (default: 500)",
        )

    def handle(self, *args, **options):
        file_path = options["file_path"]
        self.dry_run = options["dry_run"]
        self.batch_size = options["batch_size"]
        schedule_file = options.get("schedule_file")

        if not Path(file_path).exists():
            raise CommandError(f"File not found: {file_path}")

        if self.dry_run:
            self.stdout.write(self.style.WARNING("=== DRY RUN MODE ==="))

        self.region_lookup = _build_region_lookup(RIYADH_NEIGHBORHOODS)

        # ══════════════════════════════════════════
        # Load frequency from schedule_visit.xlsx
        # ══════════════════════════════════════════
        self.schedule_freq_map = {}
        if schedule_file:
            if not Path(schedule_file).exists():
                raise CommandError(f"Schedule file not found: {schedule_file}")
            self.stdout.write("Reading frequency from schedule_visit file...")
            self.schedule_freq_map = _read_schedule_frequency(schedule_file)
            self.stdout.write(
                self.style.SUCCESS(
                    f"  → {len(self.schedule_freq_map)} contracts with frequency loaded"
                )
            )
            # Show frequency distribution
            from collections import Counter

            freq_dist = Counter(self.schedule_freq_map.values())
            self.stdout.write(f"    1 month:  {freq_dist.get(1, 0)}")
            self.stdout.write(f"    2 months: {freq_dist.get(2, 0)}")
            self.stdout.write(f"    3 months: {freq_dist.get(3, 0)}")
        else:
            self.stdout.write(
                self.style.WARNING(
                    "No --schedule-file provided. All contracts will default to visit_frequency_months=1"
                )
            )

        self.stdout.write("Reading Excel file...")
        rows = self._read_excel(file_path)
        self.stdout.write(f"Found {len(rows)} records")

        self.stdout.write("Validating data...")
        errors = self._validate(rows)
        if errors:
            for err in errors[:20]:
                self.stdout.write(self.style.ERROR(f"  ✗ {err}"))
            if len(errors) > 20:
                self.stdout.write(
                    self.style.ERROR(f"  ... and {len(errors) - 20} more")
                )
            raise CommandError(f"Validation failed with {len(errors)} errors")

        self.stdout.write(self.style.SUCCESS("Validation passed ✓"))

        self.stdout.write("Checking district-to-region mapping...")
        unclassified = self._find_unclassified_districts(rows)
        if unclassified:
            self.stdout.write(
                self.style.ERROR(
                    f"\n{'=' * 55}"
                    f"\n  ✗ {len(unclassified)} أحياء غير مصنفة!"
                    f"\n{'=' * 55}"
                )
            )
            for district, row_nums in sorted(unclassified.items()):
                self.stdout.write(
                    self.style.ERROR(f'  "{district}" ← في الصفوف: {row_nums}')
                )
            self.stdout.write("")
            self.stdout.write(
                self.style.ERROR(
                    "أضف هذه الأحياء إلى RIYADH_NEIGHBORHOODS ثم أعد التشغيل."
                )
            )
            raise CommandError(
                f"Aborted: {len(unclassified)} unclassified districts found."
            )

        self.stdout.write(self.style.SUCCESS("All districts classified ✓"))

        if not self.dry_run:
            self._validate_sales_rep()

        if self.dry_run:
            self._print_summary(rows)
            self.stdout.write(self.style.WARNING("Dry run complete. No data saved."))
            return

        self._import(rows)

    def _find_unclassified_districts(self, rows):
        unclassified = {}
        for row in rows:
            district = row["district"].strip()
            if not district:
                continue
            result = _find_region(district, self.region_lookup)
            if result is None:
                if district not in unclassified:
                    unclassified[district] = []
                unclassified[district].append(row["row_num"])
        return unclassified

    def _get_region_for_district(self, district_name):
        if not district_name or not district_name.strip():
            return ""
        result = _find_region(district_name, self.region_lookup)
        if result:
            return result[0]
        return ""

    def _get_frequency_for_contract(self, contract_no: str) -> int:
        """
        Get visit frequency for a contract.
        Returns frequency from schedule_visit if available, otherwise defaults to 1.
        """
        return self.schedule_freq_map.get(contract_no, 2)

    def _validate_sales_rep(self):
        from apps.authentication.models import User

        if not User.objects.filter(id=DEFAULT_SALES_REP_ID).exists():
            raise CommandError(
                f"Sales rep with id={DEFAULT_SALES_REP_ID} not found. "
                f"Please update DEFAULT_SALES_REP_ID in the command."
            )
        self.stdout.write(
            self.style.SUCCESS(f"Sales rep (id={DEFAULT_SALES_REP_ID}) found ✓")
        )

    def _read_excel(self, file_path):
        df = pd.read_excel(file_path, header=None)
        data = df[df.iloc[:, 15].notna()].copy()
        data.columns = [
            "c0",
            "is_active",
            "c2",
            "c3",
            "c4",
            "phone",
            "c6",
            "value",
            "end_date",
            "start_date",
            "elevators_count",
            "district",
            "contract_no",
            "c13",
            "client_name",
            "row_num",
        ]
        data = data[data["row_num"] != "#"].copy()
        rows = []
        for _, r in data.iterrows():
            rows.append(self._clean_row(r))
        return rows

    def _clean_row(self, r):
        phone = str(r["phone"]).strip() if pd.notna(r["phone"]) else ""
        phone = phone.replace(" ", "").replace("-", "")
        if phone.endswith(".0"):
            phone = phone[:-2]
        if phone.startswith("966") and len(phone) == 12:
            phone = "0" + phone[3:]
        if len(phone) == 9 and phone[0] in "5":
            phone = "0" + phone
        if len(phone) == 9 and phone.startswith("0"):
            phone = phone[:3] + "0" + phone[3:]

        contract_no = str(r["contract_no"]).strip()
        if contract_no.endswith(".0"):
            contract_no = contract_no[:-2]

        try:
            elevators_count = int(float(r["elevators_count"]))
        except (ValueError, TypeError):
            elevators_count = 1
        elevators_count = max(1, elevators_count)

        try:
            value = int(float(r["value"]))
        except (ValueError, TypeError):
            value = 0
        value = max(0, value)

        start_date = self._parse_date(r["start_date"])
        end_date = self._parse_date(r["end_date"])

        client_name = (
            str(r["client_name"]).strip() if pd.notna(r["client_name"]) else ""
        )
        district = str(r["district"]).strip() if pd.notna(r["district"]) else ""

        try:
            row_num = int(float(r["row_num"]))
        except (ValueError, TypeError):
            row_num = 0

        return {
            "row_num": row_num,
            "contract_no": contract_no,
            "client_name": client_name,
            "phone": phone,
            "district": district,
            "value": value,
            "start_date": start_date,
            "end_date": end_date,
            "elevators_count": elevators_count,
        }

    def _parse_date(self, val):
        if pd.isna(val) or val is None:
            return None
        if isinstance(val, datetime):
            return val.date()
        try:
            return pd.to_datetime(val).date()
        except Exception:
            return None

    def _validate(self, rows):
        errors = []
        seen_contract_nos = {}

        for row in rows:
            rn = row["row_num"]
            if not row["client_name"]:
                errors.append(f"Row {rn}: missing client_name")
            if not row["phone"]:
                errors.append(f"Row {rn}: missing phone")
            if not row["contract_no"]:
                errors.append(f"Row {rn}: missing contract_no")
            if not row["start_date"]:
                errors.append(f"Row {rn}: missing start_date")
            if not row["end_date"]:
                errors.append(f"Row {rn}: missing end_date")

            cno = row["contract_no"]
            if cno in seen_contract_nos:
                seen_contract_nos[cno].append(rn)
            else:
                seen_contract_nos[cno] = [rn]

        for cno, row_nums in seen_contract_nos.items():
            if len(row_nums) > 1:
                self.stdout.write(
                    self.style.WARNING(
                        f"  ⚠ Duplicate contract_no '{cno}' in rows: {row_nums}"
                    )
                )

        return errors

    @transaction.atomic
    def _import(self, rows):
        from apps.authentication.models import User
        from apps.clients.models import Client
        from apps.contracts.models import (
            Contract,
            ContractStatus,
            District,
            MaintenanceContract,
            MaintenanceContractSource,
            MaintenanceSubscription,
            MaintenanceType,
        )
        from apps.elevators.models import Elevator

        today = timezone.now().date()
        sales_rep = User.objects.get(id=DEFAULT_SALES_REP_ID)

        stats = {
            "clients_created": 0,
            "clients_reused": 0,
            "districts_created": 0,
            "districts_reused": 0,
            "districts_updated": 0,
            "dummy_contracts_created": 0,
            "subscriptions_created": 0,
            "elevators_created": 0,
            "contracts_created": 0,
            "warranty_contracts": 0,
            "paid_contracts": 0,
            "region_mapped": 0,
            "region_empty": 0,
            "freq_from_schedule": 0,
            "freq_default": 0,
        }

        self.stdout.write("Loading existing clients...")
        existing_clients = {
            c.phone_number: c for c in Client.objects.all().only("id", "phone_number")
        }

        self.stdout.write("Loading existing districts...")
        existing_districts = {
            d.name: d for d in District.objects.all().only("id", "name", "region")
        }

        existing_subscriptions = {}
        elev_counter = {}

        self.stdout.write("Importing data...")

        for i, row in enumerate(rows, 1):
            if i % 500 == 0:
                self.stdout.write(f"  Processing row {i}/{len(rows)}...")

            # 1. Client
            phone = row["phone"]
            if phone in existing_clients:
                client = existing_clients[phone]
                stats["clients_reused"] += 1
            else:
                client = Client.objects.create(
                    full_name_ar=row["client_name"],
                    full_name_en=row["client_name"],
                    phone_number=phone,
                    city="الرياض",
                    address_ar=row["district"],
                    address_en=row["district"],
                    source="other",
                    type="individual",
                    sales_rep=sales_rep,
                )
                existing_clients[phone] = client
                stats["clients_created"] += 1

            # 2. Region
            district_name = row["district"].strip()
            region_name = self._get_region_for_district(district_name)

            if region_name:
                stats["region_mapped"] += 1
            else:
                stats["region_empty"] += 1

            if region_name and district_name:
                address = f"{region_name} - {district_name}"
            elif district_name:
                address = district_name
            else:
                address = ""

            # 3. District مع region
            district_obj = None
            if district_name:
                if district_name in existing_districts:
                    district_obj = existing_districts[district_name]
                    if not district_obj.region and region_name:
                        district_obj.region = region_name
                        district_obj.save(update_fields=["region", "updated_at"])
                        stats["districts_updated"] += 1
                    stats["districts_reused"] += 1
                else:
                    district_obj = District.objects.create(
                        name=district_name,
                        region=region_name,
                    )
                    existing_districts[district_name] = district_obj
                    stats["districts_created"] += 1

            # 4. Dummy Contract
            dummy_contract = Contract(
                contract_value=Decimal(str(row["value"])),
                elevators_quantity=row["elevators_count"],
                creating_date=row["start_date"],
                elevator_ownership="بيانات مستوردة",
                contract_termination="بيانات مستوردة",
                late_payment="بيانات مستوردة",
                status=ContractStatus.MAINTENANCE,
                city="الرياض",
                region=region_name or row["district"],
                client=client,
                is_imported=True,
                signed=True,
            )
            dummy_contract.__dict__["contract_number"] = f"IMP-{i:04d}"
            dummy_contract.save(force_insert=True)
            stats["dummy_contracts_created"] += 1

            # 5. Subscription
            sub_no = row["contract_no"]
            if sub_no in existing_subscriptions:
                subscription = existing_subscriptions[sub_no]
                elev_counter[sub_no] = elev_counter.get(
                    sub_no, subscription.contracts.count()
                )
            else:
                subscription = MaintenanceSubscription(
                    subscription_no=sub_no,
                    client=client,
                )
                subscription.save()
                existing_subscriptions[sub_no] = subscription
                elev_counter[sub_no] = 0
                stats["subscriptions_created"] += 1

            # 6. Elevators + MaintenanceContracts
            elev_count = row["elevators_count"]
            value_per_elevator = row["value"] // elev_count if elev_count > 0 else 0

            is_not_expired = row["end_date"] >= today if row["end_date"] else False

            if row["value"] == 0 and is_not_expired:
                is_active = True
                stats["warranty_contracts"] += 1
            else:
                is_active = is_not_expired
                stats["paid_contracts"] += 1

            # Get frequency from schedule_visit or default to 1
            visit_freq = self._get_frequency_for_contract(sub_no)
            if sub_no in self.schedule_freq_map:
                stats["freq_from_schedule"] += 1
            else:
                stats["freq_default"] += 1

            for idx in range(1, elev_count + 1):
                elev_counter[sub_no] += 1
                elevator_no = str(elev_counter[sub_no])

                elevator = Elevator.objects.create(
                    elevator_no=elevator_no,
                    contract=dummy_contract,
                    note=f"Imported from legacy data - row {row['row_num']}",
                )
                stats["elevators_created"] += 1

                MaintenanceContract.objects.create(
                    subscription=subscription,
                    elevator=elevator,
                    source=MaintenanceContractSource.EXTERNAL,
                    contract=dummy_contract,
                    value=value_per_elevator,
                    start_date=row["start_date"],
                    end_date=row["end_date"],
                    maintenance_type=(
                        MaintenanceType.PAID
                        if row["value"] > 0
                        else MaintenanceType.FREE
                    ),
                    is_active=is_active,
                    visit_frequency_months=visit_freq,
                    district=district_obj,
                    client_name=row["client_name"],
                    client_phone=row["phone"],
                    city="الرياض",
                    region=region_name,
                    address=address,
                    is_data_complete=True,
                )
                stats["contracts_created"] += 1

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=" * 55))
        self.stdout.write(self.style.SUCCESS("Import completed successfully! ✓"))
        self.stdout.write(self.style.SUCCESS("=" * 55))
        for key, val in stats.items():
            label = key.replace("_", " ").title()
            self.stdout.write(f"  {label:.<30} {val}")

    def _print_summary(self, rows):
        unique_phones = set(r["phone"] for r in rows)
        unique_districts = set(r["district"] for r in rows if r["district"].strip())
        total_elevators = sum(r["elevators_count"] for r in rows)
        warranty_count = sum(1 for r in rows if r["value"] == 0)
        paid_count = sum(1 for r in rows if r["value"] > 0)
        active_paid = sum(
            1
            for r in rows
            if r["value"] > 0
            and r["end_date"]
            and r["end_date"] >= timezone.now().date()
        )

        # Frequency stats
        freq_matched = 0
        freq_default = 0
        from collections import Counter

        freq_dist = Counter()
        for r in rows:
            cno = r["contract_no"]
            freq = self._get_frequency_for_contract(cno)
            freq_dist[freq] += 1
            if cno in self.schedule_freq_map:
                freq_matched += 1
            else:
                freq_default += 1

        region_counts = {}
        for r in rows:
            region = self._get_region_for_district(r["district"])
            region = region or "بدون حي"
            region_counts[region] = region_counts.get(region, 0) + 1

        self.stdout.write("")
        self.stdout.write("=" * 55)
        self.stdout.write("IMPORT SUMMARY (dry run)")
        self.stdout.write("=" * 55)
        self.stdout.write(f"  Total rows:                  {len(rows)}")
        self.stdout.write(f"  Unique phones (clients):     {len(unique_phones)}")
        self.stdout.write(f"  Unique districts:            {len(unique_districts)}")
        self.stdout.write(f"  Total elevators:             {total_elevators}")
        self.stdout.write(f"  ── Warranty (value=0):       {warranty_count}")
        self.stdout.write(f"  ── Paid (value>0):           {paid_count}")
        self.stdout.write(f"     └─ Active:                {active_paid}")
        self.stdout.write(f"     └─ Expired:               {paid_count - active_paid}")
        self.stdout.write("")
        self.stdout.write("  Visit frequency:")
        self.stdout.write(f"    From schedule_visit:       {freq_matched}")
        self.stdout.write(f"    Default (1 month):         {freq_default}")
        self.stdout.write(f"    ── 1 month:                {freq_dist.get(1, 0)}")
        self.stdout.write(f"    ── 2 months:               {freq_dist.get(2, 0)}")
        self.stdout.write(f"    ── 3 months:               {freq_dist.get(3, 0)}")
        self.stdout.write("")
        self.stdout.write("  Region distribution:")
        for region, count in sorted(region_counts.items()):
            self.stdout.write(f"    {region}: {count}")

        self.stdout.write("")
        self.stdout.write("Sample records:")
        for r in rows[:5]:
            warranty_str = "WARRANTY" if r["value"] == 0 else f"PAID={r['value']}"
            region = self._get_region_for_district(r["district"]) or "—"
            freq = self._get_frequency_for_contract(r["contract_no"])
            freq_src = (
                "schedule" if r["contract_no"] in self.schedule_freq_map else "default"
            )
            self.stdout.write(
                f"  #{r['row_num']} | {r['contract_no']} | "
                f"{r['client_name'][:30]} | {r['phone']} | "
                f"elevators={r['elevators_count']} | {warranty_str} | "
                f"{r['start_date']} → {r['end_date']} | "
                f"district={r['district'][:20]} | region={region} | "
                f"freq={freq}mo ({freq_src})"
            )
