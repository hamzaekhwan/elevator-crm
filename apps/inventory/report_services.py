"""
Price Report Services

Business logic for generating price reports with Excel export.
Follows Clean Architecture and SOLID principles.
"""

from collections import defaultdict
from django.db.models import Q
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from django.db.models import Case, DecimalField, F, Q, Sum, When, Avg, Max, Min
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from apps.inventory.models import (
    BorrowStock,
    Product,
    ProductType,
    StockBalance,
    Transaction,
    TransactionItem,
    Warehouse,
)
from apps.purchasing.models import Supplier


@dataclass
class InventoryCountData:
    """Data structure for inventory count (جرد) report"""

    product_name: str
    product_code: str
    unit_name: str
    actual_balance: Decimal  # الرصيد الفعلي من النظام


@dataclass
class BorrowedToolData:
    """Data structure for borrowed tools report"""

    technician_name: str
    tool_name: str
    tool_code: str
    unit_name: str
    borrowed_quantity: Decimal
    borrow_date: str  # ISO format date
    returned_quantity: Decimal
    return_date: str | None  # ISO format date or None
    stock_balance: Decimal  # Current quantity in warehouse
    outstanding_quantity: Decimal  # borrowed - returned
    notes: str


@dataclass
class ProductMovementData:
    """بيانات حركة صنف واحد - مبسطة"""

    product_code: str
    product_name: str
    category_name: str
    unit_name: str

    # الحركات الأساسية فقط
    quantity_from_suppliers: Decimal  # الكمية الواردة من الموردين
    quantity_to_clients: Decimal  # الكمية الصادرة لمراكز التكلفة (خارج الشركة)
    adjustments_net: Decimal  # صافي عمليات التسوية (موجب أو سالب)
    used_in_manufacturing: Decimal  # الكمية المستخدمة في تصنيع منتجات
    current_balance: Decimal  # الرصيد الحالي

    # التحليل
    consumption_rate: str  # نسبة الصرف %
    classification: str  # رائج / راكد


@dataclass
class ProductPriceData:
    """Data structure for a product's price information"""

    product_name: str
    product_code: str
    unit_name: str
    min_price: Decimal
    max_price: Decimal
    avg_price: Decimal
    last_price: Decimal
    supplier_name: str


@dataclass
class TransactionItemDetailData:
    """Data structure for transaction item detail"""

    product_name: str
    product_code: str
    unit: str  # "حبة" أو "كرتون (20 حبة)"
    quantity: Decimal


@dataclass
class LinkedTransactionDetailData:
    """Data structure for linked transaction"""

    transaction_id: int
    reference_number: str
    transaction_type: str  # اسم النوع بالعربي
    items: list[TransactionItemDetailData]


@dataclass
class TransactionDetailData:
    transaction_id: int
    reference_number: str
    transaction_type: str
    date: str
    created_by: str | None
    note: str | None
    invoice_number: str | None
    supplier_name: str | None
    manufactured_product_name: str | None
    warehouse_name: str | None  # ✅ جديد
    adjustment_type_display: str | None  # ✅ جديد
    items: list[TransactionItemDetailData]
    linked_transaction: LinkedTransactionDetailData | None


@dataclass
class CategoryMovementData:
    """Data structure for category movement report (حركات الأصناف حسب المجموعة)"""

    category_name: str  # اسم المجموعة
    product_name: str  # اسم الصنف
    product_code: str  # كود الصنف
    unit_name: str  # الوحدة
    quantity_in: Decimal  # كمية الإدخال
    quantity_out: Decimal  # كمية الإخراج
    net_movement: Decimal  # صافي الحركة (إدخال - إخراج)


@dataclass
class ProductTransactionDetail:
    """Data structure for a single transaction detail in product stock report"""

    transaction_date: str  # تاريخ الحركة
    transaction_type: str  # نوع الحركة (إدخال، إخراج، إلخ)
    reference_number: str  # رقم المرجع
    quantity: Decimal  # الكمية
    warehouse_name: str  # اسم المستودع
    note: str  # ملاحظة
    manufactured_product_name: str | None  # المنتج المُصنَّع
    # ─────────────────────────────────────────────────────
    # الحقول المضافة
    # ─────────────────────────────────────────────────────
    movement_direction: str  # اتجاه الحركة: "داخل" أو "خارج" أو "مناقلة"
    counterpart_warehouse: str | None  # المستودع المقابل (للمناقلة)


@dataclass
class ProductStockDetailData:
    """Data structure for product stock detail report with all movements"""

    product_name: str  # اسم الصنف
    product_code: str  # كود الصنف
    category_name: str  # اسم المجموعة
    unit_name: str  # الوحدة
    current_stock: Decimal  # الكمية المتوافرة حالياً
    warehouse_name: str | None  # اسم المستودع (إذا تم تحديد مستودع معين)
    transactions: list[ProductTransactionDetail]  # قائمة الحركات


@dataclass
class WarehouseMovementItemData:
    """Data structure for a single item in a warehouse movement"""

    product_name: str  # اسم الصنف
    product_code: str  # كود الصنف
    unit_name: str  # الوحدة
    quantity: Decimal  # الكمية
    extra_unit_name: str | None  # اسم الوحدة الإضافية (إن وجدت)


@dataclass
class WarehouseMovementData:
    """Data structure for a warehouse movement transaction"""

    transaction_id: int  # معرف الحركة
    reference_number: str  # الرقم المرجعي (ST00001)
    transaction_type: str  # نوع الحركة (مترجم للعربية)
    transaction_date: str  # تاريخ الحركة
    source_warehouse: str | None  # المستودع المصدر
    target_warehouse: str | None  # المستودع الهدف
    counterpart_warehouse: str | None  # المستودع المقابل (للعرض)
    movement_direction: str  # اتجاه الحركة: "IN" أو "OUT"
    created_by: str | None  # المستخدم الذي أنشأ الحركة
    technician: str | None  # الفني (للاستعارات)
    supplier: str | None  # المورد (للمشتريات)
    client: str | None  # العميل (للمبيعات)
    invoice_number: str | None  # رقم الفاتورة
    note: str  # ملاحظات
    manufactured_product_name: str | None  # المنتج المُصنَّع (للتصنيع)
    items: list[WarehouseMovementItemData]  # قائمة الأصناف


class PriceReportService:
    """
    Service for fetching and aggregating product price data.
    Responsible for business logic and data preparation.
    """

    @staticmethod
    def get_price_report_data() -> list[ProductPriceData]:
        """
        Fetch and aggregate price data for all products grouped by supplier and unit.
        Each product-supplier-unit combination is a separate row.

        Handles both base units and extra units.

        Returns:
            List of ProductPriceData with price statistics for each product-supplier-unit combination
        """
        from apps.inventory.models import ExtraUnit

        products_data = []

        # Aggregate by product-supplier-unit combination (optimized single query)
        aggregated_data = (
            StockBalance.objects.filter(avg_price__gt=0)
            .values("product_id", "supplier_id", "extra_unit_id")
            .annotate(
                min_price=Min(
                    "avg_price",
                    output_field=DecimalField(max_digits=10, decimal_places=2),
                ),
                max_price=Max(
                    "avg_price",
                    output_field=DecimalField(max_digits=10, decimal_places=2),
                ),
                avg_price=Avg(
                    "avg_price",
                    output_field=DecimalField(max_digits=10, decimal_places=2),
                ),
            )
            .order_by("product_id", "supplier_id", "extra_unit_id")
        )

        # Pre-fetch all related objects to avoid N+1 queries
        product_ids = {item["product_id"] for item in aggregated_data}
        supplier_ids = {
            item["supplier_id"] for item in aggregated_data if item["supplier_id"]
        }
        extra_unit_ids = {
            item["extra_unit_id"] for item in aggregated_data if item["extra_unit_id"]
        }

        # Fetch with select_related for units
        products_dict = {
            p.id: p
            for p in Product.objects.filter(id__in=product_ids).select_related("unit")
        }
        suppliers_dict = {s.id: s for s in Supplier.objects.filter(id__in=supplier_ids)}
        extra_units_dict = {
            eu.id: eu for eu in ExtraUnit.objects.filter(id__in=extra_unit_ids)
        }

        # Build last_price and eu_quantity dictionaries
        # Key: (product_id, supplier_id, extra_unit_id)
        last_prices = {}
        eu_quantities = {}

        for item in aggregated_data:
            product_id = item["product_id"]
            supplier_id = item["supplier_id"]
            extra_unit_id = item["extra_unit_id"]

            # Build filter for this combination (handle NULL extra_unit_id correctly)
            filters = {
                "product_id": product_id,
                "supplier_id": supplier_id,
                "avg_price__gt": 0,
            }

            if extra_unit_id is None:
                filters["extra_unit_id__isnull"] = True
            else:
                filters["extra_unit_id"] = extra_unit_id

            # Get last stock balance for this combination
            last_stock = (
                StockBalance.objects.filter(**filters).order_by("-created_at").first()
            )

            key = (product_id, supplier_id, extra_unit_id)

            if last_stock:
                last_prices[key] = last_stock.avg_price
                eu_quantities[key] = last_stock.eu_quantity_at_insert or 1
            else:
                last_prices[key] = Decimal("0.00")
                eu_quantities[key] = 1

        # Build result list
        for item in aggregated_data:
            product = products_dict.get(item["product_id"])
            supplier = suppliers_dict.get(item["supplier_id"])

            if not product:
                continue

            # Get key for lookups
            key = (item["product_id"], item["supplier_id"], item["extra_unit_id"])

            # Determine unit name (base unit or extra unit)
            extra_unit_id = item["extra_unit_id"]
            if extra_unit_id:
                extra_unit = extra_units_dict.get(extra_unit_id)
                if extra_unit:
                    eu_quantity = eu_quantities.get(key, 1)
                    unit_name = f"{extra_unit.name} ({eu_quantity} {product.unit.name})"
                else:
                    unit_name = product.unit.name
            else:
                unit_name = product.unit.name

            supplier_name = supplier.name if supplier else "غير محدد"

            products_data.append(
                ProductPriceData(
                    product_name=product.name,
                    product_code=product.code,
                    unit_name=unit_name,
                    min_price=item["min_price"] or Decimal("0.00"),
                    max_price=item["max_price"] or Decimal("0.00"),
                    avg_price=item["avg_price"] or Decimal("0.00"),
                    last_price=last_prices.get(key, Decimal("0.00")),
                    supplier_name=supplier_name,
                )
            )

        return products_data

    @staticmethod
    def get_product_price_report_data(product_id: int) -> list[ProductPriceData]:
        """
        Fetch and aggregate price data for a specific product grouped by supplier and unit.
        Each supplier-unit combination is a separate row.

        Handles both base units and extra units.

        Args:
            product_id: The product ID to get price report for

        Returns:
            List of ProductPriceData with price statistics for each supplier-unit combination

        Raises:
            Product.DoesNotExist: If product not found
        """
        from apps.inventory.models import ExtraUnit

        # Verify product exists
        product = Product.objects.get(pk=product_id)

        products_data = []

        # Aggregate by supplier-unit combination for this specific product
        aggregated_data = (
            StockBalance.objects.filter(product_id=product_id, avg_price__gt=0)
            .values("supplier_id", "extra_unit_id")
            .annotate(
                min_price=Min(
                    "avg_price",
                    output_field=DecimalField(max_digits=10, decimal_places=2),
                ),
                max_price=Max(
                    "avg_price",
                    output_field=DecimalField(max_digits=10, decimal_places=2),
                ),
                avg_price=Avg(
                    "avg_price",
                    output_field=DecimalField(max_digits=10, decimal_places=2),
                ),
            )
            .order_by("supplier_id", "extra_unit_id")
        )

        # Pre-fetch all related objects to avoid N+1 queries
        supplier_ids = {
            item["supplier_id"] for item in aggregated_data if item["supplier_id"]
        }
        extra_unit_ids = {
            item["extra_unit_id"] for item in aggregated_data if item["extra_unit_id"]
        }

        suppliers_dict = {s.id: s for s in Supplier.objects.filter(id__in=supplier_ids)}
        extra_units_dict = {
            eu.id: eu for eu in ExtraUnit.objects.filter(id__in=extra_unit_ids)
        }

        # Build last_price and eu_quantity dictionaries
        # Key: (supplier_id, extra_unit_id)
        last_prices = {}
        eu_quantities = {}

        for item in aggregated_data:
            supplier_id = item["supplier_id"]
            extra_unit_id = item["extra_unit_id"]

            # Build filter for this combination (handle NULL extra_unit_id correctly)
            filters = {
                "product_id": product_id,
                "supplier_id": supplier_id,
                "avg_price__gt": 0,
            }

            if extra_unit_id is None:
                filters["extra_unit_id__isnull"] = True
            else:
                filters["extra_unit_id"] = extra_unit_id

            # Get last stock balance for this combination
            last_stock = (
                StockBalance.objects.filter(**filters).order_by("-created_at").first()
            )

            key = (supplier_id, extra_unit_id)

            if last_stock:
                last_prices[key] = last_stock.avg_price
                eu_quantities[key] = last_stock.eu_quantity_at_insert or 1
            else:
                last_prices[key] = Decimal("0.00")
                eu_quantities[key] = 1

        # Build result list
        for item in aggregated_data:
            supplier = suppliers_dict.get(item["supplier_id"])

            # Get key for lookups
            key = (item["supplier_id"], item["extra_unit_id"])

            # Determine unit name (base unit or extra unit)
            extra_unit_id = item["extra_unit_id"]
            if extra_unit_id:
                extra_unit = extra_units_dict.get(extra_unit_id)
                if extra_unit:
                    eu_quantity = eu_quantities.get(key, 1)
                    unit_name = f"{extra_unit.name} ({eu_quantity} {product.unit.name})"
                else:
                    unit_name = product.unit.name
            else:
                unit_name = product.unit.name

            supplier_name = supplier.name if supplier else "غير محدد"

            products_data.append(
                ProductPriceData(
                    product_name=product.name,
                    product_code=product.code,
                    unit_name=unit_name,
                    min_price=item["min_price"] or Decimal("0.00"),
                    max_price=item["max_price"] or Decimal("0.00"),
                    avg_price=item["avg_price"] or Decimal("0.00"),
                    last_price=last_prices.get(key, Decimal("0.00")),
                    supplier_name=supplier_name,
                )
            )

        return products_data


class InventoryCountReportService:
    @staticmethod
    def get_inventory_count_report(
        warehouse_id: int,
        category_ids: list[int] | None = None,  # ✅ قائمة
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> list[InventoryCountData]:
        # Verify warehouse exists
        try:
            Warehouse.objects.get(pk=warehouse_id)
        except Warehouse.DoesNotExist as e:
            raise ValueError(f"Warehouse with ID {warehouse_id} does not exist") from e

        # Build filters
        stock_filters = Q(warehouse_id=warehouse_id)
        if from_date:
            stock_filters &= Q(created_at__gte=from_date)
        if to_date:
            stock_filters &= Q(created_at__lte=to_date)

        # ✅ فلتر المجموعات (قائمة)
        if category_ids:
            stock_filters &= Q(product__category_id__in=category_ids)

        # Calculate quantities from StockBalance
        stock_per_product = (
            StockBalance.objects.filter(stock_filters)
            .values("product_id")
            .annotate(
                total_quantity=Sum(
                    Case(
                        When(
                            Q(eu_quantity_at_insert__isnull=True)
                            | Q(eu_quantity_at_insert=0),
                            then=F("quantity"),
                        ),
                        default=F("quantity") * F("eu_quantity_at_insert"),
                        output_field=DecimalField(max_digits=15, decimal_places=2),
                    )
                )
            )
        )

        # Build dictionary
        stock_dict = {
            item["product_id"]: item["total_quantity"] or 0
            for item in stock_per_product
        }

        # ✅ إضافة منتجات المستودع اللي رصيدها 0
        from apps.inventory.models import WarehouseProduct

        warehouse_product_ids = set(
            WarehouseProduct.objects.filter(warehouse_id=warehouse_id).values_list(
                "product_id", flat=True
            )
        )
        if category_ids:
            warehouse_product_ids = set(
                Product.objects.filter(
                    id__in=warehouse_product_ids,
                    category_id__in=category_ids,
                ).values_list("id", flat=True)
            )

        product_ids = set(stock_dict.keys()) | warehouse_product_ids

        products_dict = {
            p.id: p
            for p in Product.objects.filter(id__in=product_ids).select_related("unit")
        }

        inventory_data = []
        for product_id in product_ids:
            product = products_dict.get(product_id)
            if not product:
                continue

            actual_balance = stock_dict.get(product_id, 0)
            unit_name = product.unit.name

            inventory_data.append(
                InventoryCountData(
                    product_name=product.name,
                    product_code=product.code,
                    unit_name=unit_name,
                    actual_balance=actual_balance,
                )
            )

        return sorted(inventory_data, key=lambda p: p.product_name)


class BorrowedToolsReportService:
    """
    Service for generating borrowed tools reports.
    Shows all tool borrowing records within a date range.
    """

    @staticmethod
    def get_borrowed_tools_report(
        warehouse_id: int | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> list[BorrowedToolData]:
        """
        Generate borrowed tools report for a warehouse and date range.

        Args:
            warehouse_id: The warehouse ID to filter by (optional)
            from_date: Start date filter (ISO format)
            to_date: End date filter (ISO format)

        Returns:
            List of BorrowedToolData with borrowing records
        """
        from django.db.models import Q

        from apps.inventory.models import Transaction

        # Build filters for borrow stocks
        filters = Q()

        # Add warehouse filter if provided
        if warehouse_id:
            filters &= Q(warehouse_id=warehouse_id)

        if from_date:
            filters &= Q(created_at__gte=from_date)
        if to_date:
            filters &= Q(created_at__lte=to_date)

        # Get all borrow stocks with related data
        borrow_stocks = (
            BorrowStock.objects.filter(filters)
            .select_related(
                "technician",
                "product__unit",
                "extra_unit",
                "transaction",
                "warehouse",
            )
            .order_by("-created_at")
        )

        borrowed_tools_data = []

        for borrow_stock in borrow_stocks:
            # Get technician name (Technician is a proxy model of User)
            technician_name = borrow_stock.technician.full_name

            # Get tool info
            tool_name = borrow_stock.product.name
            tool_code = borrow_stock.product.code

            # Calculate actual borrowed quantity (with extra units)
            if borrow_stock.extra_unit and borrow_stock.eu_quantity_at_borrow > 0:
                borrowed_quantity = (
                    borrow_stock.borrow_quantity * borrow_stock.eu_quantity_at_borrow
                )
                unit_name = f"{borrow_stock.extra_unit.name} ({borrow_stock.eu_quantity_at_borrow} {borrow_stock.product.unit.name})"
            else:
                borrowed_quantity = borrow_stock.borrow_quantity
                unit_name = borrow_stock.product.unit.name

            # Get borrow date
            borrow_date = borrow_stock.created_at.strftime("%Y-%m-%d")

            # Get notes from transaction
            notes = borrow_stock.transaction.note or ""

            # Calculate returned quantity and return date
            # Match return transactions for same product and technician after borrow date
            returned_quantity = 0
            return_date = None

            # Check if this specific borrow_stock has matching returns
            # We look for RETURN transactions for the same product after this borrow date
            return_filters = Q(
                transaction__transaction_type=Transaction.TransactionType.RETURN,
                product=borrow_stock.product,
                transaction__created_at__gte=borrow_stock.created_at,
            )

            # Apply same extra_unit matching if exists
            if borrow_stock.extra_unit:
                return_filters &= Q(extra_unit=borrow_stock.extra_unit)
            else:
                return_filters &= Q(extra_unit__isnull=True)

            # Get return transactions for this product after borrow date
            return_items = (
                TransactionItem.objects.filter(return_filters)
                .select_related("transaction", "extra_unit")
                .order_by("transaction__created_at")
            )

            # Sum up returned quantities and get latest return date
            for return_item in return_items:
                if return_item.extra_unit and return_item.eu_quantity_at_insert > 0:
                    returned_quantity += (
                        return_item.quantity * return_item.eu_quantity_at_insert
                    )
                else:
                    returned_quantity += return_item.quantity

                # Use the latest return date
                return_date = return_item.transaction.created_at.strftime("%Y-%m-%d")

            # Get current stock balance for this product
            stock_balance_filters = Q(product=borrow_stock.product)
            if borrow_stock.extra_unit:
                stock_balance_filters &= Q(extra_unit=borrow_stock.extra_unit)
            else:
                stock_balance_filters &= Q(extra_unit__isnull=True)

            # Calculate current stock balance (sum of all StockBalance records)
            from django.db.models import Case, DecimalField, F, Sum, When

            stock_balance_sum = StockBalance.objects.filter(
                stock_balance_filters
            ).aggregate(
                total=Sum(
                    Case(
                        When(
                            eu_quantity_at_insert__isnull=False,
                            then=F("quantity") * F("eu_quantity_at_insert"),
                        ),
                        default=F("quantity"),
                        output_field=DecimalField(max_digits=15, decimal_places=2),
                    )
                )
            )
            stock_balance = stock_balance_sum["total"] or 0

            # Calculate outstanding quantity (not yet returned)
            outstanding_quantity = borrowed_quantity - returned_quantity

            borrowed_tools_data.append(
                BorrowedToolData(
                    technician_name=technician_name,
                    tool_name=tool_name,
                    tool_code=tool_code,
                    unit_name=unit_name,
                    borrowed_quantity=borrowed_quantity,
                    borrow_date=borrow_date,
                    returned_quantity=returned_quantity,
                    return_date=return_date,
                    stock_balance=stock_balance,
                    outstanding_quantity=outstanding_quantity,
                    notes=notes,
                )
            )

        return borrowed_tools_data


############# الأصناف الراكدة والرائجة
class ProductMovementReportService:
    """Service for generating product movement reports"""

    @staticmethod
    def get_product_movement_report(
        category_ids: list[int] | None = None,  # ✅ جديد
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> list[ProductMovementData]:
        """Generate product movement report for a date range."""

        # Build date filters
        transaction_filters = Q()

        if from_date:
            transaction_filters &= Q(transaction__date__gte=from_date)
        if to_date:
            transaction_filters &= Q(transaction__date__lte=to_date)

        # ✅ إضافة فلتر المجموعات
        category_filter = Q()
        if category_ids:
            category_filter = Q(product__category_id__in=category_ids)

        # 1. الكمية الواردة من الموردين
        purchases_from_suppliers = (
            TransactionItem.objects.filter(transaction_filters)
            .filter(category_filter)  # ✅ فلتر المجموعات
            .filter(
                transaction__transaction_type=Transaction.TransactionType.IN,
                transaction__supplier__isnull=False,
            )
            .values("product_id")
            .annotate(
                purchased_quantity=Sum(
                    Case(
                        When(
                            eu_quantity_at_insert__isnull=False,
                            then=F("quantity") * F("eu_quantity_at_insert"),
                        ),
                        default=F("quantity"),
                        output_field=DecimalField(max_digits=15, decimal_places=2),
                    )
                )
            )
        )

        purchases_dict = {
            item["product_id"]: item["purchased_quantity"] or Decimal("0")
            for item in purchases_from_suppliers
        }

        # 1.1 المنتجات المصنعة (الناتج) - إضافة للوارد
        manufactured_products = (
            TransactionItem.objects.filter(transaction_filters)
            .filter(category_filter)  # ✅ فلتر المجموعات
            .filter(
                transaction__transaction_type=Transaction.TransactionType.MANUFACTURING,
                product_id=F("transaction__manufactured_product_id"),
            )
            .values("product_id")
            .annotate(
                manufactured_quantity=Sum(
                    Case(
                        When(
                            eu_quantity_at_insert__isnull=False,
                            then=F("quantity") * F("eu_quantity_at_insert"),
                        ),
                        default=F("quantity"),
                        output_field=DecimalField(max_digits=15, decimal_places=2),
                    )
                )
            )
        )

        # دمج المشتريات + المصنع
        for item in manufactured_products:
            product_id = item["product_id"]
            qty = item["manufactured_quantity"] or Decimal("0")
            purchases_dict[product_id] = (
                purchases_dict.get(product_id, Decimal("0")) + qty
            )

        # 2. الكمية الصادرة لمراكز التكلفة
        sales_to_clients = (
            TransactionItem.objects.filter(transaction_filters)
            .filter(category_filter)  # ✅ فلتر المجموعات
            .filter(
                transaction__transaction_type=Transaction.TransactionType.EXCHANGE,
            )
            .filter(
                Q(transaction__client__isnull=False)
                | Q(transaction__contract__isnull=False)
            )
            .values("product_id")
            .annotate(
                sold_quantity=Sum(
                    Case(
                        When(
                            eu_quantity_at_insert__isnull=False,
                            then=F("quantity") * F("eu_quantity_at_insert"),
                        ),
                        default=F("quantity"),
                        output_field=DecimalField(max_digits=15, decimal_places=2),
                    )
                )
            )
        )

        sales_dict = {
            item["product_id"]: item["sold_quantity"] or Decimal("0")
            for item in sales_to_clients
        }

        # 3. صافي عمليات التسوية
        adjustments_data = (
            TransactionItem.objects.filter(transaction_filters)
            .filter(category_filter)  # ✅ فلتر المجموعات
            .filter(
                transaction__transaction_type=Transaction.TransactionType.ADJUSTMENT,
                adjustment_net_difference__isnull=False,
            )
            .values("product_id")
            .annotate(net_adjustments=Sum("adjustment_net_difference"))
        )

        adjustments_dict = {
            item["product_id"]: item["net_adjustments"] or Decimal("0")
            for item in adjustments_data
        }

        # 4. الكمية المستخدمة في التصنيع
        manufactured_outputs = (
            TransactionItem.objects.filter(transaction_filters)
            .filter(category_filter)  # ✅ فلتر المجموعات
            .filter(
                transaction__transaction_type=Transaction.TransactionType.MANUFACTURING,
                product_id=F("transaction__manufactured_product_id"),
            )
            .values("product_id")
            .annotate(
                total_manufactured=Sum(
                    Case(
                        When(
                            eu_quantity_at_insert__isnull=False,
                            then=F("quantity") * F("eu_quantity_at_insert"),
                        ),
                        default=F("quantity"),
                        output_field=DecimalField(max_digits=15, decimal_places=2),
                    )
                )
            )
        )

        manufactured_qty_dict = {
            item["product_id"]: item["total_manufactured"] or Decimal("0")
            for item in manufactured_outputs
        }

        # جلب مكونات المنتجات المركبة
        from apps.inventory.models import CombinedProduct

        components_query = CombinedProduct.objects.filter(
            combined_id__in=manufactured_qty_dict.keys()
        )

        # ✅ فلتر مكونات المنتجات المركبة حسب المجموعات
        if category_ids:
            components_query = components_query.filter(
                component__category_id__in=category_ids
            )

        components = components_query.values("combined_id", "component_id", "quantity")

        # حساب المواد الخام المستخدمة
        manufacturing_dict = defaultdict(lambda: Decimal("0"))

        for comp in components:
            combined_id = comp["combined_id"]
            component_id = comp["component_id"]
            component_qty = Decimal(str(comp["quantity"]))

            manufactured_qty = manufactured_qty_dict.get(combined_id, Decimal("0"))
            used_qty = manufactured_qty * component_qty

            manufacturing_dict[component_id] += used_qty

        manufacturing_dict = dict(manufacturing_dict)

        # 5. الرصيد الحالي
        balance_query = StockBalance.objects.all()

        # ✅ فلتر الرصيد حسب المجموعات
        if category_ids:
            balance_query = balance_query.filter(product__category_id__in=category_ids)

        current_balances = balance_query.values("product_id").annotate(
            total_balance=Sum("quantity")
        )

        balances_dict = {
            item["product_id"]: item["total_balance"] or Decimal("0")
            for item in current_balances
        }

        # Get all product IDs
        product_ids = (
            set(purchases_dict.keys())
            | set(sales_dict.keys())
            | set(adjustments_dict.keys())
            | set(manufacturing_dict.keys())
            | set(balances_dict.keys())
        )

        # ✅ إضافة كل المنتجات النشطة حتى لو ما عندها حركات أو رصيد
        all_active_query = Product.objects.filter(is_active=True)
        if category_ids:
            all_active_query = all_active_query.filter(category_id__in=category_ids)
        product_ids = product_ids | set(all_active_query.values_list("id", flat=True))

        # Pre-fetch products
        products_query = Product.objects.filter(id__in=product_ids)

        # ✅ فلتر إضافي للمنتجات (للتأكد)
        if category_ids:
            products_query = products_query.filter(category_id__in=category_ids)

        products_dict = {
            p.id: p for p in products_query.select_related("unit", "category")
        }

        # Build result list
        products_data = []
        for product_id in product_ids:
            product = products_dict.get(product_id)
            if not product:
                continue

            quantity_from_suppliers = purchases_dict.get(product_id, Decimal("0"))
            quantity_to_clients = sales_dict.get(product_id, Decimal("0"))
            adjustments_net = adjustments_dict.get(product_id, Decimal("0"))
            used_in_manufacturing = manufacturing_dict.get(product_id, Decimal("0"))
            current_balance = balances_dict.get(product_id, Decimal("0"))

            # حساب نسبة الصرف والتصنيف
            if quantity_from_suppliers > 0:
                consumption_rate = (quantity_to_clients / quantity_from_suppliers) * 100
                consumption_rate_str = f"{consumption_rate:.1f}%"
                classification = "رائج" if consumption_rate >= 50 else "راكد"
            else:
                consumption_rate_str = "0.0%"
                classification = "راكد"

            products_data.append(
                ProductMovementData(
                    product_code=product.code,
                    product_name=product.name,
                    category_name=product.category.name
                    if product.category
                    else "غير محدد",
                    unit_name=product.unit.name if product.unit else "غير محدد",
                    quantity_from_suppliers=quantity_from_suppliers,
                    quantity_to_clients=quantity_to_clients,
                    adjustments_net=adjustments_net,
                    used_in_manufacturing=used_in_manufacturing,
                    current_balance=current_balance,
                    consumption_rate=consumption_rate_str,
                    classification=classification,
                )
            )

        # Sort by classification
        return sorted(
            products_data, key=lambda p: (p.classification == "راكد", p.product_name)
        )


class ExcelProductMovementReportGenerator:
    """
    Service for generating product movement Excel reports with professional styling.
    Responsible for presentation and file generation.
    """

    # Style constants
    COLOR_TITLE_BG = "1F4E78"
    COLOR_TITLE_TEXT = "FFFFFF"
    COLOR_HEADER_BG = "2E75B6"
    COLOR_HEADER_TEXT = "FFFFFF"
    COLOR_SUMMARY_BG = "70AD47"
    COLOR_SUMMARY_TEXT = "FFFFFF"
    COLOR_INFO_BG = "E7E6E6"

    # ألوان التصنيف
    COLOR_ACTIVE_BG = "C6EFCE"  # رائج - أخضر فاتح
    COLOR_SLOW_BG = "FFC7CE"  # راكد - أحمر فاتح

    def __init__(self):
        self.workbook = Workbook()
        self.sheet = self.workbook.active
        self._setup_styles()

    def generate_movement_report(
        self,
        products_data: list[ProductMovementData],
        category_names: list[str] | None = None,  # ✅ جديد
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> Workbook:
        """
        Generate complete Excel report for product movements.

        Args:
            products_data: List of product movement data
            from_date: Start date filter
            to_date: End date filter

        Returns:
            Workbook: Configured Excel workbook ready for download
        """
        self.sheet.title = "حركة الأصناف"
        self.sheet.sheet_view.rightToLeft = True  # RTL for Arabic

        # Store date range
        self.from_date = from_date
        self.to_date = to_date
        self.category_names = category_names  # ✅ جديد

        # Build report sections
        self._add_title()
        self._add_report_info()
        self._add_summary_section(products_data)
        self._add_table_header()
        self._add_products_data(products_data)
        self._add_totals(products_data)
        self._auto_adjust_columns()

        return self.workbook

    def _setup_styles(self):
        """Initialize reusable styles"""
        self.styles = {
            "title": {
                "font": Font(
                    bold=True, size=18, color=self.COLOR_TITLE_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_TITLE_BG,
                    end_color=self.COLOR_TITLE_BG,
                    fill_type="solid",
                ),
            },
            "header": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_HEADER_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_HEADER_BG,
                    end_color=self.COLOR_HEADER_BG,
                    fill_type="solid",
                ),
            },
            "info": {
                "font": Font(bold=True, size=11, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_INFO_BG,
                    end_color=self.COLOR_INFO_BG,
                    fill_type="solid",
                ),
            },
            "data": {"font": Font(size=11, name="Arial")},
            "summary": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_SUMMARY_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_SUMMARY_BG,
                    end_color=self.COLOR_SUMMARY_BG,
                    fill_type="solid",
                ),
            },
        }

        self.border_thin = Border(
            left=Side(style="thin", color="000000"),
            right=Side(style="thin", color="000000"),
            top=Side(style="thin", color="000000"),
            bottom=Side(style="thin", color="000000"),
        )

    def _add_title(self):
        """Add report title"""
        self.sheet.merge_cells("A1:K1")  # زادت من I إلى K (11 عمود)
        cell = self.sheet["A1"]
        cell.value = "📊 تقرير حركة الأصناف"
        cell.font = self.styles["title"]["font"]
        cell.fill = self.styles["title"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        self.sheet.row_dimensions[1].height = 35
        self.current_row = 3

    def _add_report_info(self):
        """Add report information section"""
        # Section header
        self.sheet.merge_cells(f"A{self.current_row}:B{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "معلومات التقرير"
        cell.font = self.styles["info"]["font"]
        cell.fill = self.styles["info"]["fill"]
        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        # Report details
        self._add_info_row("تاريخ التقرير:", datetime.now().strftime("%Y-%m-%d %H:%M"))

        if self.category_names:
            categories_text = " ، ".join(self.category_names)
            self._add_info_row("المجموعات:", categories_text)

        # Date range if provided
        if self.from_date or self.to_date:
            period = f"من {self.from_date or 'البداية'} إلى {self.to_date or 'الآن'}"
            self._add_info_row("الفترة:", period)

        self.current_row += 1

    def _add_info_row(self, label: str, value: str):
        """Add a single info row"""
        self.sheet[f"A{self.current_row}"] = label
        self.sheet[f"A{self.current_row}"].font = self.styles["info"]["font"]
        self.sheet[f"B{self.current_row}"] = value
        self.sheet[f"B{self.current_row}"].font = self.styles["data"]["font"]
        self.current_row += 1

    def _add_summary_section(self, products: list[ProductMovementData]):
        """Add summary section"""
        self.sheet.merge_cells(f"A{self.current_row}:K{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "الملخص الإحصائي"
        cell.font = self.styles["summary"]["font"]
        cell.fill = self.styles["summary"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        # Calculate statistics
        total_products = len(products)
        active_products = len([p for p in products if p.classification == "رائج"])
        slow_products = len([p for p in products if p.classification == "راكد"])

        # Add statistics
        self.sheet[f"A{self.current_row}"] = "إجمالي الأصناف:"
        self.sheet[f"B{self.current_row}"] = total_products
        self.sheet[f"C{self.current_row}"] = "أصناف رائجة:"
        self.sheet[f"D{self.current_row}"] = active_products
        self.sheet[f"E{self.current_row}"] = "أصناف راكدة:"
        self.sheet[f"F{self.current_row}"] = slow_products

        for col in ["A", "C", "E"]:
            self.sheet[f"{col}{self.current_row}"].font = Font(
                name="Arial", size=10, bold=True
            )
        for col in ["B", "D", "F"]:
            self.sheet[f"{col}{self.current_row}"].font = Font(
                name="Arial", size=10, color="2E75B6", bold=True
            )

        self.current_row += 2

    def _add_table_header(self):
        """Add products table header"""
        headers = [
            "الكود",
            "اسم الصنف",
            "الفئة",
            "الوحدة",
            "الوارد من الموردين+ تم تصنيعه ",
            "المنصرف لمراكز التكلفة",
            "صافي التسويات",  # عمود جديد
            "المستخدم في التصنيع",  # عمود جديد
            "الرصيد الحالي",
            "نسبة الصرف",
            "التصنيف",
        ]

        for col, header in enumerate(headers, start=1):
            cell = self.sheet.cell(row=self.current_row, column=col)
            cell.value = header
            cell.font = self.styles["header"]["font"]
            cell.fill = self.styles["header"]["fill"]
            cell.alignment = Alignment(
                horizontal="center", vertical="center", wrap_text=True
            )
            cell.border = self.border_thin

        self.sheet.row_dimensions[self.current_row].height = 30
        self.current_row += 1

    def _add_products_data(self, products: list[ProductMovementData]):
        """Add products data rows with classification highlighting"""
        if not products:
            # Empty state
            self.sheet.merge_cells(f"A{self.current_row}:K{self.current_row}")
            cell = self.sheet[f"A{self.current_row}"]
            cell.value = "⚠️ لا توجد بيانات للفترة المحددة"
            cell.font = Font(name="Arial", size=12, italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.sheet.row_dimensions[self.current_row].height = 30
            self.current_row += 1
            return

        for product in products:
            # Determine row fill based on classification
            if product.classification == "رائج":
                row_fill = PatternFill(
                    start_color=self.COLOR_ACTIVE_BG,
                    end_color=self.COLOR_ACTIVE_BG,
                    fill_type="solid",
                )
            else:  # راكد
                row_fill = PatternFill(
                    start_color=self.COLOR_SLOW_BG,
                    end_color=self.COLOR_SLOW_BG,
                    fill_type="solid",
                )

            # Add cells
            self._add_data_cell(1, product.product_code, "center", row_fill)
            self._add_data_cell(2, product.product_name, "right", row_fill)
            self._add_data_cell(3, product.category_name, "right", row_fill)
            self._add_data_cell(4, product.unit_name, "right", row_fill)
            self._add_data_cell(
                5,
                float(product.quantity_from_suppliers),
                "center",
                row_fill,
                "#,##0.00",
            )
            self._add_data_cell(
                6, float(product.quantity_to_clients), "center", row_fill, "#,##0.00"
            )
            # صافي التسويات - قد يكون موجب أو سالب
            self._add_data_cell(
                7,
                float(product.adjustments_net),
                "center",
                row_fill,
                "+#,##0.00;-#,##0.00;0.00",  # تنسيق يظهر + للموجب و - للسالب
            )
            self._add_data_cell(
                8,
                float(product.used_in_manufacturing),
                "center",
                row_fill,
                "#,##0.00",
            )
            self._add_data_cell(
                9, float(product.current_balance), "center", row_fill, "#,##0.00"
            )
            self._add_data_cell(10, product.consumption_rate, "center", row_fill)

            # Classification cell with bold font
            cell = self.sheet.cell(
                row=self.current_row, column=11, value=product.classification
            )
            cell.border = self.border_thin
            cell.font = Font(bold=True, size=11, name="Arial")
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.fill = row_fill

            self.sheet.row_dimensions[self.current_row].height = 22
            self.current_row += 1

    def _add_data_cell(
        self,
        col: int,
        value,
        alignment: str = "right",
        fill=None,
        number_format: str | None = None,
    ):
        """Add a single data cell with styling"""
        cell = self.sheet.cell(row=self.current_row, column=col, value=value)
        cell.border = self.border_thin
        cell.font = self.styles["data"]["font"]
        cell.alignment = Alignment(horizontal=alignment, vertical="center")

        if fill:
            cell.fill = fill
        if number_format:
            cell.number_format = number_format

    def _add_totals(self, products: list[ProductMovementData]):
        """Add totals row"""
        if not products:
            return

        self.current_row += 1

        # Merge cells for label
        self.sheet.merge_cells(f"A{self.current_row}:D{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "الإجماليات"
        cell.font = self.styles["summary"]["font"]
        cell.fill = self.styles["summary"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")

        # Calculate totals
        total_from_suppliers = sum(p.quantity_from_suppliers for p in products)
        total_to_clients = sum(p.quantity_to_clients for p in products)
        total_adjustments_net = sum(p.adjustments_net for p in products)
        total_manufacturing = sum(p.used_in_manufacturing for p in products)
        total_current = sum(p.current_balance for p in products)

        # Overall consumption rate
        if total_from_suppliers > 0:
            total_consumption = (total_to_clients / total_from_suppliers) * 100
            total_consumption_str = f"{total_consumption:.1f}%"
        else:
            total_consumption_str = "0.0%"

        # Add total cells
        totals = [
            (5, float(total_from_suppliers), "#,##0.00"),
            (6, float(total_to_clients), "#,##0.00"),
            (7, float(total_adjustments_net), "+#,##0.00;-#,##0.00;0.00"),
            (8, float(total_manufacturing), "#,##0.00"),
            (9, float(total_current), "#,##0.00"),
            (10, total_consumption_str, None),
        ]

        for col, value, num_format in totals:
            cell = self.sheet.cell(row=self.current_row, column=col, value=value)
            cell.font = self.styles["summary"]["font"]
            cell.fill = self.styles["summary"]["fill"]
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = self.border_thin
            if num_format:
                cell.number_format = num_format

        self.sheet.row_dimensions[self.current_row].height = 25

    def _auto_adjust_columns(self):
        """Auto-adjust column widths based on content"""
        for column in self.sheet.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)

            for cell in column:
                try:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                except Exception:
                    pass

            adjusted_width = min(max_length * 1.2 + 2, 40)
            adjusted_width = max(adjusted_width, 15)
            self.sheet.column_dimensions[column_letter].width = adjusted_width


###########################################
class ExcelInventoryCountReportGenerator:
    """
    Service for generating inventory count Excel reports with formulas.
    Responsible for presentation and file generation.
    """

    # Style constants
    COLOR_TITLE_BG = "D9E1F2"
    COLOR_TITLE_TEXT = "1F4E78"
    COLOR_HEADER_BG = "2E75B6"
    COLOR_HEADER_TEXT = "FFFFFF"
    COLOR_SUMMARY_BG = "70AD47"
    COLOR_SUMMARY_TEXT = "FFFFFF"
    COLOR_ROW_ALT = "F2F2F2"
    COLOR_INFO_BG = "E7E6E6"
    COLOR_INPUT_BG = "FFF2CC"  # Yellow for user input

    def __init__(self):
        self.workbook = Workbook()
        self.sheet = self.workbook.active
        self._setup_styles()

    def generate_inventory_count_report(
        self,
        inventory_data: list[InventoryCountData],
        warehouse_name: str,
        category_names: list[str] | None = None,  # ✅ قائمة أسماء
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> Workbook:
        """
        Generate complete Excel report for inventory count.

        Args:
            inventory_data: List of inventory count data
            warehouse_name: Name of the warehouse
            from_date: Start date filter
            to_date: End date filter

        Returns:
            Workbook: Configured Excel workbook ready for download
        """
        self.sheet.title = "تقرير الجرد"
        self.sheet.sheet_view.rightToLeft = True

        self.from_date = from_date
        self.to_date = to_date
        self.warehouse_name = warehouse_name
        self.category_names = category_names  # ✅ قائمة

        # Build report sections
        self._add_title()
        self._add_report_info()
        self._add_table_header()
        self.data_start_row = self.current_row  # Store for formula reference
        self._add_inventory_data(inventory_data)
        self._add_summary(inventory_data)
        self._auto_adjust_columns()

        return self.workbook

    def _setup_styles(self):
        """Initialize reusable styles"""
        self.styles = {
            "title": {
                "font": Font(
                    bold=True, size=18, color=self.COLOR_TITLE_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_TITLE_BG,
                    end_color=self.COLOR_TITLE_BG,
                    fill_type="solid",
                ),
                "border": Border(
                    left=Side(style="medium", color=self.COLOR_HEADER_BG),
                    right=Side(style="medium", color=self.COLOR_HEADER_BG),
                    top=Side(style="medium", color=self.COLOR_HEADER_BG),
                    bottom=Side(style="medium", color=self.COLOR_HEADER_BG),
                ),
            },
            "header": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_HEADER_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_HEADER_BG,
                    end_color=self.COLOR_HEADER_BG,
                    fill_type="solid",
                ),
            },
            "info": {
                "font": Font(bold=True, size=11, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_INFO_BG,
                    end_color=self.COLOR_INFO_BG,
                    fill_type="solid",
                ),
            },
            "data": {"font": Font(size=11, name="Arial")},
            "input": {
                "font": Font(size=11, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_INPUT_BG,
                    end_color=self.COLOR_INPUT_BG,
                    fill_type="solid",
                ),
            },
            "summary": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_SUMMARY_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_SUMMARY_BG,
                    end_color=self.COLOR_SUMMARY_BG,
                    fill_type="solid",
                ),
            },
        }

        self.border_thin = Border(
            left=Side(style="thin", color="000000"),
            right=Side(style="thin", color="000000"),
            top=Side(style="thin", color="000000"),
            bottom=Side(style="thin", color="000000"),
        )

    def _add_title(self):
        """Add report title"""
        self.sheet.merge_cells("A1:G1")
        cell = self.sheet["A1"]
        cell.value = "تقرير جرد المخزون"
        cell.font = self.styles["title"]["font"]
        cell.fill = self.styles["title"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[1].height = 35
        self.current_row = 3

    def _add_report_info(self):
        """Add report information section"""
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "معلومات التقرير:"
        cell.font = self.styles["info"]["font"]
        cell.fill = self.styles["info"]["fill"]
        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        self._add_info_row("تاريخ التقرير:", datetime.now().strftime("%Y-%m-%d %H:%M"))
        self._add_info_row("المستودع:", self.warehouse_name)

        # ✅ عرض المجموعات (قائمة)
        if self.category_names:
            categories_text = " ، ".join(self.category_names)
            self._add_info_row("المجموعات:", categories_text)

        if self.from_date or self.to_date:
            period = f"من {self.from_date or 'البداية'} إلى {self.to_date or 'الآن'}"
            self._add_info_row("الفترة:", period)

        self._add_info_row("الوصف:", "تقرير جرد المخزون - الرصيد الدفتري يُدخل يدوياً")
        self.current_row += 1

    def _add_info_row(self, label: str, value: str):
        """Add a single info row"""
        self.sheet[f"A{self.current_row}"] = label
        self.sheet[f"A{self.current_row}"].font = self.styles["info"]["font"]
        self.sheet[f"B{self.current_row}"] = value
        self.sheet[f"B{self.current_row}"].font = self.styles["data"]["font"]
        self.current_row += 1

    def _add_table_header(self):
        """Add inventory table header"""
        headers = [
            "#",
            "اسم الصنف",
            "الكود",
            "الوحدة",
            "الرصيد الدفتري",
            "الرصيد الفعلي",
            "فرق الكمية",
        ]

        for col, header in enumerate(headers, start=1):
            cell = self.sheet.cell(row=self.current_row, column=col)
            cell.value = header
            cell.font = self.styles["header"]["font"]
            cell.fill = self.styles["header"]["fill"]
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = self.border_thin

        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

    def _add_inventory_data(self, inventory_data: list[InventoryCountData]):
        """Add inventory data rows with formulas"""
        for idx, item in enumerate(inventory_data, start=1):
            # Alternate row colors
            row_fill = (
                PatternFill(
                    start_color=self.COLOR_ROW_ALT,
                    end_color=self.COLOR_ROW_ALT,
                    fill_type="solid",
                )
                if idx % 2 == 0
                else None
            )

            # Column A: Index
            self._add_data_cell(1, idx, "center", row_fill)

            # Column B: Product name
            self._add_data_cell(2, item.product_name, "right", row_fill)

            # Column C: Product code
            self._add_data_cell(3, item.product_code, "center", row_fill)

            # Column D: Unit
            self._add_data_cell(4, item.unit_name, "right", row_fill)

            # Column E: Book balance (empty - user input) with yellow background
            cell = self.sheet.cell(row=self.current_row, column=5, value="")
            cell.border = self.border_thin
            cell.font = self.styles["input"]["font"]
            cell.fill = self.styles["input"]["fill"]
            cell.alignment = Alignment(horizontal="center")
            cell.number_format = "#,##0"

            # Column F: Actual balance
            self._add_data_cell(6, item.actual_balance, "center", row_fill, "#,##0")

            # Column G: Difference (formula: F - E)
            # الرصيد الفعلي - الرصيد الدفتري
            cell = self.sheet.cell(
                row=self.current_row,
                column=7,
                value=f"=F{self.current_row}-E{self.current_row}",
            )
            cell.border = self.border_thin
            cell.font = self.styles["data"]["font"]
            cell.alignment = Alignment(horizontal="center")
            cell.number_format = "#,##0"
            if row_fill:
                cell.fill = row_fill

            self.sheet.row_dimensions[self.current_row].height = 20
            self.current_row += 1

    def _add_data_cell(
        self,
        col: int,
        value,
        alignment: str = "right",
        fill=None,
        number_format: str | None = None,
    ):
        """Add a single data cell with styling"""
        cell = self.sheet.cell(row=self.current_row, column=col, value=value)
        cell.border = self.border_thin
        cell.font = self.styles["data"]["font"]
        cell.alignment = Alignment(horizontal=alignment)

        if fill:
            cell.fill = fill
        if number_format:
            cell.number_format = number_format

    def _add_summary(self, inventory_data: list[InventoryCountData]):
        """Add summary section"""
        self.current_row += 1

        # Summary header
        self.sheet.merge_cells(f"A{self.current_row}:G{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "الملخص"
        cell.font = self.styles["summary"]["font"]
        cell.fill = self.styles["summary"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[self.current_row].height = 30
        self.current_row += 1

        # Calculate summary statistics
        total_items = len(inventory_data)
        total_actual = sum(item.actual_balance for item in inventory_data)

        # Summary rows
        self._add_summary_row("إجمالي الأصناف:", total_items)
        self._add_summary_row("إجمالي الرصيد الفعلي:", total_actual, "#,##0")

        # Add note about book balance
        self.current_row += 1
        note_cell = self.sheet[f"A{self.current_row}"]
        note_cell.value = "ملاحظة: الرصيد الدفتري (الخلايا الصفراء) يُدخل يدوياً، وفرق الكمية يحسب تلقائياً"
        note_cell.font = Font(italic=True, size=10, name="Arial")
        note_cell.alignment = Alignment(horizontal="right")
        self.sheet.merge_cells(f"A{self.current_row}:G{self.current_row}")

    def _add_summary_row(self, label: str, value, number_format: str | None = None):
        """Add a single summary row"""
        self.sheet[f"A{self.current_row}"] = label
        self.sheet[f"A{self.current_row}"].font = self.styles["info"]["font"]

        cell = self.sheet[f"B{self.current_row}"]
        cell.value = value
        cell.font = Font(bold=True, size=11, color=self.COLOR_SUMMARY_BG, name="Arial")
        if number_format:
            cell.number_format = number_format

        self.current_row += 1

    def _auto_adjust_columns(self):
        """Auto-adjust column widths based on content"""
        for column in self.sheet.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)

            for cell in column:
                try:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                except Exception:
                    pass

            adjusted_width = min(max_length + 4, 40)
            self.sheet.column_dimensions[column_letter].width = adjusted_width


class ExcelBorrowedToolsReportGenerator:
    """
    Service for generating borrowed tools Excel reports with professional styling.
    Responsible for presentation and file generation.
    """

    # Style constants
    COLOR_TITLE_BG = "D9E1F2"
    COLOR_TITLE_TEXT = "1F4E78"
    COLOR_HEADER_BG = "2E75B6"
    COLOR_HEADER_TEXT = "FFFFFF"
    COLOR_SUMMARY_BG = "70AD47"
    COLOR_SUMMARY_TEXT = "FFFFFF"
    COLOR_ROW_ALT = "F2F2F2"
    COLOR_INFO_BG = "E7E6E6"

    def __init__(self):
        self.workbook = Workbook()
        self.sheet = self.workbook.active
        self._setup_styles()

    def generate_borrowed_tools_report(
        self,
        borrowed_tools_data: list[BorrowedToolData],
        warehouse_name: str | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> Workbook:
        """
        Generate complete Excel report for borrowed tools.

        Args:
            borrowed_tools_data: List of borrowed tools data
            warehouse_name: Optional warehouse name to filter by
            from_date: Start date filter
            to_date: End date filter

        Returns:
            Workbook: Configured Excel workbook ready for download
        """
        self.sheet.title = "تقرير الأدوات المستعارة"
        self.sheet.sheet_view.rightToLeft = True  # RTL for Arabic

        # Store parameters
        self.warehouse_name = warehouse_name
        self.from_date = from_date
        self.to_date = to_date

        # Build report sections
        self._add_title()
        self._add_report_info()
        self._add_table_header()
        self._add_borrowed_tools_data(borrowed_tools_data)
        self._add_summary(borrowed_tools_data)
        self._auto_adjust_columns()

        return self.workbook

    def _setup_styles(self):
        """Initialize reusable styles"""
        self.styles = {
            "title": {
                "font": Font(
                    bold=True, size=18, color=self.COLOR_TITLE_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_TITLE_BG,
                    end_color=self.COLOR_TITLE_BG,
                    fill_type="solid",
                ),
                "border": Border(
                    left=Side(style="medium", color=self.COLOR_HEADER_BG),
                    right=Side(style="medium", color=self.COLOR_HEADER_BG),
                    top=Side(style="medium", color=self.COLOR_HEADER_BG),
                    bottom=Side(style="medium", color=self.COLOR_HEADER_BG),
                ),
            },
            "header": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_HEADER_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_HEADER_BG,
                    end_color=self.COLOR_HEADER_BG,
                    fill_type="solid",
                ),
            },
            "info": {
                "font": Font(bold=True, size=11, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_INFO_BG,
                    end_color=self.COLOR_INFO_BG,
                    fill_type="solid",
                ),
            },
            "data": {"font": Font(size=11, name="Arial")},
            "summary": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_SUMMARY_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_SUMMARY_BG,
                    end_color=self.COLOR_SUMMARY_BG,
                    fill_type="solid",
                ),
            },
        }

        self.border_thin = Border(
            left=Side(style="thin", color="000000"),
            right=Side(style="thin", color="000000"),
            top=Side(style="thin", color="000000"),
            bottom=Side(style="thin", color="000000"),
        )

    def _add_title(self):
        """Add report title"""
        self.sheet.merge_cells("A1:K1")
        cell = self.sheet["A1"]
        cell.value = "تقرير الأدوات المستعارة"
        cell.font = self.styles["title"]["font"]
        cell.fill = self.styles["title"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[1].height = 35
        self.current_row = 3

    def _add_report_info(self):
        """Add report information section"""
        # Section header
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "معلومات التقرير:"
        cell.font = self.styles["info"]["font"]
        cell.fill = self.styles["info"]["fill"]
        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        # Report details
        self._add_info_row("تاريخ التقرير:", datetime.now().strftime("%Y-%m-%d %H:%M"))

        # Warehouse if provided
        if self.warehouse_name:
            self._add_info_row("المستودع:", self.warehouse_name)

        # Date range if provided
        if self.from_date or self.to_date:
            period = f"من {self.from_date or 'البداية'} إلى {self.to_date or 'الآن'}"
            self._add_info_row("الفترة:", period)

        self._add_info_row("الوصف:", "تقرير شامل عن الأدوات المستعارة من الفنيين")

        self.current_row += 1

    def _add_info_row(self, label: str, value: str):
        """Add a single info row"""
        self.sheet[f"A{self.current_row}"] = label
        self.sheet[f"A{self.current_row}"].font = self.styles["info"]["font"]
        self.sheet[f"B{self.current_row}"] = value
        self.sheet[f"B{self.current_row}"].font = self.styles["data"]["font"]
        self.current_row += 1

    def _add_table_header(self):
        """Add borrowed tools table header"""
        headers = [
            "#",
            "اسم الفني",
            "الأداة المستعارة",
            "الوحدة",
            "الكمية المستعارة",
            "تاريخ الاستعارة",
            "الكمية المسلمة",
            "تاريخ التسليم",
            "الرصيد في المخزون",
            "الكمية المستحقة",
            "ملاحظات",
        ]

        for col, header in enumerate(headers, start=1):
            cell = self.sheet.cell(row=self.current_row, column=col)
            cell.value = header
            cell.font = self.styles["header"]["font"]
            cell.fill = self.styles["header"]["fill"]
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = self.border_thin

        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

    def _add_borrowed_tools_data(self, borrowed_tools: list[BorrowedToolData]):
        """Add borrowed tools data rows with alternating colors"""
        for idx, tool in enumerate(borrowed_tools, start=1):
            # Alternate row colors
            row_fill = (
                PatternFill(
                    start_color=self.COLOR_ROW_ALT,
                    end_color=self.COLOR_ROW_ALT,
                    fill_type="solid",
                )
                if idx % 2 == 0
                else None
            )

            # Add cells
            self._add_data_cell(1, idx, "center", row_fill)
            self._add_data_cell(2, tool.technician_name, "right", row_fill)
            self._add_data_cell(
                3, f"{tool.tool_name} ({tool.tool_code})", "right", row_fill
            )
            self._add_data_cell(4, tool.unit_name, "right", row_fill)
            self._add_data_cell(5, tool.borrowed_quantity, "center", row_fill, "#,##0")
            self._add_data_cell(6, tool.borrow_date, "center", row_fill)
            self._add_data_cell(7, tool.returned_quantity, "center", row_fill, "#,##0")
            self._add_data_cell(
                8, tool.return_date if tool.return_date else "-", "center", row_fill
            )
            self._add_data_cell(9, tool.stock_balance, "center", row_fill, "#,##0")
            self._add_data_cell(
                10, tool.outstanding_quantity, "center", row_fill, "#,##0"
            )
            self._add_data_cell(11, tool.notes, "right", row_fill)

            self.sheet.row_dimensions[self.current_row].height = 20
            self.current_row += 1

    def _add_data_cell(
        self,
        col: int,
        value,
        alignment: str = "right",
        fill=None,
        number_format: str | None = None,
    ):
        """Add a single data cell with styling"""
        cell = self.sheet.cell(row=self.current_row, column=col, value=value)
        cell.border = self.border_thin
        cell.font = self.styles["data"]["font"]
        cell.alignment = Alignment(horizontal=alignment)

        if fill:
            cell.fill = fill
        if number_format:
            cell.number_format = number_format

    def _add_summary(self, borrowed_tools: list[BorrowedToolData]):
        """Add summary section"""
        self.current_row += 1

        # Summary header
        self.sheet.merge_cells(f"A{self.current_row}:K{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "الملخص"
        cell.font = self.styles["summary"]["font"]
        cell.fill = self.styles["summary"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[self.current_row].height = 30
        self.current_row += 1

        # Calculate summary statistics
        total_records = len(borrowed_tools)
        total_borrowed = sum(t.borrowed_quantity for t in borrowed_tools)
        total_returned = sum(t.returned_quantity for t in borrowed_tools)
        total_outstanding = sum(t.outstanding_quantity for t in borrowed_tools)

        # Calculate unique stock balance per product (avoid counting same product multiple times)
        # Group by tool_name and unit to get unique products
        unique_products = {}
        for tool in borrowed_tools:
            # Create unique key: tool_name + unit_name
            key = f"{tool.tool_name}|{tool.unit_name}"
            if key not in unique_products:
                unique_products[key] = tool.stock_balance

        total_stock = sum(unique_products.values())

        # Summary rows
        self._add_summary_row("إجمالي السجلات:", total_records)
        self._add_summary_row("إجمالي الكمية المستعارة:", total_borrowed, "#,##0")
        self._add_summary_row("إجمالي الكمية المسلمة:", total_returned, "#,##0")
        self._add_summary_row("إجمالي الرصيد في المخزون:", total_stock, "#,##0")
        self._add_summary_row("إجمالي الكمية المستحقة:", total_outstanding, "#,##0")

    def _add_summary_row(self, label: str, value, number_format: str | None = None):
        """Add a single summary row"""
        self.sheet[f"A{self.current_row}"] = label
        self.sheet[f"A{self.current_row}"].font = self.styles["info"]["font"]

        cell = self.sheet[f"B{self.current_row}"]
        cell.value = value
        cell.font = Font(bold=True, size=11, color=self.COLOR_SUMMARY_BG, name="Arial")
        if number_format:
            cell.number_format = number_format

        self.current_row += 1

    def _auto_adjust_columns(self):
        """Auto-adjust column widths based on content"""
        for column in self.sheet.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)

            for cell in column:
                try:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                except Exception:
                    pass

            adjusted_width = min(max_length + 4, 40)
            self.sheet.column_dimensions[column_letter].width = adjusted_width


class ExcelPriceReportGenerator:
    """
    Service for generating price Excel reports with professional styling.
    Responsible for presentation and file generation.
    """

    # Style constants
    COLOR_TITLE_BG = "D9E1F2"
    COLOR_TITLE_TEXT = "1F4E78"
    COLOR_HEADER_BG = "2E75B6"
    COLOR_HEADER_TEXT = "FFFFFF"
    COLOR_SUMMARY_BG = "70AD47"
    COLOR_SUMMARY_TEXT = "FFFFFF"
    COLOR_ROW_ALT = "F2F2F2"
    COLOR_INFO_BG = "E7E6E6"

    def __init__(self):
        self.workbook = Workbook()
        self.sheet = self.workbook.active
        self._setup_styles()

    def generate_price_report(
        self, products_data: list[ProductPriceData], product_name: str | None = None
    ) -> Workbook:
        """
        Generate complete Excel report for product prices.

        Args:
            products_data: List of product price data
            product_name: Optional product name for single-product reports

        Returns:
            Workbook: Configured Excel workbook ready for download
        """
        self.sheet.title = "تقرير الأسعار"
        self.sheet.sheet_view.rightToLeft = True  # RTL for Arabic

        # Store product_name for use in title and info sections
        self.product_name = product_name

        # Build report sections
        self._add_title()
        self._add_report_info()
        self._add_table_header()
        self._add_products_data(products_data)
        self._add_summary(products_data)
        self._auto_adjust_columns()

        return self.workbook

    def _setup_styles(self):
        """Initialize reusable styles"""
        self.styles = {
            "title": {
                "font": Font(
                    bold=True, size=18, color=self.COLOR_TITLE_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_TITLE_BG,
                    end_color=self.COLOR_TITLE_BG,
                    fill_type="solid",
                ),
                "border": Border(
                    left=Side(style="medium", color=self.COLOR_HEADER_BG),
                    right=Side(style="medium", color=self.COLOR_HEADER_BG),
                    top=Side(style="medium", color=self.COLOR_HEADER_BG),
                    bottom=Side(style="medium", color=self.COLOR_HEADER_BG),
                ),
            },
            "header": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_HEADER_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_HEADER_BG,
                    end_color=self.COLOR_HEADER_BG,
                    fill_type="solid",
                ),
            },
            "info": {
                "font": Font(bold=True, size=11, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_INFO_BG,
                    end_color=self.COLOR_INFO_BG,
                    fill_type="solid",
                ),
            },
            "data": {"font": Font(size=11, name="Arial")},
            "summary": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_SUMMARY_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_SUMMARY_BG,
                    end_color=self.COLOR_SUMMARY_BG,
                    fill_type="solid",
                ),
            },
        }

        self.border_thin = Border(
            left=Side(style="thin", color="000000"),
            right=Side(style="thin", color="000000"),
            top=Side(style="thin", color="000000"),
            bottom=Side(style="thin", color="000000"),
        )

    def _add_title(self):
        """Add report title"""
        self.sheet.merge_cells("A1:I1")
        cell = self.sheet["A1"]

        # Customize title based on whether it's for a specific product or all products
        if self.product_name:
            cell.value = f"تقرير الأسعار للصنف {self.product_name}"
        else:
            cell.value = "تقرير الأسعار العام"

        cell.font = self.styles["title"]["font"]
        cell.fill = self.styles["title"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[1].height = 35
        self.current_row = 3

    def _add_report_info(self):
        """Add report information section"""
        # Section header
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "معلومات التقرير:"
        cell.font = self.styles["info"]["font"]
        cell.fill = self.styles["info"]["fill"]
        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        # Report details
        self._add_info_row("تاريخ التقرير:", datetime.now().strftime("%Y-%m-%d %H:%M"))

        # Customize description based on whether it's for a specific product or all products
        if self.product_name:
            description = f"تقرير الأسعار الشامل للصنف {self.product_name}"
        else:
            description = "تقرير شامل عن أسعار شراء المنتجات"

        self._add_info_row("الوصف:", description)

        self.current_row += 1

    def _add_info_row(self, label: str, value: str):
        """Add a single info row"""
        self.sheet[f"A{self.current_row}"] = label
        self.sheet[f"A{self.current_row}"].font = self.styles["info"]["font"]
        self.sheet[f"B{self.current_row}"] = value
        self.sheet[f"B{self.current_row}"].font = self.styles["data"]["font"]
        self.current_row += 1

    def _add_table_header(self):
        """Add products table header"""
        headers = [
            "#",
            "اسم الصنف",
            "الكود",
            "الوحدة",
            "أقل سعر شراء",
            "أعلى سعر شراء",
            "متوسط سعر الشراء",
            "آخر سعر شراء",
            "المورد",
        ]

        for col, header in enumerate(headers, start=1):
            cell = self.sheet.cell(row=self.current_row, column=col)
            cell.value = header
            cell.font = self.styles["header"]["font"]
            cell.fill = self.styles["header"]["fill"]
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = self.border_thin

        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

    def _add_products_data(self, products: list[ProductPriceData]):
        """Add products data rows with alternating colors"""
        for idx, product in enumerate(products, start=1):
            # Alternate row colors
            row_fill = (
                PatternFill(
                    start_color=self.COLOR_ROW_ALT,
                    end_color=self.COLOR_ROW_ALT,
                    fill_type="solid",
                )
                if idx % 2 == 0
                else None
            )

            # Add cells
            self._add_data_cell(1, idx, "center", row_fill)
            self._add_data_cell(2, product.product_name, "right", row_fill)
            self._add_data_cell(3, product.product_code, "center", row_fill)
            self._add_data_cell(4, product.unit_name, "right", row_fill)
            self._add_data_cell(
                5, float(product.min_price), "center", row_fill, "#,##0.00"
            )
            self._add_data_cell(
                6, float(product.max_price), "center", row_fill, "#,##0.00"
            )
            self._add_data_cell(
                7, float(product.avg_price), "center", row_fill, "#,##0.00"
            )
            self._add_data_cell(
                8, float(product.last_price), "center", row_fill, "#,##0.00"
            )
            self._add_data_cell(9, product.supplier_name, "right", row_fill)

            self.sheet.row_dimensions[self.current_row].height = 20
            self.current_row += 1

    def _add_data_cell(
        self,
        col: int,
        value,
        alignment: str = "right",
        fill=None,
        number_format: str | None = None,
    ):
        """Add a single data cell with styling"""
        cell = self.sheet.cell(row=self.current_row, column=col, value=value)
        cell.border = self.border_thin
        cell.font = self.styles["data"]["font"]
        cell.alignment = Alignment(horizontal=alignment)

        if fill:
            cell.fill = fill
        if number_format:
            cell.number_format = number_format

    def _add_summary(self, products: list[ProductPriceData]):
        """Add summary section"""
        self.current_row += 1

        # Summary header
        self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "الملخص"
        cell.font = self.styles["summary"]["font"]
        cell.fill = self.styles["summary"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[self.current_row].height = 30
        self.current_row += 1

        # Calculate summary statistics
        total_products = len(products)
        if total_products > 0:
            overall_min = min(p.min_price for p in products)
            overall_max = max(p.max_price for p in products)
            overall_avg = sum(p.avg_price for p in products) / total_products
        else:
            overall_min = overall_max = overall_avg = Decimal("0.00")

        # Summary rows
        self._add_summary_row("إجمالي المنتجات:", total_products)
        self._add_summary_row("أقل سعر عام:", float(overall_min), "#,##0.00")
        self._add_summary_row("أعلى سعر عام:", float(overall_max), "#,##0.00")
        self._add_summary_row("متوسط الأسعار العام:", float(overall_avg), "#,##0.00")

    def _add_summary_row(self, label: str, value, number_format: str | None = None):
        """Add a single summary row"""
        self.sheet[f"A{self.current_row}"] = label
        self.sheet[f"A{self.current_row}"].font = self.styles["info"]["font"]

        cell = self.sheet[f"B{self.current_row}"]
        cell.value = value
        cell.font = Font(bold=True, size=11, color=self.COLOR_SUMMARY_BG, name="Arial")
        if number_format:
            cell.number_format = number_format

        self.current_row += 1

    def _auto_adjust_columns(self):
        """Auto-adjust column widths based on content"""
        for column in self.sheet.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)

            for cell in column:
                try:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                except Exception:
                    pass

            adjusted_width = min(max_length + 4, 40)
            self.sheet.column_dimensions[column_letter].width = adjusted_width


######################## تقرير تفصيلي عن الحركة
class TransactionDetailReportService:
    """
    Service for generating detailed transaction reports.
    Includes transaction items and linked transaction details.
    """

    @classmethod
    def get_transaction_detail_report(
        cls, transaction_id: int
    ) -> TransactionDetailData:
        """
        Get detailed report for a specific transaction.
        """
        # Fetch transaction with related data
        transaction = (
            Transaction.objects.select_related(
                "created_by",
                "linked_transaction",
                "source_warehouse",
                "target_warehouse",
                "supplier",
                "manufactured_product",
            )
            .prefetch_related(
                "stock_transaction_items__product__unit",
                "stock_transaction_items__extra_unit",
            )
            .get(id=transaction_id)
        )

        # Build transaction items
        transaction_items = cls._build_transaction_items(transaction)

        # Build linked transaction data if exists
        linked_transaction_data = None
        if transaction.linked_transaction:
            linked_transaction_data = cls._build_linked_transaction_data(
                transaction.linked_transaction
            )

        # ✅ تحديد المستودع حسب نوع الحركة
        warehouse_name = cls._determine_warehouse_name(transaction)

        # تحديد نوع التسوية
        adjustment_type_display = None
        if transaction.transaction_type == Transaction.TransactionType.ADJUSTMENT:
            if transaction.adjustment_type == Transaction.AdjustmentType.POSITIVE:
                adjustment_type_display = "زيادة"
            else:
                adjustment_type_display = "نقصان"

        return TransactionDetailData(
            transaction_id=transaction.id,
            reference_number=transaction.reference_number,
            transaction_type=transaction.get_transaction_type_display(),
            date=transaction.date.strftime("%Y-%m-%d"),
            created_by=transaction.created_by.full_name
            if transaction.created_by
            else None,
            note=transaction.note,
            invoice_number=transaction.invoice_number,
            supplier_name=transaction.supplier.name if transaction.supplier else None,
            manufactured_product_name=transaction.manufactured_product.name
            if transaction.manufactured_product
            else None,
            warehouse_name=warehouse_name,
            adjustment_type_display=adjustment_type_display,
            items=transaction_items,
            linked_transaction=linked_transaction_data,
        )

    @classmethod
    def _determine_warehouse_name(cls, transaction: Transaction) -> str | None:
        """
        تحديد اسم المستودع حسب نوع الحركة.

        - OUT (إخراج/مناقلة): المستودع المصدر
        - IN (إدخال): المستودع الهدف
        - EXCHANGE (صرف): المستودع المصدر
        - BORROW (استعارة): المستودع المصدر
        - RETURN (إرجاع): المستودع الهدف
        - ADJUSTMENT (تسوية): المستودع الهدف أو المصدر
        - MANUFACTURING (تصنيع): المستودع الهدف
        """
        trans_type = transaction.transaction_type

        # حركات الإخراج - نستخدم المستودع المصدر
        if trans_type in [
            Transaction.TransactionType.OUT,
            Transaction.TransactionType.EXCHANGE,
            Transaction.TransactionType.BORROW,
        ]:
            if transaction.source_warehouse:
                return transaction.source_warehouse.name

        # حركات الإدخال - نستخدم المستودع الهدف
        elif trans_type in [
            Transaction.TransactionType.IN,
            Transaction.TransactionType.RETURN,
            Transaction.TransactionType.MANUFACTURING,
        ]:
            if transaction.target_warehouse:
                return transaction.target_warehouse.name

        # التسوية - نستخدم الموجود
        elif trans_type == Transaction.TransactionType.ADJUSTMENT:
            if transaction.target_warehouse:
                return transaction.target_warehouse.name
            elif transaction.source_warehouse:
                return transaction.source_warehouse.name

        # fallback
        if transaction.target_warehouse:
            return transaction.target_warehouse.name
        elif transaction.source_warehouse:
            return transaction.source_warehouse.name

        return None

    @classmethod
    def _build_transaction_items(
        cls, transaction: Transaction
    ) -> list[TransactionItemDetailData]:
        """Build list of transaction items with unit formatting"""
        items = []

        for item in transaction.stock_transaction_items.all():
            # ✅ للتسوية: استخدام adjustment_net_difference
            if transaction.transaction_type == Transaction.TransactionType.ADJUSTMENT:
                if item.adjustment_net_difference is not None:
                    quantity = item.adjustment_net_difference
                else:
                    quantity = Decimal("0")
                unit = item.product.unit.name
            else:
                # لباقي الحركات
                quantity = item.quantity
                if item.extra_unit:
                    total_in_main_unit = item.quantity * item.eu_quantity_at_insert
                    unit = f"{item.extra_unit.name} ({total_in_main_unit} {item.product.unit.name})"
                else:
                    unit = item.product.unit.name

            items.append(
                TransactionItemDetailData(
                    product_name=item.product.name,
                    product_code=item.product.code,
                    unit=unit,
                    quantity=quantity,
                )
            )

        return items

    @classmethod
    def _build_linked_transaction_data(
        cls, linked_transaction: Transaction
    ) -> LinkedTransactionDetailData:
        """Build linked transaction data with items"""
        linked_items = cls._build_transaction_items(linked_transaction)

        return LinkedTransactionDetailData(
            transaction_id=linked_transaction.id,
            reference_number=linked_transaction.reference_number,
            transaction_type=linked_transaction.get_transaction_type_display(),
            items=linked_items,
        )


class ExcelTransactionDetailReportGenerator:
    """
    Professional Excel report generator for transaction details.
    Features modern styling, colors, and RTL support.
    """

    # Professional Color Palette
    COLOR_PRIMARY = "2C3E50"  # Dark Blue-Gray (title)
    COLOR_SECONDARY = "34495E"  # Lighter Blue-Gray
    COLOR_ACCENT = "3498DB"  # Bright Blue (headers)
    COLOR_SUCCESS = "27AE60"  # Green
    COLOR_WARNING = "E67E22"  # Orange (linked transactions)
    COLOR_INFO = "ECF0F1"  # Very Light Gray (info rows)
    COLOR_INFO_DARK = "BDC3C7"  # Medium Gray
    COLOR_WHITE = "FFFFFF"
    COLOR_ALTERNATE = "F8F9FA"  # Alternate row color
    COLOR_BORDER = "95A5A6"  # Border gray
    COLOR_NO_ITEMS = "FFF3CD"  # Warning yellow for empty

    def __init__(self, transaction_data: TransactionDetailData):
        """
        Initialize generator with transaction data.

        Args:
            transaction_data: TransactionDetailData to generate report from
        """
        self.transaction_data = transaction_data
        self.workbook = Workbook()
        self.sheet = self.workbook.active
        self.sheet.title = "تفاصيل الحركة"

        # Set RTL
        self.sheet.sheet_view.rightToLeft = True

        self.current_row = 1

        # Define styles
        self._setup_styles()

    def _setup_styles(self):
        """Setup professional reusable styles"""
        # Thick border for emphasis
        thick_border = Border(
            left=Side(style="medium", color=self.COLOR_BORDER),
            right=Side(style="medium", color=self.COLOR_BORDER),
            top=Side(style="medium", color=self.COLOR_BORDER),
            bottom=Side(style="medium", color=self.COLOR_BORDER),
        )

        # Thin border for tables
        thin_border = Border(
            left=Side(style="thin", color=self.COLOR_BORDER),
            right=Side(style="thin", color=self.COLOR_BORDER),
            top=Side(style="thin", color=self.COLOR_BORDER),
            bottom=Side(style="thin", color=self.COLOR_BORDER),
        )

        self.styles = {
            "title": {
                "font": Font(bold=True, size=18, color=self.COLOR_WHITE, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_PRIMARY,
                    end_color=self.COLOR_PRIMARY,
                    fill_type="solid",
                ),
                "border": thick_border,
                "alignment": Alignment(
                    horizontal="center", vertical="center", wrap_text=True
                ),
            },
            "section_title": {
                "font": Font(
                    bold=True, size=14, color=self.COLOR_PRIMARY, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_INFO,
                    end_color=self.COLOR_INFO,
                    fill_type="solid",
                ),
                "border": thin_border,
                "alignment": Alignment(
                    horizontal="center", vertical="center", wrap_text=True
                ),
            },
            "header": {
                "font": Font(bold=True, size=12, color=self.COLOR_WHITE, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_ACCENT,
                    end_color=self.COLOR_ACCENT,
                    fill_type="solid",
                ),
                "border": thin_border,
                "alignment": Alignment(
                    horizontal="center", vertical="center", wrap_text=True
                ),
            },
            "linked_header": {
                "font": Font(bold=True, size=12, color=self.COLOR_WHITE, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_WARNING,
                    end_color=self.COLOR_WARNING,
                    fill_type="solid",
                ),
                "border": thin_border,
                "alignment": Alignment(
                    horizontal="center", vertical="center", wrap_text=True
                ),
            },
            "info_label": {
                "font": Font(
                    bold=True, size=11, color=self.COLOR_PRIMARY, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_INFO_DARK,
                    end_color=self.COLOR_INFO_DARK,
                    fill_type="solid",
                ),
                "border": thin_border,
                "alignment": Alignment(horizontal="right", vertical="center"),
            },
            "info_value": {
                "font": Font(size=11, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_WHITE,
                    end_color=self.COLOR_WHITE,
                    fill_type="solid",
                ),
                "border": thin_border,
                "alignment": Alignment(horizontal="right", vertical="center"),
            },
            "cell": {
                "font": Font(size=11, name="Arial"),
                "border": thin_border,
                "alignment": Alignment(horizontal="center", vertical="center"),
            },
            "cell_alternate": {
                "font": Font(size=11, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_ALTERNATE,
                    end_color=self.COLOR_ALTERNATE,
                    fill_type="solid",
                ),
                "border": thin_border,
                "alignment": Alignment(horizontal="center", vertical="center"),
            },
            "no_items": {
                "font": Font(
                    italic=True, size=11, color=self.COLOR_PRIMARY, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_NO_ITEMS,
                    end_color=self.COLOR_NO_ITEMS,
                    fill_type="solid",
                ),
                "border": thin_border,
                "alignment": Alignment(horizontal="center", vertical="center"),
            },
        }

    def generate(self) -> bytes:
        """
        Generate Excel file and return as bytes.

        Returns:
            bytes: Excel file content
        """
        # Add report title
        self._add_title()
        self.current_row += 1

        # Add transaction info card
        self._add_transaction_info_card()
        self.current_row += 2

        # Add transaction items table
        self._add_items_table(
            title="📦 عناصر الحركة",
            items=self.transaction_data.items,
            use_linked_style=False,
        )

        # Add linked transaction if exists
        if self.transaction_data.linked_transaction:
            self.current_row += 1
            self._add_linked_transaction_section()

        # Auto-adjust column widths
        self._auto_adjust_columns()

        # Save to bytes
        from io import BytesIO

        excel_file = BytesIO()
        self.workbook.save(excel_file)
        excel_file.seek(0)
        return excel_file.getvalue()

    def _add_title(self):
        """Add professional report title with icon"""
        # Merge cells for title (A to E for wider display)
        self.sheet.merge_cells(f"A{self.current_row}:E{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "📄 تقرير تفصيلي عن الحركة"
        cell.font = self.styles["title"]["font"]
        cell.fill = self.styles["title"]["fill"]
        cell.alignment = self.styles["title"]["alignment"]
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[self.current_row].height = 35
        self.current_row += 1

    def _add_transaction_info_card(self):
        """Add transaction information in a professional card layout"""
        data = self.transaction_data

        info_rows = [
            ("📅 التاريخ", data.date),
            ("🔢 رقم الحركة", data.reference_number),
            ("📋 نوع الحركة", data.transaction_type),
        ]

        # ✅ إضافة نوع التسوية إذا كانت تسوية
        if data.adjustment_type_display:
            info_rows.append(("📊 نوع التسوية", data.adjustment_type_display))

        # ✅ إضافة المستودع
        if data.warehouse_name:
            info_rows.append(("🏪 المستودع", data.warehouse_name))

        info_rows.extend(
            [
                ("👤 المستخدم", data.created_by or "غير محدد"),
                ("📝 الملاحظة", data.note or "لا توجد ملاحظات"),
                ("🧾 رقم الفاتورة", data.invoice_number or "غير محدد"),
            ]
        )

        # Add supplier name if exists (for IN transactions)
        if data.supplier_name:
            info_rows.insert(3, ("🏢 المورد", data.supplier_name))

        # Add manufactured product if exists (for MANUFACTURING transactions)
        if data.manufactured_product_name:
            insert_index = 4 if data.supplier_name else 3
            info_rows.insert(
                insert_index, ("🏭 المنتج المُصنَّع", data.manufactured_product_name)
            )

        # Add linked transaction reference if exists
        if data.linked_transaction:
            linked_info = (
                f"{data.linked_transaction.reference_number} "
                f"({data.linked_transaction.transaction_type})"
            )
            info_rows.append(("🔗 مرتبطة بحركة", linked_info))

        for label, value in info_rows:
            # Label cell (columns A-B)
            self.sheet.merge_cells(f"A{self.current_row}:B{self.current_row}")
            label_cell = self.sheet[f"A{self.current_row}"]
            label_cell.value = label
            label_cell.font = self.styles["info_label"]["font"]
            label_cell.fill = self.styles["info_label"]["fill"]
            label_cell.alignment = self.styles["info_label"]["alignment"]
            label_cell.border = self.styles["info_label"]["border"]

            # Value cell (columns C-E)
            self.sheet.merge_cells(f"C{self.current_row}:E{self.current_row}")
            value_cell = self.sheet[f"C{self.current_row}"]
            value_cell.value = value
            value_cell.font = self.styles["info_value"]["font"]
            value_cell.fill = self.styles["info_value"]["fill"]
            value_cell.alignment = self.styles["info_value"]["alignment"]
            value_cell.border = self.styles["info_value"]["border"]

            self.sheet.row_dimensions[self.current_row].height = 22
            self.current_row += 1

    def _add_items_table(
        self,
        title: str,
        items: list[TransactionItemDetailData],
        use_linked_style: bool = False,
    ):
        """Add items table with alternating row colors"""
        # Section title
        self.sheet.merge_cells(f"A{self.current_row}:E{self.current_row}")
        title_cell = self.sheet[f"A{self.current_row}"]
        title_cell.value = title
        title_cell.font = self.styles["section_title"]["font"]
        title_cell.fill = self.styles["section_title"]["fill"]
        title_cell.alignment = self.styles["section_title"]["alignment"]
        title_cell.border = self.styles["section_title"]["border"]
        self.sheet.row_dimensions[self.current_row].height = 28
        self.current_row += 1

        # Table headers (5 columns for better width distribution)
        headers = ["اسم الصنف", "كود الصنف", "الوحدة", "الكمية", ""]
        header_style = (
            self.styles["linked_header"] if use_linked_style else self.styles["header"]
        )

        for col_idx, header in enumerate(headers, start=1):
            cell = self.sheet.cell(row=self.current_row, column=col_idx)
            cell.value = header if header else ""
            cell.font = header_style["font"]
            cell.fill = header_style["fill"]
            cell.alignment = header_style["alignment"]
            cell.border = header_style["border"]

        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        # Table data with alternating colors
        if not items:
            # Show "no items" message
            self.sheet.merge_cells(f"A{self.current_row}:E{self.current_row}")
            cell = self.sheet[f"A{self.current_row}"]
            cell.value = "⚠️ لا توجد عناصر في هذه الحركة"
            cell.font = self.styles["no_items"]["font"]
            cell.fill = self.styles["no_items"]["fill"]
            cell.alignment = self.styles["no_items"]["alignment"]
            cell.border = self.styles["no_items"]["border"]
            self.sheet.row_dimensions[self.current_row].height = 30
            self.current_row += 1
        else:
            for idx, item in enumerate(items):
                # Alternate row colors
                cell_style = (
                    self.styles["cell_alternate"]
                    if idx % 2 == 0
                    else self.styles["cell"]
                )

                row_data = [
                    item.product_name,
                    item.product_code,
                    item.unit,
                    item.quantity,
                    "",  # Empty column for spacing
                ]

                for col_idx, value in enumerate(row_data, start=1):
                    cell = self.sheet.cell(row=self.current_row, column=col_idx)
                    cell.value = value
                    cell.font = cell_style["font"]
                    cell.border = cell_style["border"]
                    cell.alignment = cell_style["alignment"]
                    if "fill" in cell_style:
                        cell.fill = cell_style["fill"]

                self.sheet.row_dimensions[self.current_row].height = 22
                self.current_row += 1

        self.current_row += 1

    def _add_linked_transaction_section(self):
        """Add linked transaction items table with warning color"""
        linked = self.transaction_data.linked_transaction

        title = f"🔗 عناصر الحركة المرتبطة ({linked.reference_number} - {linked.transaction_type})"

        self._add_items_table(title=title, items=linked.items, use_linked_style=True)

    def _auto_adjust_columns(self):
        """Auto-adjust column widths based on content"""
        # Set specific widths for better appearance
        column_widths = {
            1: 30,  # Product name
            2: 18,  # Product code
            3: 20,  # Unit
            4: 12,  # Quantity
            5: 5,  # Spacing column
        }

        for col_idx, width in column_widths.items():
            column_letter = get_column_letter(col_idx)
            self.sheet.column_dimensions[column_letter].width = width


# ============================================================================
# PRODUCTS (ITEMS) EXPORT
# ============================================================================


@dataclass
class ProductExportData:
    """Data structure for product export row"""

    product_id: str
    product_code: str
    product_name: str
    product_type: str  # Translated to Arabic
    description: str
    category_name: str
    unit_name: str
    min_quantity: str
    max_quantity: str
    current_stock: str  # ← الكمية الحالية في جميع المستودعات
    is_active: str  # "نشط" or "غير نشط"
    created_at: str


@dataclass
class ProductsReportData:
    """Complete products report data with metadata"""

    report_date: str
    products: list[ProductExportData]
    total_count: int


class ProductExportService:
    """Service for fetching and formatting product export data"""

    # Product type translations (from models.py)
    PRODUCT_TYPE_TRANSLATIONS = {
        "general": "عام",
        "combined": "مركب",
        "tool": "عدة",
    }

    @classmethod
    def get_products_export(cls, queryset) -> ProductsReportData:
        """
        Fetch and format products data for export.

        Args:
            queryset: Product queryset (can be filtered by IDs)

        Returns:
            ProductsReportData with formatted product information
        """
        # Optimize query with select_related for FKs
        queryset = queryset.select_related(
            "category",  # For category name
            "unit",  # For unit name
        ).order_by("-created_at")

        # Build products data list
        products_data = []
        for product in queryset:
            # حساب الكمية الحالية من جميع المستودعات
            current_stock = cls._calculate_current_stock(product)

            product_data = ProductExportData(
                product_id=str(product.id),
                product_code=product.code,
                product_name=product.name,
                product_type=cls._translate_product_type(product.product_type),
                description=product.description or "غير محدد",
                category_name=product.category.name if product.category else "غير محدد",
                unit_name=product.unit.name if product.unit else "غير محدد",
                min_quantity=str(product.min_quantity),
                max_quantity=str(product.max_quantity),
                current_stock=current_stock,  # ← الكمية الحالية
                is_active="نشط" if product.is_active else "غير نشط",
                created_at=cls._format_date(product.created_at),
            )
            products_data.append(product_data)

        return ProductsReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            products=products_data,
            total_count=len(products_data),
        )

    @staticmethod
    def _calculate_current_stock(product) -> str:
        """حساب الكمية الحالية للمنتج في جميع المستودعات"""
        total_stock = product.stock_balances.aggregate(total=Sum("quantity"))["total"]

        if total_stock is None or total_stock == 0:
            return "0.00"

        # تنسيق الرقم بفاصلتين عشريتين
        return f"{total_stock:.2f}"

    @staticmethod
    def _translate_product_type(product_type: str) -> str:
        """Translate product type from English to Arabic"""
        return ProductExportService.PRODUCT_TYPE_TRANSLATIONS.get(
            product_type, product_type
        )

    @staticmethod
    def _format_date(date_obj) -> str:
        """Format datetime to YYYY-MM-DD HH:MM"""
        if not date_obj:
            return "غير محدد"
        return date_obj.strftime("%Y-%m-%d %H:%M")


class ExcelProductExportGenerator:
    """Generator for creating Excel files from product data"""

    # Color scheme - RED THEME for Products
    PRIMARY = "E74C3C"  # Red
    ACCENT = "C0392B"  # Dark red
    ROW_ALT = "F2F2F2"  # Light gray
    TEXT_WHITE = "FFFFFF"

    def __init__(self, report_data: ProductsReportData):
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "المنتجات"

        # Enable RTL for Arabic
        self.ws.sheet_view.rightToLeft = True

    def generate(self) -> bytes:
        """Generate Excel file and return as bytes"""
        self._add_title()
        self._add_metadata()
        self._add_table_header()
        self._add_data_rows()
        self._auto_adjust_columns()

        # Save to BytesIO
        output = BytesIO()
        self.wb.save(output)
        output.seek(0)
        return output.getvalue()

    def _add_title(self):
        """Add report title"""
        self.ws.merge_cells("A1:L1")  # 12 columns (زادت عمود واحد)
        title_cell = self.ws["A1"]
        title_cell.value = "📦 تقرير المنتجات"
        title_cell.font = Font(name="Arial", size=18, bold=True, color=self.TEXT_WHITE)
        title_cell.fill = PatternFill(
            start_color=self.PRIMARY, end_color=self.PRIMARY, fill_type="solid"
        )
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        self.ws.row_dimensions[1].height = 30

    def _add_metadata(self):
        """Add report metadata (date and count)"""
        # Report date
        self.ws["A3"] = "تاريخ التقرير:"
        self.ws["B3"] = self.report_data.report_date
        self.ws["A3"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B3"].font = Font(name="Arial", size=11)
        self.ws["B3"].alignment = Alignment(horizontal="right")

        # Total count
        self.ws["A4"] = "إجمالي المنتجات:"
        self.ws["B4"] = self.report_data.total_count
        self.ws["A4"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B4"].font = Font(name="Arial", size=11)
        self.ws["B4"].alignment = Alignment(horizontal="right")

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "رقم المنتج (ID)",
            "الكود",
            "اسم المنتج",
            "النوع",
            "الوصف",
            "الفئة",
            "الوحدة",
            "الحد الأدنى",
            "الحد الأقصى",
            "الكمية الحالية",  # ← العمود الجديد
            "الحالة",
            "تاريخ الإنشاء",
        ]

        header_row = 6
        for col_num, header in enumerate(headers, start=1):
            cell = self.ws.cell(row=header_row, column=col_num)
            cell.value = header
            cell.font = Font(name="Arial", size=12, bold=True, color=self.TEXT_WHITE)
            cell.fill = PatternFill(
                start_color=self.ACCENT, end_color=self.ACCENT, fill_type="solid"
            )
            cell.alignment = Alignment(
                horizontal="center", vertical="center", wrap_text=True
            )
            cell.border = Border(
                left=Side(style="thin", color="000000"),
                right=Side(style="thin", color="000000"),
                top=Side(style="thin", color="000000"),
                bottom=Side(style="thin", color="000000"),
            )

        self.ws.row_dimensions[header_row].height = 40

    def _add_data_rows(self):
        """Add product data rows"""
        start_row = 7

        if not self.report_data.products:
            # Empty state
            self.ws.merge_cells(f"A{start_row}:L{start_row}")  # 12 columns
            cell = self.ws[f"A{start_row}"]
            cell.value = "⚠️ لا توجد منتجات مطابقة للفلاتر"
            cell.font = Font(name="Arial", size=12, italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.ws.row_dimensions[start_row].height = 30
            return

        for idx, product in enumerate(self.report_data.products, start=start_row):
            row_data = [
                product.product_id,
                product.product_code,
                product.product_name,
                product.product_type,
                product.description,
                product.category_name,
                product.unit_name,
                product.min_quantity,
                product.max_quantity,
                product.current_stock,  # ← الكمية الحالية
                product.is_active,
                product.created_at,
            ]

            # Alternating row colors
            is_even = (idx - start_row) % 2 == 0
            row_fill = (
                PatternFill(
                    start_color=self.ROW_ALT, end_color=self.ROW_ALT, fill_type="solid"
                )
                if is_even
                else PatternFill(fill_type=None)
            )

            for col_num, value in enumerate(row_data, start=1):
                cell = self.ws.cell(row=idx, column=col_num)
                cell.value = value
                cell.font = Font(name="Arial", size=11)
                cell.alignment = Alignment(horizontal="right", vertical="center")

                if is_even:
                    cell.fill = row_fill

                cell.border = Border(
                    left=Side(style="thin", color="D3D3D3"),
                    right=Side(style="thin", color="D3D3D3"),
                    top=Side(style="thin", color="D3D3D3"),
                    bottom=Side(style="thin", color="D3D3D3"),
                )

            self.ws.row_dimensions[idx].height = 25

    def _auto_adjust_columns(self):
        """Auto-adjust column widths based on content"""
        for col_num in range(1, 13):  # 12 columns (زادت عمود واحد)
            column_letter = get_column_letter(col_num)
            max_length = 0

            # Check header length
            header_cell = self.ws[f"{column_letter}6"]
            if header_cell.value:
                max_length = len(str(header_cell.value))

            # Check data cells
            for row in range(7, 7 + len(self.report_data.products)):
                cell = self.ws[f"{column_letter}{row}"]
                if cell.value:
                    cell_length = len(str(cell.value))
                    max_length = max(max_length, cell_length)

            # Calculate width (with Arabic spacing factor)
            adjusted_width = min(max_length * 1.2 + 2, 50)
            adjusted_width = max(adjusted_width, 15)  # Minimum width

            self.ws.column_dimensions[column_letter].width = adjusted_width


# WAREHOUSES EXPORT
# ============================================================================


@dataclass
class WarehouseExportData:
    """Data structure for warehouse export row"""

    warehouse_id: str
    warehouse_name: str
    warehouse_type: str  # Translated to Arabic
    address: str
    branch_name: str
    is_active: str  # "نشط" or "غير نشط"
    created_at: str


@dataclass
class WarehousesReportData:
    """Complete warehouses report data with metadata"""

    report_date: str
    warehouses: list[WarehouseExportData]
    total_count: int


class WarehouseExportService:
    """Service for fetching and formatting warehouse export data"""

    # Warehouse type translations (from models.py)
    WAREHOUSE_TYPE_TRANSLATIONS = {
        "main": "رئيسي",
        "sub": "فرعي",
        "tools": "عدد",
    }

    @classmethod
    def get_warehouses_export(cls, queryset) -> WarehousesReportData:
        """
        Fetch and format warehouses data for export.

        Args:
            queryset: Warehouse queryset (can be filtered by IDs)

        Returns:
            WarehousesReportData with formatted warehouse information
        """
        # Optimize query with select_related
        queryset = (
            queryset.select_related(
                "branch",  # For branch name (nullable)
            )
            .filter(
                is_deleted=False  # Exclude soft-deleted warehouses
            )
            .order_by("-created_at")
        )

        # Build warehouses data list
        warehouses_data = []
        for warehouse in queryset:
            warehouse_data = WarehouseExportData(
                warehouse_id=str(warehouse.id),
                warehouse_name=warehouse.name,
                warehouse_type=cls._translate_warehouse_type(warehouse.warehouse_type),
                address=warehouse.address or "غير محدد",
                branch_name=warehouse.branch.name if warehouse.branch else "غير محدد",
                is_active="نشط" if warehouse.is_active else "غير نشط",
                created_at=cls._format_date(warehouse.created_at),
            )
            warehouses_data.append(warehouse_data)

        return WarehousesReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            warehouses=warehouses_data,
            total_count=len(warehouses_data),
        )

    @staticmethod
    def _translate_warehouse_type(warehouse_type: str) -> str:
        """Translate warehouse type from English to Arabic"""
        return WarehouseExportService.WAREHOUSE_TYPE_TRANSLATIONS.get(
            warehouse_type, warehouse_type
        )

    @staticmethod
    def _format_date(date_obj) -> str:
        """Format datetime to YYYY-MM-DD HH:MM"""
        if not date_obj:
            return "غير محدد"
        return date_obj.strftime("%Y-%m-%d %H:%M")


class ExcelWarehouseExportGenerator:
    """Generator for creating Excel files from warehouse data"""

    # Color scheme - BLUE THEME for Warehouses
    PRIMARY = "3498DB"  # Blue
    ACCENT = "2980B9"  # Dark blue
    ROW_ALT = "F2F2F2"  # Light gray
    TEXT_WHITE = "FFFFFF"

    def __init__(self, report_data: WarehousesReportData):
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "المستودعات"

        # Enable RTL for Arabic
        self.ws.sheet_view.rightToLeft = True

    def generate(self) -> bytes:
        """Generate Excel file and return as bytes"""
        self._add_title()
        self._add_metadata()
        self._add_table_header()
        self._add_data_rows()
        self._auto_adjust_columns()

        # Save to BytesIO
        output = BytesIO()
        self.wb.save(output)
        output.seek(0)
        return output.getvalue()

    def _add_title(self):
        """Add report title"""
        self.ws.merge_cells("A1:G1")  # 7 columns
        title_cell = self.ws["A1"]
        title_cell.value = "🏢 تقرير المستودعات"
        title_cell.font = Font(name="Arial", size=18, bold=True, color=self.TEXT_WHITE)
        title_cell.fill = PatternFill(
            start_color=self.PRIMARY, end_color=self.PRIMARY, fill_type="solid"
        )
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        self.ws.row_dimensions[1].height = 30

    def _add_metadata(self):
        """Add report metadata"""
        self.ws["A3"] = "تاريخ التقرير:"
        self.ws["B3"] = self.report_data.report_date
        self.ws["A3"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B3"].font = Font(name="Arial", size=11)
        self.ws["B3"].alignment = Alignment(horizontal="right")

        self.ws["A4"] = "إجمالي المستودعات:"
        self.ws["B4"] = self.report_data.total_count
        self.ws["A4"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B4"].font = Font(name="Arial", size=11)
        self.ws["B4"].alignment = Alignment(horizontal="right")

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "رقم المستودع (ID)",
            "اسم المستودع",
            "النوع",
            "العنوان",
            "الفرع",
            "الحالة",
            "تاريخ الإنشاء",
        ]

        header_row = 6
        for col_num, header in enumerate(headers, start=1):
            cell = self.ws.cell(row=header_row, column=col_num)
            cell.value = header
            cell.font = Font(name="Arial", size=12, bold=True, color=self.TEXT_WHITE)
            cell.fill = PatternFill(
                start_color=self.ACCENT, end_color=self.ACCENT, fill_type="solid"
            )
            cell.alignment = Alignment(
                horizontal="center", vertical="center", wrap_text=True
            )
            cell.border = Border(
                left=Side(style="thin", color="000000"),
                right=Side(style="thin", color="000000"),
                top=Side(style="thin", color="000000"),
                bottom=Side(style="thin", color="000000"),
            )

        self.ws.row_dimensions[header_row].height = 40

    def _add_data_rows(self):
        """Add warehouse data rows"""
        start_row = 7

        if not self.report_data.warehouses:
            self.ws.merge_cells(f"A{start_row}:G{start_row}")
            cell = self.ws[f"A{start_row}"]
            cell.value = "⚠️ لا توجد مستودعات مطابقة للفلاتر"
            cell.font = Font(name="Arial", size=12, italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.ws.row_dimensions[start_row].height = 30
            return

        for idx, warehouse in enumerate(self.report_data.warehouses, start=start_row):
            row_data = [
                warehouse.warehouse_id,
                warehouse.warehouse_name,
                warehouse.warehouse_type,
                warehouse.address,
                warehouse.branch_name,
                warehouse.is_active,
                warehouse.created_at,
            ]

            is_even = (idx - start_row) % 2 == 0
            row_fill = (
                PatternFill(
                    start_color=self.ROW_ALT, end_color=self.ROW_ALT, fill_type="solid"
                )
                if is_even
                else PatternFill(fill_type=None)
            )

            for col_num, value in enumerate(row_data, start=1):
                cell = self.ws.cell(row=idx, column=col_num)
                cell.value = value
                cell.font = Font(name="Arial", size=11)
                cell.alignment = Alignment(horizontal="right", vertical="center")

                if is_even:
                    cell.fill = row_fill

                cell.border = Border(
                    left=Side(style="thin", color="D3D3D3"),
                    right=Side(style="thin", color="D3D3D3"),
                    top=Side(style="thin", color="D3D3D3"),
                    bottom=Side(style="thin", color="D3D3D3"),
                )

            self.ws.row_dimensions[idx].height = 25

    def _auto_adjust_columns(self):
        """Auto-adjust column widths"""
        for col_num in range(1, 8):  # 7 columns
            column_letter = get_column_letter(col_num)
            max_length = 0

            # Check header length
            header_cell = self.ws[f"{column_letter}6"]
            if header_cell.value:
                max_length = len(str(header_cell.value))

            # Check data cells
            for row in range(7, 7 + len(self.report_data.warehouses)):
                cell = self.ws[f"{column_letter}{row}"]
                if cell.value:
                    cell_length = len(str(cell.value))
                    max_length = max(max_length, cell_length)

            adjusted_width = min(max_length * 1.2 + 2, 50)
            adjusted_width = max(adjusted_width, 15)

            self.ws.column_dimensions[column_letter].width = adjusted_width


class CategoryMovementReportService:
    """
    Service for fetching category movement report data.
    Shows IN/OUT movements for products grouped by categories within a date range.
    """

    @staticmethod
    def get_category_movement_report(
        category_ids: list[int] | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> list[CategoryMovementData]:
        """
        Get movement data (IN/OUT) for products grouped by categories.

        Args:
            category_ids: List of category IDs to filter by (None = all categories)
            from_date: Start date filter (ISO format YYYY-MM-DD)
            to_date: End date filter (ISO format YYYY-MM-DD)

        Returns:
            List of CategoryMovementData with IN/OUT quantities per product
        """
        from django.db.models import Case, DecimalField, F, Q, Sum, When
        from django.db.models.functions import Coalesce

        from apps.inventory.models import ProductType

        # Build base query for transactions
        transaction_filter = Q()

        if from_date:
            transaction_filter &= Q(transaction__date__gte=from_date)
        if to_date:
            transaction_filter &= Q(transaction__date__lte=to_date)

        # Get all products in specified categories
        products_query = Product.objects.select_related("category", "unit")

        if category_ids:
            products_query = products_query.filter(category_id__in=category_ids)

        products = products_query.order_by("category__name", "name")

        report_data = []

        for product in products:
            # التمييز بين المنتجات التجميعية والعادية
            is_manufactured = product.product_type == ProductType.COMBINED

            # Calculate IN transactions (إدخال)
            if is_manufactured:
                # للمنتجات التجميعية: حركة التصنيع تُحسب كإدخال
                in_types = [
                    Transaction.TransactionType.IN,
                    Transaction.TransactionType.MANUFACTURING,
                    Transaction.TransactionType.RETURN,
                ]
            else:
                # للمنتجات العادية: بدون MANUFACTURING
                in_types = [
                    Transaction.TransactionType.IN,
                    Transaction.TransactionType.RETURN,
                ]

            in_transactions = TransactionItem.objects.filter(
                product=product,
                transaction__transaction_type__in=in_types,
            )

            if transaction_filter:
                in_transactions = in_transactions.filter(transaction_filter)

            quantity_in = in_transactions.aggregate(
                total=Coalesce(
                    Sum(
                        Case(
                            When(
                                eu_quantity_at_insert__isnull=False,
                                then=F("quantity") * F("eu_quantity_at_insert"),
                            ),
                            default=F("quantity"),
                            output_field=DecimalField(max_digits=15, decimal_places=2),
                        )
                    ),
                    Decimal("0"),
                )
            )["total"]

            # Calculate OUT transactions (إخراج)
            if is_manufactured:
                # للمنتجات التجميعية: بدون MANUFACTURING (لأنه يُحسب في IN)
                out_types = [
                    Transaction.TransactionType.OUT,
                    Transaction.TransactionType.EXCHANGE,
                    Transaction.TransactionType.BORROW,
                ]
            else:
                # للمنتجات العادية: مع MANUFACTURING (المواد الخام المستخدمة)
                out_types = [
                    Transaction.TransactionType.OUT,
                    Transaction.TransactionType.EXCHANGE,
                    Transaction.TransactionType.BORROW,
                    Transaction.TransactionType.MANUFACTURING,
                ]

            out_transactions = TransactionItem.objects.filter(
                product=product,
                transaction__transaction_type__in=out_types,
            )

            if transaction_filter:
                out_transactions = out_transactions.filter(transaction_filter)

            quantity_out = out_transactions.aggregate(
                total=Coalesce(
                    Sum(
                        Case(
                            When(
                                eu_quantity_at_insert__isnull=False,
                                then=F("quantity") * F("eu_quantity_at_insert"),
                            ),
                            default=F("quantity"),
                            output_field=DecimalField(max_digits=15, decimal_places=2),
                        )
                    ),
                    Decimal("0"),
                )
            )["total"]

            # ✅ تضمين كل المنتجات حتى لو ما عندها حركات (رصيد 0)
            report_data.append(
                CategoryMovementData(
                    category_name=product.category.name,
                    product_name=product.name,
                    product_code=product.code,
                    unit_name=product.unit.name,
                    quantity_in=quantity_in,
                    quantity_out=quantity_out,
                    net_movement=quantity_in - quantity_out,
                )
            )

        return report_data


class ExcelCategoryMovementReportGenerator:
    """
    Service for generating category movement Excel reports with professional styling.
    Similar to other inventory reports.
    """

    # Style constants
    COLOR_TITLE_BG = "D9E1F2"
    COLOR_TITLE_TEXT = "1F4E78"
    COLOR_HEADER_BG = "2E75B6"
    COLOR_HEADER_TEXT = "FFFFFF"
    COLOR_SUMMARY_BG = "70AD47"
    COLOR_SUMMARY_TEXT = "FFFFFF"
    COLOR_ROW_ALT = "F2F2F2"
    COLOR_INFO_BG = "E7E6E6"

    def __init__(self):
        self.workbook = Workbook()
        self.sheet = self.workbook.active
        self._setup_styles()

    def generate(
        self,
        report_data: list[CategoryMovementData],
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> bytes:
        """
        Generate complete Excel report for category movements.

        Args:
            report_data: List of category movement data
            from_date: Start date filter
            to_date: End date filter

        Returns:
            bytes: Excel file content
        """
        self.sheet.title = "حركات الأصناف حسب المجموعة"
        self.sheet.sheet_view.rightToLeft = True  # RTL for Arabic

        # Store parameters
        self.from_date = from_date
        self.to_date = to_date
        self.report_data = report_data

        # Build report sections
        self._add_title()
        self._add_report_info()
        self._add_table_header()
        self._add_data_rows()
        self._add_summary()
        self._auto_adjust_columns()

        # Save to bytes
        output = BytesIO()
        self.workbook.save(output)
        output.seek(0)
        return output.getvalue()

    def _setup_styles(self):
        """Initialize reusable styles"""
        self.styles = {
            "title": {
                "font": Font(
                    bold=True, size=18, color=self.COLOR_TITLE_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_TITLE_BG,
                    end_color=self.COLOR_TITLE_BG,
                    fill_type="solid",
                ),
                "border": Border(
                    left=Side(style="medium", color=self.COLOR_HEADER_BG),
                    right=Side(style="medium", color=self.COLOR_HEADER_BG),
                    top=Side(style="medium", color=self.COLOR_HEADER_BG),
                    bottom=Side(style="medium", color=self.COLOR_HEADER_BG),
                ),
            },
            "header": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_HEADER_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_HEADER_BG,
                    end_color=self.COLOR_HEADER_BG,
                    fill_type="solid",
                ),
            },
            "info": {
                "font": Font(bold=True, size=11, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_INFO_BG,
                    end_color=self.COLOR_INFO_BG,
                    fill_type="solid",
                ),
            },
            "data": {"font": Font(size=11, name="Arial")},
            "summary": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_SUMMARY_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_SUMMARY_BG,
                    end_color=self.COLOR_SUMMARY_BG,
                    fill_type="solid",
                ),
            },
        }

        self.border_thin = Border(
            left=Side(style="thin", color="000000"),
            right=Side(style="thin", color="000000"),
            top=Side(style="thin", color="000000"),
            bottom=Side(style="thin", color="000000"),
        )

    def _add_title(self):
        """Add report title"""
        self.sheet.merge_cells("A1:G1")
        cell = self.sheet["A1"]
        cell.value = "تقرير حركات الأصناف حسب المجموعة"
        cell.font = self.styles["title"]["font"]
        cell.fill = self.styles["title"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[1].height = 35
        self.current_row = 3

    def _add_report_info(self):
        """Add report information section"""
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "معلومات التقرير:"
        cell.font = self.styles["info"]["font"]
        cell.fill = self.styles["info"]["fill"]
        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        # Report details
        self._add_info_row("تاريخ التقرير:", datetime.now().strftime("%Y-%m-%d %H:%M"))

        # Date range if provided
        if self.from_date or self.to_date:
            period = f"من {self.from_date or 'البداية'} إلى {self.to_date or 'الآن'}"
            self._add_info_row("الفترة:", period)

        self._add_info_row(
            "الوصف:", "تقرير حركات الإدخال والإخراج للأصناف مجمعة حسب المجموعات"
        )

        self.current_row += 1

    def _add_info_row(self, label: str, value: str):
        """Add an info row"""
        cell_a = self.sheet[f"A{self.current_row}"]
        cell_a.value = label
        cell_a.font = Font(bold=True, size=10, name="Arial")

        cell_b = self.sheet[f"B{self.current_row}"]
        cell_b.value = value
        cell_b.font = Font(size=10, name="Arial")

        self.current_row += 1

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "المجموعة",
            "اسم الصنف",
            "كود الصنف",
            "الوحدة",
            "كمية الإدخال",
            "كمية الإخراج",
            "صافي الحركة",
        ]

        for col_num, header in enumerate(headers, start=1):
            cell = self.sheet.cell(row=self.current_row, column=col_num)
            cell.value = header
            cell.font = self.styles["header"]["font"]
            cell.fill = self.styles["header"]["fill"]
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = self.border_thin

        self.sheet.row_dimensions[self.current_row].height = 30
        self.current_row += 1

    def _add_data_rows(self):
        """Add product data rows grouped by category"""
        if not self.report_data:
            # No data message
            self.sheet.merge_cells(f"A{self.current_row}:G{self.current_row}")
            cell = self.sheet[f"A{self.current_row}"]
            cell.value = "لا توجد بيانات لعرضها"
            cell.font = Font(size=12, name="Arial", italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.current_row += 1
            return

        alt_fill = PatternFill(
            start_color=self.COLOR_ROW_ALT,
            end_color=self.COLOR_ROW_ALT,
            fill_type="solid",
        )

        current_category = None
        row_index = 0

        for data in self.report_data:
            # Add category header when category changes
            if current_category != data.category_name:
                current_category = data.category_name

                # Category header row
                self.sheet.merge_cells(f"A{self.current_row}:G{self.current_row}")
                cell = self.sheet[f"A{self.current_row}"]
                cell.value = f"📁 {data.category_name}"
                cell.font = Font(bold=True, size=12, name="Arial", color="1F4E78")
                cell.fill = PatternFill(
                    start_color="E7E6E6", end_color="E7E6E6", fill_type="solid"
                )
                cell.alignment = Alignment(horizontal="right", vertical="center")
                self.sheet.row_dimensions[self.current_row].height = 25
                self.current_row += 1
                row_index = 0

            # Data row
            is_even = row_index % 2 == 0
            row_data = [
                "",  # Empty for category (shown in header)
                data.product_name,
                data.product_code,
                data.unit_name,
                float(data.quantity_in),
                float(data.quantity_out),
                float(data.net_movement),
            ]

            for col_num, value in enumerate(row_data, start=1):
                cell = self.sheet.cell(row=self.current_row, column=col_num)
                cell.value = value
                cell.font = self.styles["data"]["font"]
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.border = self.border_thin

                if is_even:
                    cell.fill = alt_fill

            self.sheet.row_dimensions[self.current_row].height = 25
            self.current_row += 1
            row_index += 1

    def _add_summary(self):
        """Add summary section"""
        self.current_row += 1

        # Calculate totals
        total_in = sum(data.quantity_in for data in self.report_data)
        total_out = sum(data.quantity_out for data in self.report_data)
        total_net = sum(data.net_movement for data in self.report_data)

        # Summary header
        self.sheet.merge_cells(f"A{self.current_row}:G{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "ملخص التقرير"
        cell.font = self.styles["summary"]["font"]
        cell.fill = self.styles["summary"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.border_thin
        self.sheet.row_dimensions[self.current_row].height = 30
        self.current_row += 1

        # Summary rows
        summary_data = [
            ("إجمالي كمية الإدخال", float(total_in)),
            ("إجمالي كمية الإخراج", float(total_out)),
            ("صافي الحركة الكلي", float(total_net)),
            ("عدد الأصناف", len(self.report_data)),
        ]

        for label, value in summary_data:
            cell_a = self.sheet[f"A{self.current_row}"]
            cell_a.value = label
            cell_a.font = Font(bold=True, size=11, name="Arial")
            cell_a.fill = PatternFill(
                start_color=self.COLOR_INFO_BG,
                end_color=self.COLOR_INFO_BG,
                fill_type="solid",
            )
            cell_a.border = self.border_thin

            cell_b = self.sheet[f"B{self.current_row}"]
            cell_b.value = value
            cell_b.font = Font(size=11, name="Arial")
            cell_b.border = self.border_thin

            self.current_row += 1

    def _auto_adjust_columns(self):
        """Auto-adjust column widths"""
        column_widths = {
            "A": 20,  # المجموعة
            "B": 30,  # اسم الصنف
            "C": 15,  # كود الصنف
            "D": 12,  # الوحدة
            "E": 15,  # كمية الإدخال
            "F": 15,  # كمية الإخراج
            "G": 15,  # صافي الحركة
        }

        for col_letter, width in column_widths.items():
            self.sheet.column_dimensions[col_letter].width = width


class ProductStockDetailReportService:
    """
    Service for fetching detailed product stock report with all transactions.
    Shows current stock and all movements for products within a date range.

    معالجة المناقلة (EXCHANGE):
    - إذا المستودع = target_warehouse → الحركة = "إدخال (مناقلة)"
    - إذا المستودع = source_warehouse → الحركة = "إخراج (مناقلة)"
    """

    # ─────────────────────────────────────────────────────────────────────────
    # تصنيف أنواع الحركات
    # ─────────────────────────────────────────────────────────────────────────

    # حركات إدخال (داخل)
    IN_TRANSACTION_TYPES = [
        Transaction.TransactionType.IN,  # إدخال من مورد
        Transaction.TransactionType.RETURN,  # إرجاع
        Transaction.TransactionType.MANUFACTURING,  # تصنيع (المنتج المُصنَّع)
    ]

    # حركات إخراج (خارج)
    OUT_TRANSACTION_TYPES = [
        Transaction.TransactionType.EXCHANGE,  # صرف لمركز كلفة
        Transaction.TransactionType.BORROW,  # استعارة
    ]

    # حركات خاصة (تعتمد على المستودع)
    # EXCHANGE - مناقلة: داخل للهدف، خارج للمصدر
    # ADJUSTMENT - تسوية: تعتمد على adjustment_type

    # ─────────────────────────────────────────────────────────────────────────
    # ترجمة أنواع الحركات
    # ─────────────────────────────────────────────────────────────────────────

    TRANSACTION_TYPE_NAMES = {
        Transaction.TransactionType.IN: "إدخال من مورد",
        Transaction.TransactionType.OUT: "مناقلة",
        Transaction.TransactionType.EXCHANGE: "صرف لمركز كلفة",
        Transaction.TransactionType.RETURN: "إرجاع",
        Transaction.TransactionType.BORROW: "استعارة",
        Transaction.TransactionType.MANUFACTURING: "تصنيع",
        Transaction.TransactionType.ADJUSTMENT: "تسوية",
    }

    @classmethod
    def get_product_stock_detail_report(
        cls,
        product_ids: list[int] | None = None,
        warehouse_id: int | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> list[ProductStockDetailData]:
        """
        Get detailed stock report with all transactions for products.

        Args:
            product_ids: List of product IDs to filter by (None = all products)
            warehouse_id: Warehouse ID to filter by (None = all warehouses)
            from_date: Start date filter (ISO format YYYY-MM-DD)
            to_date: End date filter (ISO format YYYY-MM-DD)

        Returns:
            List of ProductStockDetailData with current stock and all transactions
        """
        # جلب المنتجات (بدون التجميعية)
        products_query = Product.objects.exclude(
            product_type=ProductType.COMBINED
        ).select_related("category", "unit")

        if product_ids:
            products_query = products_query.filter(id__in=product_ids)

        products = products_query.order_by("name")

        # جلب اسم المستودع إذا تم تحديده
        warehouse_name = None
        if warehouse_id:
            warehouse = Warehouse.objects.filter(id=warehouse_id).first()
            warehouse_name = warehouse.name if warehouse else None

        report_data = []

        for product in products:
            # حساب الرصيد الحالي
            current_stock = cls._calculate_current_stock(product, warehouse_id)

            # جلب الحركات
            transactions = cls._get_product_transactions(
                product=product,
                warehouse_id=warehouse_id,
                from_date=from_date,
                to_date=to_date,
            )

            # إضافة للتقرير إذا فيه حركات أو رصيد
            if transactions or current_stock > 0:
                report_data.append(
                    ProductStockDetailData(
                        product_name=product.name,
                        product_code=product.code,
                        category_name=product.category.name,
                        unit_name=product.unit.name,
                        current_stock=current_stock,
                        warehouse_name=warehouse_name,
                        transactions=transactions,
                    )
                )

        return report_data

    @classmethod
    def _calculate_current_stock(
        cls, product: Product, warehouse_id: int | None = None
    ) -> Decimal:
        """
        حساب الرصيد الحالي للمنتج.

        ملاحظة: StockBalance.quantity هي بالوحدة الأساسية مباشرة
        (لا نضربها في eu_quantity_at_insert)
        """
        stock_query = StockBalance.objects.filter(product=product)

        if warehouse_id:
            stock_query = stock_query.filter(warehouse_id=warehouse_id)

        current_stock = Decimal("0")
        for sb in stock_query:
            # quantity في StockBalance هي بالوحدة الأساسية مباشرة
            current_stock += sb.quantity

        return current_stock

    @classmethod
    def _get_product_transactions(
        cls,
        product: Product,
        warehouse_id: int | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> list[ProductTransactionDetail]:
        """
        جلب جميع حركات المنتج مع معالجة المناقلة.
        """
        # بناء الفلتر
        query = TransactionItem.objects.filter(product=product).select_related(
            "transaction",
            "transaction__source_warehouse",
            "transaction__target_warehouse",
            "transaction__manufactured_product",
            "extra_unit",
        )

        # فلتر التاريخ
        if from_date:
            query = query.filter(transaction__date__gte=from_date)
        if to_date:
            query = query.filter(transaction__date__lte=to_date)

        # فلتر المستودع
        if warehouse_id:
            query = query.filter(
                Q(transaction__source_warehouse_id=warehouse_id)
                | Q(transaction__target_warehouse_id=warehouse_id)
            )

        query = query.order_by("-transaction__date", "-transaction__created_at")

        # بناء قائمة الحركات
        transactions = []
        for item in query:
            transaction = item.transaction

            # حساب الكمية الفعلية
            quantity = cls._calculate_quantity(item)

            # تحديد نوع الحركة واتجاهها
            transaction_info = cls._determine_transaction_info(
                transaction=transaction,
                warehouse_id=warehouse_id,
            )

            # المنتج المُصنَّع (للتصنيع)
            manufactured_product_name = None
            if transaction.manufactured_product:
                manufactured_product_name = transaction.manufactured_product.name

            transactions.append(
                ProductTransactionDetail(
                    transaction_date=transaction.date.strftime("%Y-%m-%d"),
                    transaction_type=transaction_info["type_name"],
                    reference_number=transaction.reference_number,
                    quantity=quantity,
                    warehouse_name=transaction_info["warehouse_name"],
                    note=transaction.note or "",
                    manufactured_product_name=manufactured_product_name,
                    # الحقول المضافة
                    movement_direction=transaction_info["direction"],
                    counterpart_warehouse=transaction_info["counterpart"],
                )
            )

        return transactions

    @classmethod
    def _calculate_quantity(cls, item: TransactionItem) -> Decimal:
        """
        حساب الكمية الفعلية بالوحدة الأساسية.

        - للتسوية: نستخدم adjustment_net_difference
        - لباقي الحركات: quantity × eu_quantity_at_insert
        """
        # ✅ للتسوية: استخدام adjustment_net_difference
        if item.transaction.transaction_type == Transaction.TransactionType.ADJUSTMENT:
            if item.adjustment_net_difference is not None:
                return item.adjustment_net_difference
            return Decimal("0")

        # لباقي الحركات
        if item.eu_quantity_at_insert and item.eu_quantity_at_insert > 0:
            return Decimal(str(item.quantity)) * item.eu_quantity_at_insert
        return Decimal(str(item.quantity))

    @classmethod
    def _determine_transaction_info(
        cls,
        transaction: Transaction,
        warehouse_id: int | None = None,
    ) -> dict:
        """
        تحديد معلومات الحركة (النوع، الاتجاه، المستودعات).

        معالجة خاصة للمناقلة (EXCHANGE):
        - إذا المستودع = target_warehouse → إدخال (مناقلة)
        - إذا المستودع = source_warehouse → إخراج (مناقلة)
        """
        trans_type = transaction.transaction_type
        source_wh = transaction.source_warehouse
        target_wh = transaction.target_warehouse

        # القيم الافتراضية
        type_name = cls.TRANSACTION_TYPE_NAMES.get(trans_type, trans_type)
        direction = "داخل"
        warehouse_name = "غير محدد"
        counterpart = None

        # ─────────────────────────────────────────────────────────────────
        # معالجة المناقلة (EXCHANGE)
        # ─────────────────────────────────────────────────────────────────
        if trans_type == Transaction.TransactionType.OUT:
            if warehouse_id:
                # تم تحديد مستودع معين
                if source_wh and source_wh.id == warehouse_id:
                    # هذا المستودع هو المصدر → إخراج
                    direction = "خارج"
                    type_name = "إخراج (مناقلة)"
                    warehouse_name = source_wh.name
                    counterpart = target_wh.name if target_wh else None
                elif target_wh and target_wh.id == warehouse_id:
                    # هذا المستودع هو الهدف → إدخال
                    direction = "داخل"
                    type_name = "إدخال (مناقلة)"
                    warehouse_name = target_wh.name
                    counterpart = source_wh.name if source_wh else None
            else:
                # لم يتم تحديد مستودع → نعرض الحركة مرتين؟
                # أو نعرضها كمناقلة فقط
                direction = "مناقلة"
                type_name = "مناقلة"
                warehouse_name = f"{source_wh.name if source_wh else '?'} → {target_wh.name if target_wh else '?'}"
                counterpart = None

        # ─────────────────────────────────────────────────────────────────
        # حركات الإدخال
        # ─────────────────────────────────────────────────────────────────
        elif trans_type in cls.IN_TRANSACTION_TYPES:
            direction = "داخل"
            warehouse_name = target_wh.name if target_wh else "غير محدد"

        # ─────────────────────────────────────────────────────────────────
        # حركات الإخراج
        # ─────────────────────────────────────────────────────────────────
        elif trans_type in cls.OUT_TRANSACTION_TYPES:
            direction = "خارج"
            warehouse_name = source_wh.name if source_wh else "غير محدد"

        # ─────────────────────────────────────────────────────────────────
        # التسوية (ADJUSTMENT)
        # ─────────────────────────────────────────────────────────────────
        elif trans_type == Transaction.TransactionType.ADJUSTMENT:
            if transaction.adjustment_type == Transaction.AdjustmentType.POSITIVE:
                direction = "داخل"
                type_name = "تسوية (زيادة)"
            else:
                direction = "خارج"
                type_name = "تسوية (نقص)"
            warehouse_name = (
                target_wh.name
                if target_wh
                else (source_wh.name if source_wh else "غير محدد")
            )

        return {
            "type_name": type_name,
            "direction": direction,
            "warehouse_name": warehouse_name,
            "counterpart": counterpart,
        }


class ExcelProductStockDetailReportGenerator:
    """
    Service for generating detailed product stock Excel reports.
    Shows current stock and all movements.
    """

    # Style constants
    COLOR_TITLE_BG = "D9E1F2"
    COLOR_TITLE_TEXT = "1F4E78"
    COLOR_HEADER_BG = "2E75B6"
    COLOR_HEADER_TEXT = "FFFFFF"
    COLOR_SUMMARY_BG = "70AD47"
    COLOR_SUMMARY_TEXT = "FFFFFF"
    COLOR_ROW_ALT = "F2F2F2"
    COLOR_INFO_BG = "E7E6E6"
    COLOR_PRODUCT_BG = "FFF2CC"  # Light yellow for product header

    # ✅ ألوان اتجاه الحركة
    COLOR_IN_BG = "C6EFCE"  # أخضر فاتح - إدخال
    COLOR_OUT_BG = "FFC7CE"  # أحمر فاتح - إخراج

    def __init__(self):
        self.workbook = Workbook()
        self.sheet = self.workbook.active
        self._setup_styles()

    def generate(
        self,
        report_data: list[ProductStockDetailData],
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> bytes:
        """
        Generate complete Excel report for product stock details.
        """
        self.sheet.title = "تقرير المخزون والحركات"
        self.sheet.sheet_view.rightToLeft = True

        self.from_date = from_date
        self.to_date = to_date
        self.report_data = report_data

        self._add_title()
        self._add_report_info()
        self._add_products_data()

        output = BytesIO()
        self.workbook.save(output)
        output.seek(0)
        return output.getvalue()

    def _setup_styles(self):
        """Initialize reusable styles"""
        self.styles = {
            "title": {
                "font": Font(
                    bold=True, size=18, color=self.COLOR_TITLE_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_TITLE_BG,
                    end_color=self.COLOR_TITLE_BG,
                    fill_type="solid",
                ),
                "border": Border(
                    left=Side(style="medium", color=self.COLOR_HEADER_BG),
                    right=Side(style="medium", color=self.COLOR_HEADER_BG),
                    top=Side(style="medium", color=self.COLOR_HEADER_BG),
                    bottom=Side(style="medium", color=self.COLOR_HEADER_BG),
                ),
            },
            "header": {
                "font": Font(
                    bold=True, size=12, color=self.COLOR_HEADER_TEXT, name="Arial"
                ),
                "fill": PatternFill(
                    start_color=self.COLOR_HEADER_BG,
                    end_color=self.COLOR_HEADER_BG,
                    fill_type="solid",
                ),
            },
            "info": {
                "font": Font(bold=True, size=11, name="Arial"),
                "fill": PatternFill(
                    start_color=self.COLOR_INFO_BG,
                    end_color=self.COLOR_INFO_BG,
                    fill_type="solid",
                ),
            },
            "data": {"font": Font(size=11, name="Arial")},
            "product_header": {
                "font": Font(bold=True, size=12, name="Arial", color="1F4E78"),
                "fill": PatternFill(
                    start_color=self.COLOR_PRODUCT_BG,
                    end_color=self.COLOR_PRODUCT_BG,
                    fill_type="solid",
                ),
            },
        }

        self.border_thin = Border(
            left=Side(style="thin", color="000000"),
            right=Side(style="thin", color="000000"),
            top=Side(style="thin", color="000000"),
            bottom=Side(style="thin", color="000000"),
        )

    def _add_title(self):
        """Add report title"""
        self.sheet.merge_cells("A1:F1")  # ✅ تعديل من G إلى F (6 أعمدة بدل 7)
        cell = self.sheet["A1"]
        cell.value = "تقرير تفصيلي للمخزون والحركات"
        cell.font = self.styles["title"]["font"]
        cell.fill = self.styles["title"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[1].height = 35
        self.current_row = 3

    def _add_report_info(self):
        """Add report information section"""
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "معلومات التقرير:"
        cell.font = self.styles["info"]["font"]
        cell.fill = self.styles["info"]["fill"]
        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        self._add_info_row("تاريخ التقرير:", datetime.now().strftime("%Y-%m-%d %H:%M"))

        if self.from_date or self.to_date:
            period = f"من {self.from_date or 'البداية'} إلى {self.to_date or 'الآن'}"
            self._add_info_row("فترة الحركات:", period)

        self._add_info_row(
            "الوصف:", "تقرير تفصيلي يوضح الكمية المتوافرة وجميع حركات الأصناف"
        )

        # ✅ إضافة دليل الألوان
        self.current_row += 1
        self._add_info_row("🟢 أخضر:", "حركات إدخال للمستودع")
        self._add_info_row("🔴 أحمر:", "حركات إخراج من المستودع")

        self.current_row += 1

    def _add_info_row(self, label: str, value: str):
        """Add an info row"""
        cell_a = self.sheet[f"A{self.current_row}"]
        cell_a.value = label
        cell_a.font = Font(bold=True, size=10, name="Arial")

        cell_b = self.sheet[f"B{self.current_row}"]
        cell_b.value = value
        cell_b.font = Font(size=10, name="Arial")

        self.current_row += 1

    def _add_products_data(self):
        """Add product data with their transactions"""
        if not self.report_data:
            self.sheet.merge_cells(f"A{self.current_row}:F{self.current_row}")
            cell = self.sheet[f"A{self.current_row}"]
            cell.value = "لا توجد بيانات لعرضها"
            cell.font = Font(size=12, name="Arial", italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.current_row += 1
            return

        for data in self.report_data:
            # Product header
            self.sheet.merge_cells(
                f"A{self.current_row}:F{self.current_row}"
            )  # ✅ تعديل
            cell = self.sheet[f"A{self.current_row}"]
            cell.value = f"📦 {data.product_name} - {data.product_code}"
            cell.font = self.styles["product_header"]["font"]
            cell.fill = self.styles["product_header"]["fill"]
            cell.alignment = Alignment(horizontal="right", vertical="center")
            self.sheet.row_dimensions[self.current_row].height = 25
            self.current_row += 1

            # Product info
            info_data = [
                ("المجموعة:", data.category_name),
                ("الوحدة:", data.unit_name),
                ("الكمية المتوافرة:", str(float(data.current_stock))),
            ]

            if data.warehouse_name:
                info_data.insert(2, ("المستودع:", data.warehouse_name))

            for label, value in info_data:
                cell_a = self.sheet[f"A{self.current_row}"]
                cell_a.value = label
                cell_a.font = Font(bold=True, size=10, name="Arial")

                cell_b = self.sheet[f"B{self.current_row}"]
                cell_b.value = value
                cell_b.font = Font(size=10, name="Arial")

                self.current_row += 1

            # Transactions table header
            if data.transactions:
                self.current_row += 1

                # ✅ إزالة عمود "المستودع" من الـ headers
                headers = [
                    "التاريخ",
                    "نوع الحركة",
                    "رقم المرجع",
                    "الكمية",
                    "ملاحظة",
                    "منتج مُصنَّع",
                ]

                for col_num, header in enumerate(headers, start=1):
                    cell = self.sheet.cell(row=self.current_row, column=col_num)
                    cell.value = header
                    cell.font = self.styles["header"]["font"]
                    cell.fill = self.styles["header"]["fill"]
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    cell.border = self.border_thin

                self.sheet.row_dimensions[self.current_row].height = 25
                self.current_row += 1

                # Transaction rows
                for trans in data.transactions:
                    # ✅ تحديد لون الصف حسب اتجاه الحركة
                    if trans.movement_direction == "داخل":
                        row_fill = PatternFill(
                            start_color=self.COLOR_IN_BG,
                            end_color=self.COLOR_IN_BG,
                            fill_type="solid",
                        )
                    elif trans.movement_direction == "خارج":
                        row_fill = PatternFill(
                            start_color=self.COLOR_OUT_BG,
                            end_color=self.COLOR_OUT_BG,
                            fill_type="solid",
                        )
                    else:
                        # مناقلة أو غير محدد
                        row_fill = PatternFill(
                            start_color=self.COLOR_ROW_ALT,
                            end_color=self.COLOR_ROW_ALT,
                            fill_type="solid",
                        )

                    # ✅ إزالة warehouse_name من البيانات
                    row_data = [
                        trans.transaction_date,
                        trans.transaction_type,
                        trans.reference_number,
                        float(trans.quantity),
                        trans.note or "",
                        trans.manufactured_product_name or "-",
                    ]

                    for col_num, value in enumerate(row_data, start=1):
                        cell = self.sheet.cell(row=self.current_row, column=col_num)
                        cell.value = value
                        cell.font = self.styles["data"]["font"]
                        cell.alignment = Alignment(
                            horizontal="center", vertical="center"
                        )
                        cell.border = self.border_thin
                        cell.fill = row_fill  # ✅ تطبيق اللون

                    self.sheet.row_dimensions[self.current_row].height = 20
                    self.current_row += 1

            else:
                self.current_row += 1
                self.sheet.merge_cells(f"A{self.current_row}:F{self.current_row}")
                cell = self.sheet[f"A{self.current_row}"]
                cell.value = "لا توجد حركات خلال الفترة المحددة"
                cell.font = Font(size=10, name="Arial", italic=True, color="999999")
                cell.alignment = Alignment(horizontal="center", vertical="center")
                self.current_row += 1

            self.current_row += 2

        self._auto_adjust_columns()

    def _auto_adjust_columns(self):
        """Auto-adjust column widths"""
        # ✅ تعديل عرض الأعمدة بعد إزالة عمود المستودع
        column_widths = {
            "A": 15,  # التاريخ
            "B": 20,  # نوع الحركة
            "C": 15,  # رقم المرجع
            "D": 12,  # الكمية
            "E": 30,  # ملاحظة
            "F": 20,  # منتج مُصنَّع
        }

        for col_letter, width in column_widths.items():
            self.sheet.column_dimensions[col_letter].width = width


class WarehouseMovementReportService:
    """
    Service for generating comprehensive warehouse movements report.
    Shows all transactions for a specific warehouse with full details.
    """

    @staticmethod
    def get_warehouse_movements_report(
        warehouse_id: int,
        category_ids: list[int] | None = None,  # ✅ قائمة
        from_date: str | None = None,
        to_date: str | None = None,
        transaction_type: str | None = None,
    ) -> tuple[str, list[WarehouseMovementData]]:
        from django.db.models import Q

        warehouse = Warehouse.objects.get(id=warehouse_id)
        warehouse_name = warehouse.name

        transactions_query = (
            Transaction.objects.filter(
                Q(source_warehouse_id=warehouse_id)
                | Q(target_warehouse_id=warehouse_id)
            )
            .select_related(
                "source_warehouse",
                "target_warehouse",
                "created_by",
                "technician",
                "supplier",
                "client",
                "manufactured_product",
                "linked_transaction",
            )
            .prefetch_related(
                "stock_transaction_items__product__unit",
                "stock_transaction_items__product__category",
                "stock_transaction_items__extra_unit",
                "linked_transaction__stock_transaction_items__product__unit",
                "linked_transaction__stock_transaction_items__product__category",
                "linked_transaction__stock_transaction_items__extra_unit",
                "mirror_transaction",
            )
        )

        if from_date:
            transactions_query = transactions_query.filter(date__gte=from_date)
        if to_date:
            transactions_query = transactions_query.filter(date__lte=to_date)
        if transaction_type:
            transactions_query = transactions_query.filter(
                transaction_type=transaction_type
            )

        # ✅ فلتر المجموعات (قائمة)
        if category_ids:
            transactions_query = transactions_query.filter(
                Q(stock_transaction_items__product__category_id__in=category_ids)
                | Q(
                    linked_transaction__stock_transaction_items__product__category_id__in=category_ids
                )
            ).distinct()

        # Order by date (newest first)
        transactions_query = transactions_query.order_by("-date", "-created_at")

        # ═══════════════════════════════════════════════════════════════════
        # ✅ الخطوة 1: جمع IDs الحركات الأصلية (التي تشير إليها حركات أخرى)
        # ═══════════════════════════════════════════════════════════════════
        # الحركات الأصلية هي التي لها mirror_transaction (حركة تشير إليها)
        original_transaction_ids = set(
            Transaction.objects.filter(
                Q(source_warehouse_id=warehouse_id)
                | Q(target_warehouse_id=warehouse_id),
                mirror_transaction__isnull=False,  # لها حركة تشير إليها
            ).values_list("id", flat=True)
        )

        # Build report data
        report_data = []

        for transaction in transactions_query:
            # الحصول على الأصناف الخاصة بالحركة
            own_items = list(transaction.stock_transaction_items.all())

            if category_ids:
                own_items = [
                    item
                    for item in own_items
                    if item.product.category_id in category_ids
                ]

            # ═══════════════════════════════════════════════════════════════
            # ✅ الخطوة 2: تحديد نوع الحركة (أصلية أم مرآة)
            # ═══════════════════════════════════════════════════════════════
            is_original = (
                transaction.id in original_transaction_ids
            )  # حركة أصلية (لها مرآة)
            is_mirror = (
                transaction.linked_transaction_id is not None
            )  # حركة مرآة (تشير لأصلية)

            # ═══════════════════════════════════════════════════════════════
            # ✅ الخطوة 3: تحديد الأصناف وتصفية الحركات
            # ═══════════════════════════════════════════════════════════════

            if is_original and is_mirror:
                # حالة نادرة: كلا الحركتين مرتبطتان ببعض
                # نعتمد على وجود الأصناف لتحديد الأصلية
                if own_items:
                    # هذه الأصلية - أظهرها فقط للمستودع المصدر
                    if transaction.source_warehouse_id != warehouse_id:
                        continue
                    transaction_items = own_items
                else:
                    # هذه المرآة - أظهرها فقط للمستودع الهدف
                    if transaction.target_warehouse_id != warehouse_id:
                        continue
                    if transaction.linked_transaction:
                        transaction_items = list(
                            transaction.linked_transaction.stock_transaction_items.all()
                        )
                        if category_ids:
                            transaction_items = [
                                item
                                for item in transaction_items
                                if item.product.category_id in category_ids
                            ]

                    # ✅ تخطي إذا لا توجد أصناف بعد الفلترة
                    if category_ids and not transaction_items:
                        continue
                    else:
                        transaction_items = []

            elif is_original and not is_mirror:
                # ═══════════════════════════════════════════════════════════
                # هذه حركة أصلية (لها أصناف، وهناك حركة مرآة تشير إليها)
                # يجب أن تظهر فقط في تقرير المستودع المصدر
                # ═══════════════════════════════════════════════════════════
                if transaction.source_warehouse_id != warehouse_id:
                    # نحن في المستودع الهدف → تخطى (ستظهر المرآة بدلها)
                    continue
                transaction_items = own_items

            elif is_mirror and not is_original:
                # ═══════════════════════════════════════════════════════════
                # هذه حركة مرآة (بدون أصناف، تشير لحركة أصلية)
                # يجب أن تظهر فقط في تقرير المستودع الهدف
                # ═══════════════════════════════════════════════════════════
                if transaction.target_warehouse_id != warehouse_id:
                    # نحن في المستودع المصدر → تخطى (ستظهر الأصلية بدلها)
                    continue
                # جلب الأصناف من الحركة الأصلية
                if transaction.linked_transaction:
                    transaction_items = list(
                        transaction.linked_transaction.stock_transaction_items.all()
                    )
                else:
                    transaction_items = []

            else:
                # ═══════════════════════════════════════════════════════════
                # حركة عادية (ليست مرتبطة بأي حركة أخرى)
                # ═══════════════════════════════════════════════════════════
                transaction_items = own_items

            # Determine movement direction and counterpart warehouse
            if transaction.target_warehouse_id == warehouse_id:
                movement_direction = "IN"
                counterpart = (
                    transaction.source_warehouse.name
                    if transaction.source_warehouse
                    else "خارجي"
                )
            elif transaction.source_warehouse_id == warehouse_id:
                movement_direction = "OUT"
                counterpart = (
                    transaction.target_warehouse.name
                    if transaction.target_warehouse
                    else "خارجي"
                )
            else:
                continue

            # Build items list
            items = []
            for item in transaction_items:
                # ✅ للتسوية: استخدام adjustment_net_difference
                if (
                    transaction.transaction_type
                    == Transaction.TransactionType.ADJUSTMENT
                ):
                    if item.adjustment_net_difference is not None:
                        actual_quantity = abs(item.adjustment_net_difference)
                    else:
                        actual_quantity = Decimal("0")
                    extra_unit_display = None
                # لباقي الحركات
                elif item.extra_unit and item.eu_quantity_at_insert:
                    actual_quantity = (
                        Decimal(item.quantity) * item.eu_quantity_at_insert
                    )
                    extra_unit_display = (
                        f"{item.quantity} {item.extra_unit.name} "
                        f"({actual_quantity} {item.product.unit.name})"
                    )
                else:
                    actual_quantity = Decimal(item.quantity)
                    extra_unit_display = None

                items.append(
                    WarehouseMovementItemData(
                        product_name=item.product.name,
                        product_code=item.product.code,
                        unit_name=item.product.unit.name,
                        quantity=actual_quantity,
                        extra_unit_name=extra_unit_display,
                    )
                )

            # Build movement data
            report_data.append(
                WarehouseMovementData(
                    transaction_id=transaction.id,
                    reference_number=transaction.reference_number,
                    transaction_type=transaction.get_transaction_type_display(),
                    transaction_date=transaction.date.strftime("%Y-%m-%d"),
                    source_warehouse=(
                        transaction.source_warehouse.name
                        if transaction.source_warehouse
                        else None
                    ),
                    target_warehouse=(
                        transaction.target_warehouse.name
                        if transaction.target_warehouse
                        else None
                    ),
                    counterpart_warehouse=counterpart,
                    movement_direction=movement_direction,
                    created_by=(
                        transaction.created_by.full_name
                        if transaction.created_by
                        else None
                    ),
                    technician=(
                        transaction.technician.full_name
                        if transaction.technician
                        else None
                    ),
                    supplier=(
                        transaction.supplier.name if transaction.supplier else None
                    ),
                    client=(
                        transaction.client.full_name_ar if transaction.client else None
                    ),
                    invoice_number=transaction.invoice_number,
                    note=transaction.note or "",
                    manufactured_product_name=(
                        transaction.manufactured_product.name
                        if transaction.manufactured_product
                        else None
                    ),
                    items=items,
                )
            )

        return warehouse_name, report_data


class ExcelWarehouseMovementReportGenerator:
    """
    Excel generator for comprehensive warehouse movements report.
    """

    # Style constants
    COLOR_TITLE_BG = "D9E1F2"
    COLOR_TITLE_TEXT = "1F4E78"
    COLOR_HEADER_BG = "2E75B6"
    COLOR_HEADER_TEXT = "FFFFFF"
    COLOR_SUMMARY_BG = "70AD47"
    COLOR_SUMMARY_TEXT = "FFFFFF"
    COLOR_IN_BG = "FFF2CC"  # Yellow for incoming
    COLOR_OUT_BG = "FFE6E6"  # Light red for outgoing
    COLOR_ROW_ALT = "F2F2F2"

    def __init__(self):
        self.workbook = Workbook()
        self.sheet = self.workbook.active
        self.current_row = 1

    def generate(
        self,
        warehouse_name: str,
        report_data: list[WarehouseMovementData],
        category_names: list[str] | None = None,  # ✅ قائمة أسماء
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> bytes:
        self.sheet.title = "حركات المستودع"
        self.sheet.sheet_view.rightToLeft = True

        self.warehouse_name = warehouse_name
        self.category_names = category_names  # ✅ قائمة
        self.report_data = report_data
        self.from_date = from_date
        self.to_date = to_date

        # Build sections
        self._add_title()
        self._add_report_info()
        self._add_table_header()
        self._add_data_rows()
        self._add_summary()
        self._auto_adjust_columns()

        # Save to bytes
        output = BytesIO()
        self.workbook.save(output)
        output.seek(0)
        return output.getvalue()

    def _add_title(self):
        """Add report title"""
        from openpyxl.styles import Alignment, Font, PatternFill

        self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "تقرير حركات المستودع الشامل"
        cell.font = Font(name="Arial", size=16, bold=True, color=self.COLOR_TITLE_TEXT)
        cell.fill = PatternFill(
            start_color=self.COLOR_TITLE_BG,
            end_color=self.COLOR_TITLE_BG,
            fill_type="solid",
        )
        cell.alignment = Alignment(horizontal="center", vertical="center")
        self.sheet.row_dimensions[self.current_row].height = 30
        self.current_row += 1

    def _add_report_info(self):
        info_style = Font(name="Arial", size=11, bold=True)
        fill_style = PatternFill(
            start_color="E7E6E6", end_color="E7E6E6", fill_type="solid"
        )

        # Warehouse name
        self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = f"المستودع: {self.warehouse_name}"
        cell.font = info_style
        cell.fill = fill_style
        cell.alignment = Alignment(horizontal="right", vertical="center")
        self.current_row += 1

        # ✅ Categories (قائمة)
        if self.category_names:
            self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
            cell = self.sheet[f"A{self.current_row}"]
            categories_text = " ، ".join(self.category_names)
            cell.value = f"المجموعات: {categories_text}"
            cell.font = info_style
            cell.fill = fill_style
            cell.alignment = Alignment(horizontal="right", vertical="center")
            self.current_row += 1

        # Date range
        if self.from_date or self.to_date:
            self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
            cell = self.sheet[f"A{self.current_row}"]
            if self.from_date and self.to_date:
                cell.value = f"الفترة: من {self.from_date} إلى {self.to_date}"
            elif self.from_date:
                cell.value = f"من تاريخ: {self.from_date}"
            else:
                cell.value = f"حتى تاريخ: {self.to_date}"
            cell.font = info_style
            cell.fill = fill_style
            cell.alignment = Alignment(horizontal="right", vertical="center")
            self.current_row += 1

        # Report date
        self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = f"تاريخ التقرير: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        cell.font = info_style
        cell.fill = fill_style
        cell.alignment = Alignment(horizontal="right", vertical="center")
        self.current_row += 1

        # Total movements
        self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = f"عدد الحركات: {len(self.report_data)}"
        cell.font = info_style
        cell.fill = fill_style
        cell.alignment = Alignment(horizontal="right", vertical="center")
        self.current_row += 1

        # Add blank row
        self.current_row += 1

    def _add_table_header(self):
        """Add table header row"""
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

        headers = [
            "الرقم المرجعي",
            "التاريخ",
            "نوع الحركة",
            "الاتجاه",
            "المستودع المقابل",
            "الأصناف",
            "المستخدم",
            "جهة إضافية",
            "ملاحظات",
        ]

        header_font = Font(
            name="Arial", size=11, bold=True, color=self.COLOR_HEADER_TEXT
        )
        header_fill = PatternFill(
            start_color=self.COLOR_HEADER_BG,
            end_color=self.COLOR_HEADER_BG,
            fill_type="solid",
        )
        border = Border(
            left=Side(style="thin", color="000000"),
            right=Side(style="thin", color="000000"),
            top=Side(style="thin", color="000000"),
            bottom=Side(style="thin", color="000000"),
        )

        for col_num, header_text in enumerate(headers, start=1):
            cell = self.sheet.cell(row=self.current_row, column=col_num)
            cell.value = header_text
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border

        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

    def _add_data_rows(self):
        """Add movement data rows"""
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

        border = Border(
            left=Side(style="thin", color="CCCCCC"),
            right=Side(style="thin", color="CCCCCC"),
            top=Side(style="thin", color="CCCCCC"),
            bottom=Side(style="thin", color="CCCCCC"),
        )

        for idx, movement in enumerate(self.report_data):
            # Determine row color based on direction
            if movement.movement_direction == "IN":
                fill_color = self.COLOR_IN_BG
            else:
                fill_color = self.COLOR_OUT_BG

            fill = PatternFill(
                start_color=fill_color, end_color=fill_color, fill_type="solid"
            )

            # Movement direction symbol
            direction_symbol = (
                "← داخل" if movement.movement_direction == "IN" else "→ خارج"
            )

            # Additional party (supplier, client, technician, manufactured product)
            additional_party = ""
            if movement.supplier:
                additional_party = f"مورد: {movement.supplier}"
            elif movement.client:
                additional_party = f"عميل: {movement.client}"
            elif movement.technician:
                additional_party = f"فني: {movement.technician}"
            elif movement.manufactured_product_name:
                additional_party = f"منتج مُصنَّع: {movement.manufactured_product_name}"

            # ✅ Items summary - معالجة حالة عدم وجود أصناف
            if not movement.items:
                items_text = "لا توجد أصناف"
            elif len(movement.items) == 1:
                item = movement.items[0]
                if item.extra_unit_name:
                    items_text = f"{item.product_name} - {item.extra_unit_name}"
                else:
                    items_text = (
                        f"{item.product_name} - {item.quantity} {item.unit_name}"
                    )
            else:
                items_text = f"عدة أصناف ({len(movement.items)} صنف)"

            # Main row data
            row_data = [
                movement.reference_number,
                movement.transaction_date,
                movement.transaction_type,
                direction_symbol,
                movement.counterpart_warehouse,
                items_text,
                movement.created_by or "",
                additional_party,
                movement.note,
            ]

            # Write main row
            for col_num, value in enumerate(row_data, start=1):
                cell = self.sheet.cell(row=self.current_row, column=col_num)
                cell.value = value
                cell.font = Font(name="Arial", size=10)
                cell.fill = fill
                cell.alignment = Alignment(
                    horizontal="right", vertical="center", wrap_text=True
                )
                cell.border = border

            self.sheet.row_dimensions[self.current_row].height = 20
            self.current_row += 1

            # Add detail rows for multiple items
            if len(movement.items) > 1:
                for item in movement.items:
                    if item.extra_unit_name:
                        item_text = (
                            f"   • {item.product_name} ({item.product_code}) - "
                            f"{item.extra_unit_name}"
                        )
                    else:
                        item_text = (
                            f"   • {item.product_name} ({item.product_code}) - "
                            f"{item.quantity} {item.unit_name}"
                        )

                    # Merge cells for item detail
                    self.sheet.merge_cells(f"F{self.current_row}:I{self.current_row}")
                    cell = self.sheet[f"F{self.current_row}"]
                    cell.value = item_text
                    cell.font = Font(name="Arial", size=9, italic=True)
                    cell.fill = PatternFill(
                        start_color="FFFFFF", end_color="FFFFFF", fill_type="solid"
                    )
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                    cell.border = border

                    self.sheet.row_dimensions[self.current_row].height = 18
                    self.current_row += 1

    def _add_summary(self):
        """Add summary statistics"""
        from openpyxl.styles import Alignment, Font, PatternFill

        # Add blank row
        self.current_row += 1

        # Count IN and OUT movements
        in_count = sum(1 for m in self.report_data if m.movement_direction == "IN")
        out_count = sum(1 for m in self.report_data if m.movement_direction == "OUT")

        summary_font = Font(
            name="Arial", size=12, bold=True, color=self.COLOR_SUMMARY_TEXT
        )
        summary_fill = PatternFill(
            start_color=self.COLOR_SUMMARY_BG,
            end_color=self.COLOR_SUMMARY_BG,
            fill_type="solid",
        )

        # Summary title
        self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "ملخص الحركات"
        cell.font = summary_font
        cell.fill = summary_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        # IN movements
        self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = f"• حركات داخلة (IN): {in_count}"
        cell.font = Font(name="Arial", size=11, bold=True)
        cell.fill = PatternFill(
            start_color=self.COLOR_IN_BG, end_color=self.COLOR_IN_BG, fill_type="solid"
        )
        cell.alignment = Alignment(horizontal="right", vertical="center")
        self.current_row += 1

        # OUT movements
        self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = f"• حركات خارجة (OUT): {out_count}"
        cell.font = Font(name="Arial", size=11, bold=True)
        cell.fill = PatternFill(
            start_color=self.COLOR_OUT_BG,
            end_color=self.COLOR_OUT_BG,
            fill_type="solid",
        )
        cell.alignment = Alignment(horizontal="right", vertical="center")
        self.current_row += 1

        # Total
        self.sheet.merge_cells(f"A{self.current_row}:I{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = f"• المجموع الكلي: {len(self.report_data)}"
        cell.font = summary_font
        cell.fill = summary_fill
        cell.alignment = Alignment(horizontal="right", vertical="center")
        self.current_row += 1

    def _auto_adjust_columns(self):
        """Auto-adjust column widths"""
        column_widths = {
            "A": 15,  # الرقم المرجعي
            "B": 12,  # التاريخ
            "C": 15,  # نوع الحركة
            "D": 12,  # الاتجاه
            "E": 20,  # المستودع المقابل
            "F": 35,  # الأصناف
            "G": 18,  # المستخدم
            "H": 20,  # جهة إضافية
            "I": 30,  # ملاحظات
        }

        for col_letter, width in column_widths.items():
            self.sheet.column_dimensions[col_letter].width = width
