"""
Django Management Command: import_products
استيراد المنتجات من ملف Excel إلى قاعدة البيانات

الاستخدام:
    python manage.py import_products --file path/to/file.xlsx
    python manage.py import_products --file path/to/file.xlsx --warehouse-id 1
    python manage.py import_products --file path/to/file.xlsx --start-code 100
    python manage.py import_products --file path/to/file.xlsx --dry-run
"""

from decimal import Decimal

import openpyxl
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.inventory.models import (
    Category,
    Product,
    ProductType,
    StockBalance,
    Unit,
    Warehouse,
    WarehouseProduct,
)


class Command(BaseCommand):
    help = "استيراد المنتجات من ملف Excel (أصل منتج فرعي مع الخام والهدر)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--file",
            type=str,
            required=True,
            help="مسار ملف Excel",
        )
        parser.add_argument(
            "--sheet",
            type=str,
            default="tempData",
            help="اسم الشيت (افتراضي: tempData)",
        )
        parser.add_argument(
            "--warehouse-id",
            type=int,
            default=None,
            help="ID المستودع لإضافة أرصدة المخزون (اختياري)",
        )
        parser.add_argument(
            "--avg-price",
            type=str,
            default="1.00",
            help="متوسط السعر الافتراضي للأرصدة (افتراضي: 1.00)",
        )
        parser.add_argument(
            "--product-type",
            type=str,
            default="general",
            choices=["general", "combined", "tool"],
            help="نوع المنتجات (افتراضي: general)",
        )
        parser.add_argument(
            "--start-code",
            type=int,
            default=1,
            help="رقم بداية العداد للكود (افتراضي: 1)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="تشغيل تجريبي بدون حفظ في قاعدة البيانات",
        )

    def handle(self, *args, **options):
        file_path = options["file"]
        sheet_name = options["sheet"]
        warehouse_id = options["warehouse_id"]
        avg_price = Decimal(options["avg_price"])
        product_type = options["product_type"]
        start_code = options["start_code"]
        dry_run = options["dry_run"]

        if dry_run:
            self.stdout.write(
                self.style.WARNING("⚠️  وضع التشغيل التجريبي - لن يتم حفظ أي بيانات")
            )

        # ─── تحميل ملف Excel ──────────────────────────────────────
        try:
            wb = openpyxl.load_workbook(file_path)
        except FileNotFoundError:
            raise CommandError(f"الملف غير موجود: {file_path}")
        except Exception as e:
            raise CommandError(f"خطأ في قراءة الملف: {e}")

        if sheet_name not in wb.sheetnames:
            raise CommandError(
                f"الشيت '{sheet_name}' غير موجود. الشيتات المتاحة: {wb.sheetnames}"
            )

        ws = wb[sheet_name]
        self.stdout.write(f"📄 تم تحميل الملف: {file_path} (شيت: {sheet_name})")
        self.stdout.write(f"📊 عدد الصفوف: {ws.max_row - 1}")

        # ─── قراءة البيانات من الملف ──────────────────────────────
        rows_data = []
        for row_idx, row in enumerate(
            ws.iter_rows(min_row=2, max_row=ws.max_row, values_only=True), start=2
        ):
            code, name, quantity, unit_name, category_name = row

            if not name or str(name).strip() == "":
                self.stdout.write(
                    self.style.WARNING(f"  ⏭️  تخطي الصف {row_idx}: لا يوجد اسم منتج")
                )
                continue

            rows_data.append(
                {
                    "row": row_idx,
                    "code": str(code).strip() if code else None,
                    "name": str(name).strip(),
                    "quantity": Decimal(str(quantity)) if quantity else Decimal("0"),
                    "unit_name": "حبة",  # كل الوحدات حبة
                    "category_name": str(category_name).strip()
                    if category_name
                    else "عام",
                }
            )

        self.stdout.write(f"✅ تم قراءة {len(rows_data)} منتج من الملف\n")

        # ─── التحقق من المستودع ───────────────────────────────────
        warehouse = None
        if warehouse_id:
            if not dry_run:
                try:
                    warehouse = Warehouse.objects.get(id=warehouse_id)
                    self.stdout.write(
                        f"🏭 المستودع: {warehouse.name} (ID: {warehouse.id})"
                    )
                except Warehouse.DoesNotExist:
                    raise CommandError(
                        f"المستودع بـ ID={warehouse_id} غير موجود. "
                        f"المستودعات المتاحة: "
                        f"{list(Warehouse.objects.values_list('id', 'name'))}"
                    )
            else:
                self.stdout.write(f"🏭 المستودع (تجريبي): ID={warehouse_id}")

        # ─── تحديد آخر كود موجود لتوليد الأكواد الجديدة ─────────
        code_counter = start_code - 1
        if not dry_run:
            # البحث عن أكبر كود رقمي موجود
            existing_codes = Product.objects.values_list("code", flat=True)
            for c in existing_codes:
                if c.isdigit():
                    code_counter = max(code_counter, int(c))

        # ─── الاستيراد ────────────────────────────────────────────
        stats = {
            "units_created": 0,
            "categories_created": 0,
            "products_created": 0,
            "products_skipped": 0,
            "stock_balances_created": 0,
            "warehouse_products_created": 0,
        }

        try:
            with transaction.atomic():
                # --- إنشاء الوحدات ---
                unique_units = set(r["unit_name"] for r in rows_data)
                unit_cache = {}

                for unit_name in unique_units:
                    if dry_run:
                        self.stdout.write(f"  📏 وحدة: {unit_name}")
                        unit_cache[unit_name] = None
                    else:
                        unit_obj, created = Unit.objects.get_or_create(name=unit_name)
                        unit_cache[unit_name] = unit_obj
                        if created:
                            stats["units_created"] += 1
                            self.stdout.write(
                                self.style.SUCCESS(f"  ✅ وحدة جديدة: {unit_name}")
                            )

                # --- إنشاء التصنيفات ---
                unique_categories = set(r["category_name"] for r in rows_data)
                category_cache = {}

                for cat_name in unique_categories:
                    if dry_run:
                        self.stdout.write(f"  📁 تصنيف: {cat_name}")
                        category_cache[cat_name] = None
                    else:
                        cat_obj, created = Category.objects.get_or_create(name=cat_name)
                        category_cache[cat_name] = cat_obj
                        if created:
                            stats["categories_created"] += 1
                            self.stdout.write(
                                self.style.SUCCESS(f"  ✅ تصنيف جديد: {cat_name}")
                            )

                self.stdout.write("")

                # --- إنشاء المنتجات ---
                for item in rows_data:
                    # توليد الكود إذا لم يكن موجود
                    if item["code"]:
                        product_code = item["code"]
                    else:
                        code_counter += 1
                        product_code = str(code_counter)

                    if dry_run:
                        self.stdout.write(
                            f"  📦 [{product_code}] {item['name']} "
                            f"| الكمية: {item['quantity']} {item['unit_name']} "
                            f"| التصنيف: {item['category_name']}"
                        )
                        stats["products_created"] += 1
                        continue

                    # التحقق من عدم وجود المنتج مسبقاً
                    if Product.objects.filter(
                        name=item["name"], product_type=product_type
                    ).exists():
                        self.stdout.write(
                            self.style.WARNING(
                                f"  ⏭️  تخطي (موجود مسبقاً): {item['name']}"
                            )
                        )
                        stats["products_skipped"] += 1
                        continue

                    # التأكد من عدم تكرار الكود
                    if Product.objects.filter(code=product_code).exists():
                        code_counter += 1
                        product_code = str(code_counter)

                    product = Product.objects.create(
                        name=item["name"],
                        code=product_code,
                        product_type=product_type,
                        category=category_cache[item["category_name"]],
                        unit=unit_cache[item["unit_name"]],
                        min_quantity=Decimal("50.00"),
                        max_quantity=Decimal("10000.00"),
                    )
                    stats["products_created"] += 1
                    self.stdout.write(
                        self.style.SUCCESS(f"  ✅ [{product_code}] {item['name']}")
                    )

                    # --- ربط المنتج بالمستودع ---
                    if warehouse:
                        WarehouseProduct.objects.get_or_create(
                            warehouse=warehouse,
                            product=product,
                        )
                        stats["warehouse_products_created"] += 1

                    # --- إضافة رصيد المخزون ---
                    if warehouse and item["quantity"] > 0:
                        StockBalance.objects.create(
                            product=product,
                            warehouse=warehouse,
                            quantity=item["quantity"],
                            avg_price=avg_price,
                        )
                        stats["stock_balances_created"] += 1

                if dry_run:
                    raise DryRunException()

        except DryRunException:
            pass  # Rollback transaction for dry run

        # ─── ملخص النتائج ─────────────────────────────────────────
        self.stdout.write("\n" + "=" * 60)
        self.stdout.write(self.style.SUCCESS("📊 ملخص الاستيراد:"))
        self.stdout.write(f"  📏 الوحدات المنشأة: {stats['units_created']}")
        self.stdout.write(f"  📁 التصنيفات المنشأة: {stats['categories_created']}")
        self.stdout.write(f"  📦 المنتجات المنشأة: {stats['products_created']}")
        self.stdout.write(f"  ⏭️  المنتجات المتخطاة: {stats['products_skipped']}")
        if warehouse_id:
            self.stdout.write(
                f"  🔗 منتجات المستودع المنشأة: {stats['warehouse_products_created']}"
            )
            self.stdout.write(
                f"  💰 أرصدة المخزون المنشأة: {stats['stock_balances_created']}"
            )
        self.stdout.write("=" * 60)

        if dry_run:
            self.stdout.write(
                self.style.WARNING("\n⚠️  هذا تشغيل تجريبي - لم يتم حفظ أي بيانات")
            )
            self.stdout.write("أزل --dry-run لتنفيذ الاستيراد الفعلي")
            self.stdout.write(
                f"ملاحظة: الأكواد ستبدأ من {start_code} (عداد بسيط بدون بادئة)"
            )


class DryRunException(Exception):
    """Exception to trigger rollback in dry-run mode."""

    pass
