from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.apps import apps
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.worksheet.page import PageMargins

Transaction = apps.get_model("inventory", "Transaction")
StockBalance = apps.get_model("inventory", "StockBalance")
ExtraUnit = apps.get_model("inventory", "ExtraUnit")


@dataclass
class ContractExchangeItemData:
    """Data structure for exchange transaction item with cost information"""

    product_name: str
    product_code: str
    unit: str  # "حبة" أو "كرتون (20 حبة)"
    quantity: int
    cost: Decimal  # Unit cost
    total_cost: Decimal  # Total cost (cost * quantity)


@dataclass
class ContractExchangeTransactionData:
    """Data structure for exchange transaction"""

    reference_number: str
    date: str
    created_by: str | None
    items: list[ContractExchangeItemData]


@dataclass
class CostCenterReportData:
    """Data structure for cost center report"""

    report_date: str
    contract_number: str
    client_name: str
    transactions: list[ContractExchangeTransactionData]


# ============================================================
# تعديل الـ Data Class - أضف الحقول الجديدة
# ============================================================


@dataclass
class MaintenanceContractExportData:
    customer_name: str
    phone_number: str
    maintenance_contract_no: str
    elevator_no: str
    region_name: str
    district_name: str
    next_visit_date: str
    last_visit_date: str
    has_warranty: bool
    days_overdue: int  # ✅ جديد


@dataclass
class MaintenanceContractsReportData:
    """Complete report data with metadata"""

    report_date: str
    contracts: list[MaintenanceContractExportData]
    total_count: int


@dataclass
class ExecutedManufacturingData:
    """Data structure for executed manufacturing request row"""

    client_name: str  # اسم العميل
    sales_rep_name: str  # اسم المندوب
    contract_number: str  # رقم العقد
    transition_type: str  # المرحلة المنجزة
    execution_date: str  # تاريخ التنفيذ


@dataclass
class ExecutedManufacturingReportData:
    """Complete executed manufacturing report data with metadata"""

    report_date: str
    from_date: str | None
    to_date: str | None
    requests: list[ExecutedManufacturingData]
    total_count: int


@dataclass
class ContractExportData:
    """Data structure for contract export row"""

    # معلومات العميل
    client_id: str  # رقم العميل (ID)
    client_name: str  # اسم العميل
    client_phone: str  # رقم الجوال

    # معلومات العقد
    contract_id: str  # رقم العقد (ID)
    contract_number: str  # رقم العقد
    contract_date: str  # تاريخ العقد
    contract_status: str  # حالة العقد (معربة)
    contract_city: str  # مدينة العقد
    contract_region: str  # منطقة العقد

    # معلومات مندوب المبيعات
    sales_rep_id: str  # رقم المندوب (ID)
    sales_rep_name: str  # اسم المندوب
    sales_rep_phone: str  # رقم المندوب


@dataclass
class ContractsReportData:
    """Complete contracts report data with metadata"""

    report_date: str
    contracts: list[ContractExportData]
    total_count: int


class CostCenterReportService:
    """
    Service for generating cost center reports for contract exchange transactions.
    Fetches all exchange transactions and calculates costs from stock balances.
    """

    @classmethod
    def get_cost_center_report(
        cls,
        contract_id: int,
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> CostCenterReportData:
        """
        Get cost center report for a specific contract.

        Args:
            contract_id: The contract ID to generate report for
            from_date: Optional start date filter (ISO format YYYY-MM-DD)
            to_date: Optional end date filter (ISO format YYYY-MM-DD)

        Returns:
            CostCenterReportData containing contract info and exchange transactions
        """
        from datetime import datetime

        from apps.contracts.models import Contract

        # Fetch contract
        contract = Contract.objects.select_related("client").get(id=contract_id)

        # Build filter
        filters = {"contract_id": contract_id, "transaction_type": "exchange"}

        if from_date:
            filters["date__gte"] = datetime.fromisoformat(from_date).date()
        if to_date:
            filters["date__lte"] = datetime.fromisoformat(to_date).date()

        # Fetch all exchange transactions for this contract
        transactions = (
            Transaction.objects.filter(**filters)
            .select_related("source_warehouse")
            .prefetch_related(
                "stock_transaction_items__product__unit",
                "stock_transaction_items__extra_unit",
            )
            .order_by("date")
        )

        # Build transaction data
        transaction_data_list = []
        for tx in transactions:
            items = cls._build_transaction_items(tx)
            # Get created by name safely
            if tx.created_by:
                full_name = tx.created_by.full_name or ""
                created_by_name = full_name.strip() if full_name.strip() else "غير محدد"
            else:
                created_by_name = "غير محدد"

            tx_data = ContractExchangeTransactionData(
                reference_number=tx.reference_number,
                date=tx.date.strftime("%Y-%m-%d"),
                created_by=created_by_name,
                items=items,
            )
            transaction_data_list.append(tx_data)

        # Build final report data
        return CostCenterReportData(
            report_date=date.today().strftime("%Y-%m-%d"),
            contract_number=contract.contract_number,
            client_name=contract.client.full_name_ar if contract.client else "غير محدد",
            transactions=transaction_data_list,
        )

    @classmethod
    def _build_transaction_items(cls, transaction) -> list[ContractExchangeItemData]:
        """Build item list with cost information for a transaction"""
        items = []
        for item in transaction.stock_transaction_items.all():
            product = item.product

            # Get unit display
            unit_name = product.unit.name
            if item.extra_unit:
                unit_display = (
                    f"{item.extra_unit.name} ({item.extra_unit.quantity} {unit_name})"
                )
            else:
                unit_display = unit_name

            # Calculate cost from stock balances
            cost = cls._get_product_cost(product, transaction.source_warehouse)

            # Create item data
            item_data = ContractExchangeItemData(
                product_name=product.name,
                product_code=product.code,
                unit=unit_display,
                quantity=item.quantity,
                cost=cost,
                total_cost=cost * item.quantity,
            )
            items.append(item_data)

        return items

    @classmethod
    def _get_product_cost(cls, product, warehouse) -> Decimal:
        """
        Get weighted average cost for a product in a warehouse.
        Uses StockBalance.avg_price.
        """
        balances = StockBalance.objects.filter(product=product, warehouse=warehouse)

        if not balances.exists():
            return Decimal("0")

        # Calculate weighted average
        total_qty = 0
        total_value = Decimal("0")

        for balance in balances:
            total_qty += balance.quantity
            total_value += Decimal(str(balance.avg_price)) * balance.quantity

        if total_qty == 0:
            return Decimal("0")

        return total_value / total_qty


class MaintenanceContractExportService:
    """
    Service for generating maintenance contracts export data.
    البيانات كلها من موديل عقد الصيانة حصراً
    """

    @classmethod
    def get_maintenance_contracts_export(
        cls, queryset
    ) -> MaintenanceContractsReportData:
        from datetime import datetime

        # تحسين الـ query - من عقد الصيانة حصراً
        queryset = queryset.select_related(
            "district",
            "subscription",
            "elevator",
        ).prefetch_related(
            "schedule_visits",
        )

        if not queryset.query.low_mark and not queryset.query.high_mark:
            queryset = queryset.order_by("id")

        contracts_data = []
        for mc in queryset:
            contract_data = MaintenanceContractExportData(
                customer_name=cls._format_customer_name(mc),
                phone_number=cls._format_phone_number(mc),
                maintenance_contract_no=mc.contract_no or "غير محدد",
                elevator_no=cls._format_elevator_no(mc),
                region_name=cls._format_region_name(mc),
                district_name=cls._format_district_name(mc),
                next_visit_date=cls._format_next_visit_date(mc),
                last_visit_date=cls._format_last_visit_date(mc),
                has_warranty=mc.has_warranty or False,
                days_overdue=cls._calculate_days_overdue(mc),  # ✅ جديد
            )
            contracts_data.append(contract_data)

        report_data = MaintenanceContractsReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            contracts=contracts_data,
            total_count=len(contracts_data),
        )

        return report_data

    @classmethod
    def _format_customer_name(cls, mc) -> str:
        """Format customer name - من عقد الصيانة حصراً."""
        if mc.client_name and mc.client_name.strip():
            return mc.client_name.strip()
        return "غير محدد"

    @classmethod
    def _format_phone_number(cls, mc) -> str:
        """Format phone number - من عقد الصيانة حصراً."""
        if mc.client_phone:
            phone_str = str(mc.client_phone).strip()
            if phone_str:
                return phone_str
        return "غير محدد"

    @classmethod
    def _format_elevator_no(cls, mc) -> str:
        """Format elevator number - من عقد الصيانة حصراً."""
        if mc.elevator and mc.elevator.elevator_no:
            return str(mc.elevator.elevator_no).strip()
        return "غير محدد"

    @classmethod
    def _format_region_name(cls, mc) -> str:
        """Format region name - من عقد الصيانة حصراً."""
        if mc.region and mc.region.strip():
            return mc.region.strip()
        return "غير محدد"

    @classmethod
    def _calculate_days_overdue(cls, mc) -> int:
        """حساب أيام التأخير من أقدم زيارة متأخرة"""
        from django.utils import timezone

        today = timezone.now().date()

        # من الـ annotation إذا موجود
        if hasattr(mc, "earliest_overdue_date") and mc.earliest_overdue_date:
            return (today - mc.earliest_overdue_date).days

        # fallback: حساب يدوي
        overdue_visit = (
            mc.schedule_visits.filter(
                visit_date__lte=today, completion_date__isnull=True
            )
            .order_by("visit_date")
            .first()
        )
        if overdue_visit:
            return (today - overdue_visit.visit_date).days
        return 0

    @classmethod
    def _format_district_name(cls, mc) -> str:
        """Format district name - من عقد الصيانة حصراً."""
        if mc.district and mc.district.name:
            return mc.district.name.strip()
        return "غير محدد"

    @classmethod
    def _format_next_visit_date(cls, mc) -> str:
        """
        أقدم زيارة غير منفذة بالترتيب (ديناميكي).
        يستخدم next_visit_date property من الموديل
        """
        next_date = mc.next_visit_date
        if next_date:
            return next_date.strftime("%Y-%m-%d")
        return "لا توجد زيارة مجدولة"

    @classmethod
    def _format_last_visit_date(cls, mc) -> str:
        """تاريخ آخر زيارة منفذة — من الـ annotation أو من الموديل."""
        # من الـ annotation إذا موجود (OverdueMaintenanceContractViewSet)
        if hasattr(mc, "last_completed_date") and mc.last_completed_date:
            return mc.last_completed_date.strftime("%Y-%m-%d")
        # fallback: من الـ schedule_visits مباشرة
        last_visit = (
            mc.schedule_visits.filter(completion_date__isnull=False)
            .order_by("-completion_date")
            .first()
        )
        if last_visit:
            return last_visit.completion_date.strftime("%Y-%m-%d")
        return "لا توجد زيارة سابقة"


class ContractExportService:
    """
    Service for generating contracts export data.
    Fetches contracts with optimized queries and translates status values.
    """

    # Status translations (Arabic)
    STATUS_TRANSLATIONS = {
        "pending": "قيد الانتظار",
        "stage_one": "المرحلة الأولى",
        "stage_two": "المرحلة الثانية",
        "stage_three": "المرحلة الثالثة",
        "maintenance": "صيانة",
    }

    @classmethod
    def get_contracts_export(cls, queryset) -> ContractsReportData:
        """
        Get contracts export data.

        Args:
            queryset: Pre-filtered Contract queryset

        Returns:
            ContractsReportData with contract information
        """
        from datetime import datetime

        # Optimize query with select_related (but don't reorder if already sliced)
        queryset = queryset.select_related(
            "client",  # For client data
            "client__sales_rep",  # For sales rep data
        )

        # Only apply ordering if queryset is not already sliced
        if not queryset.query.low_mark and not queryset.query.high_mark:
            queryset = queryset.order_by("-creating_date")

        # Build contract data list
        contracts_data = []
        for contract in queryset:
            # Client information
            client_id = str(contract.client.id)
            client_name = cls._format_customer_name(contract.client)
            client_phone = cls._format_phone_number(contract.client.phone_number)

            # Contract information
            contract_id = str(contract.id)
            contract_number = contract.contract_number
            contract_date = cls._format_date(contract.creating_date)
            contract_status = cls._translate_status(contract.status)
            contract_city = cls._format_text_field(contract.city)
            contract_region = cls._format_text_field(contract.region)

            # Sales rep information
            if contract.client.sales_rep:
                sales_rep_id = str(contract.client.sales_rep.id)
                sales_rep_name = cls._format_sales_rep_name(contract.client.sales_rep)
                sales_rep_phone = cls._format_phone_number(
                    contract.client.sales_rep.phone_number
                )
            else:
                sales_rep_id = "غير محدد"
                sales_rep_name = "غير محدد"
                sales_rep_phone = "غير محدد"

            contract_data = ContractExportData(
                client_id=client_id,
                client_name=client_name,
                client_phone=client_phone,
                contract_id=contract_id,
                contract_number=contract_number,
                contract_date=contract_date,
                contract_status=contract_status,
                contract_city=contract_city,
                contract_region=contract_region,
                sales_rep_id=sales_rep_id,
                sales_rep_name=sales_rep_name,
                sales_rep_phone=sales_rep_phone,
            )
            contracts_data.append(contract_data)

        # Build report data
        report_data = ContractsReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            contracts=contracts_data,
            total_count=len(contracts_data),
        )

        return report_data  # noqa

    @classmethod
    def _format_customer_name(cls, client) -> str:
        """Format customer name with Arabic as primary, English as fallback."""
        if client.full_name_ar and client.full_name_ar.strip():
            return client.full_name_ar.strip()
        if client.full_name_en and client.full_name_en.strip():
            return client.full_name_en.strip()
        return "غير محدد"

    @classmethod
    def _format_sales_rep_name(cls, sales_rep) -> str:
        """Format sales rep name."""
        if hasattr(sales_rep, "user") and sales_rep.user:
            first_name = sales_rep.user.first_name or ""
            last_name = sales_rep.user.last_name or ""
            full_name = f"{first_name} {last_name}".strip()
            if full_name:
                return full_name
        return "غير محدد"

    @classmethod
    def _format_phone_number(cls, phone) -> str:
        """Format phone number with NULL handling."""
        if phone:
            phone_str = str(phone).strip()
            if phone_str:
                return phone_str
        return "غير محدد"

    @classmethod
    def _format_date(cls, date_obj) -> str:
        """Format date object to Arabic-friendly string."""
        if date_obj:
            return date_obj.strftime("%Y-%m-%d")
        return "غير محدد"

    @classmethod
    def _format_text_field(cls, text: str | None) -> str:
        """Format text field with NULL handling."""
        if text and text.strip():
            return text.strip()
        return "غير محدد"

    @classmethod
    def _translate_status(cls, status: str) -> str:
        """Translate contract status from English to Arabic."""
        return cls.STATUS_TRANSLATIONS.get(status, status)


class ExcelCostCenterReportGenerator:
    """
    Excel generator for cost center reports with professional styling.
    """

    # Color palette
    PRIMARY = "2C3E50"  # Dark blue-gray
    ACCENT = "3498DB"  # Bright blue
    SUCCESS = "27AE60"  # Green
    WARNING = "E67E22"  # Orange
    INFO = "ECF0F1"  # Light gray

    def __init__(self, report_data: CostCenterReportData):
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "تقرير مركز الكلفة"
        self.current_row = 1

    def generate(self) -> bytes:
        """Generate Excel file as bytes"""
        self._setup_styles()
        self._add_title()
        self._add_report_info()
        self._add_transactions_section()
        self._auto_adjust_columns()

        # Save to bytes
        from io import BytesIO

        buffer = BytesIO()
        self.wb.save(buffer)
        return buffer.getvalue()

    def _setup_styles(self):
        """Setup reusable styles"""
        self.title_font = Font(name="Arial", size=18, bold=True, color="FFFFFF")
        self.title_fill = PatternFill(
            start_color=self.PRIMARY, end_color=self.PRIMARY, fill_type="solid"
        )

        self.header_font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
        self.header_fill = PatternFill(
            start_color=self.ACCENT, end_color=self.ACCENT, fill_type="solid"
        )

        self.info_label_font = Font(
            name="Arial", size=11, bold=True, color=self.PRIMARY
        )
        self.info_value_font = Font(name="Arial", size=11, color="000000")

        self.section_fill = PatternFill(
            start_color=self.INFO, end_color=self.INFO, fill_type="solid"
        )
        self.section_font = Font(name="Arial", size=11, bold=True, color=self.PRIMARY)

        self.alt_row_fill = PatternFill(
            start_color="F8F9FA", end_color="F8F9FA", fill_type="solid"
        )

        self.border_thin = Border(
            left=Side(style="thin", color="CCCCCC"),
            right=Side(style="thin", color="CCCCCC"),
            top=Side(style="thin", color="CCCCCC"),
            bottom=Side(style="thin", color="CCCCCC"),
        )

        self.border_thick = Border(
            left=Side(style="thick", color=self.PRIMARY),
            right=Side(style="thick", color=self.PRIMARY),
            top=Side(style="thick", color=self.PRIMARY),
            bottom=Side(style="thick", color=self.PRIMARY),
        )

    def _add_title(self):
        """Add report title"""
        self.ws.merge_cells(f"A{self.current_row}:E{self.current_row}")
        cell = self.ws[f"A{self.current_row}"]
        cell.value = "📊 تقرير مركز الكلفة - حركات الصرف"
        cell.font = self.title_font
        cell.fill = self.title_fill
        cell.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )
        self.ws.row_dimensions[self.current_row].height = 30
        self.current_row += 2

    def _add_report_info(self):
        """Add report metadata section"""
        # Report Date (value on right, label on left)
        self.ws[f"E{self.current_row}"] = self.report_data.report_date
        self.ws[f"E{self.current_row}"].font = self.info_value_font
        self.ws.merge_cells(f"A{self.current_row}:D{self.current_row}")
        self.ws[f"A{self.current_row}"] = "📅 تاريخ التقرير"
        self.ws[f"A{self.current_row}"].font = self.info_label_font
        self.current_row += 1

        # Contract Number
        self.ws[f"E{self.current_row}"] = self.report_data.contract_number
        self.ws[f"E{self.current_row}"].font = self.info_value_font
        self.ws.merge_cells(f"A{self.current_row}:D{self.current_row}")
        self.ws[f"A{self.current_row}"] = "📋 رقم العقد"
        self.ws[f"A{self.current_row}"].font = self.info_label_font
        self.current_row += 1

        # Client Name
        self.ws[f"E{self.current_row}"] = self.report_data.client_name
        self.ws[f"E{self.current_row}"].font = self.info_value_font
        self.ws.merge_cells(f"A{self.current_row}:D{self.current_row}")
        self.ws[f"A{self.current_row}"] = "👤 اسم العميل"
        self.ws[f"A{self.current_row}"].font = self.info_label_font
        self.current_row += 2

    def _add_transactions_section(self):
        """Add transactions with items"""
        if not self.report_data.transactions:
            # Add warning message
            self.ws.merge_cells(f"A{self.current_row}:E{self.current_row}")
            cell = self.ws[f"A{self.current_row}"]
            cell.value = "⚠️ لا توجد حركات صرف لهذا العقد"
            cell.font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
            cell.fill = PatternFill(
                start_color="E74C3C", end_color="E74C3C", fill_type="solid"
            )
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.current_row += 1
            return

        for tx in self.report_data.transactions:
            self._add_transaction_block(tx)

    def _add_transaction_block(self, tx: ContractExchangeTransactionData):
        """Add a single transaction block with its items"""
        # Transaction header
        self.ws.merge_cells(f"A{self.current_row}:E{self.current_row}")
        cell = self.ws[f"A{self.current_row}"]
        cell.value = f"🔢 {tx.reference_number} - {tx.date}"
        cell.font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill(
            start_color=self.WARNING, end_color=self.WARNING, fill_type="solid"
        )
        cell.alignment = Alignment(horizontal="center", vertical="center")
        self.current_row += 1

        # Created by info (value on right, label on left)
        self.ws[f"E{self.current_row}"] = tx.created_by or "غير محدد"
        self.ws[f"E{self.current_row}"].font = self.info_value_font
        self.ws.merge_cells(f"A{self.current_row}:D{self.current_row}")
        self.ws[f"A{self.current_row}"] = "👤 اسم المستخدم"
        self.ws[f"A{self.current_row}"].font = self.info_label_font
        self.current_row += 1

        # Column headers (from right to left: A=الصنف, B=الكود, C=الوحدة, D=الكمية, E=الكلفة)
        headers_map = {
            1: "الصنف",
            2: "الكود",
            3: "الوحدة",
            4: "الكمية",
            5: "الكلفة / الكلفة الإجمالية",
        }
        for col_num, header in headers_map.items():
            cell = self.ws.cell(row=self.current_row, column=col_num)
            cell.value = header
            cell.font = self.header_font
            cell.fill = self.header_fill
            cell.alignment = Alignment(
                horizontal="center", vertical="center", wrap_text=True
            )
            cell.border = self.border_thin

        self.ws.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        # Items
        is_alt_row = False
        for item in tx.items:
            cells_to_format = []

            # Product name (Column 1 - rightmost)
            cell = self.ws.cell(row=self.current_row, column=1)
            cell.value = item.product_name
            cell.alignment = Alignment(
                horizontal="right", vertical="center", wrap_text=True
            )
            cells_to_format.append(cell)

            # Product code (Column 2)
            cell = self.ws.cell(row=self.current_row, column=2)
            cell.value = item.product_code
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cells_to_format.append(cell)

            # Unit (Column 3)
            cell = self.ws.cell(row=self.current_row, column=3)
            cell.value = item.unit
            cell.alignment = Alignment(
                horizontal="center", vertical="center", wrap_text=True
            )
            cells_to_format.append(cell)

            # Quantity (Column 4)
            cell = self.ws.cell(row=self.current_row, column=4)
            cell.value = item.quantity
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.number_format = "0"
            cells_to_format.append(cell)

            # Cost / Total Cost (Column 5 - leftmost)
            cell = self.ws.cell(row=self.current_row, column=5)
            cell.value = f"{float(item.cost):.2f} / {float(item.total_cost):.2f}"
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.number_format = "0.00"
            cells_to_format.append(cell)

            # Apply formatting
            fill = self.alt_row_fill if is_alt_row else PatternFill()
            for cell in cells_to_format:
                cell.border = self.border_thin
                cell.fill = fill
                cell.font = Font(name="Arial", size=10)

            self.ws.row_dimensions[self.current_row].height = 20
            is_alt_row = not is_alt_row
            self.current_row += 1

        self.current_row += 1

    def _auto_adjust_columns(self):
        """Set fixed column widths for better layout"""
        column_widths = {
            1: 25,  # Product name
            2: 15,  # Code
            3: 20,  # Unit
            4: 12,  # Quantity
            5: 30,  # Cost / Total Cost
        }

        for col_num, width in column_widths.items():
            self.ws.column_dimensions[get_column_letter(col_num)].width = width


class ExcelMaintenanceContractExportGenerator:
    """
    Excel generator for maintenance contracts export.
    Optimized for A4 Landscape printing.
    """

    # Color scheme
    PRIMARY = "2C3E50"
    ACCENT = "3498DB"
    ROW_ALT = "F2F2F2"
    TEXT_WHITE = "FFFFFF"
    WARNING = "E67E22"
    REGION_BG = "2C3E50"  # خلفية صف المنطقة
    DISTRICT_BG = "D6EAF8"  # خلفية صف الحي

    # Layout — 8 أعمدة (بدون المنطقة والحي)
    TOTAL_COLS = 9
    LAST_COL_LETTER = "I"

    def __init__(self, report_data: MaintenanceContractsReportData):
        """Initialize generator with report data"""
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "عقود الصيانة"
        self.current_row = 1

    def generate(self) -> bytes:
        """Generate Excel file as bytes"""
        # Setup RTL for Arabic
        self.ws.sheet_view.rightToLeft = True

        # Page setup for A4 Landscape
        self._setup_page()

        # Add sections
        self._add_header()

        if self.report_data.contracts:
            self._add_table_header()
            self._add_data_rows()
        else:
            self._add_empty_state()

        # Apply fixed column widths
        self._apply_column_widths()

        # Save to bytes
        from io import BytesIO

        buffer = BytesIO()
        self.wb.save(buffer)
        return buffer.getvalue()

    def _setup_page(self):
        """Configure page for A4 Landscape printing"""
        self.ws.page_setup.paperSize = self.ws.PAPERSIZE_A4
        self.ws.page_setup.orientation = self.ws.ORIENTATION_LANDSCAPE
        self.ws.page_setup.fitToWidth = 1
        self.ws.page_setup.fitToHeight = 0  # unlimited pages vertically
        self.ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)

        # Tight margins (in inches)
        self.ws.page_margins = PageMargins(
            left=0.4, right=0.4, top=0.5, bottom=0.5, header=0.2, footer=0.2
        )

    def _add_header(self):
        """Add compact title + metadata in one section"""
        # Row 1: Title
        self.ws.merge_cells(
            f"A{self.current_row}:{self.LAST_COL_LETTER}{self.current_row}"
        )
        title_cell = self.ws[f"A{self.current_row}"]
        title_cell.value = "📋 تقرير عقود الصيانة"
        title_cell.font = Font(bold=True, size=14, color=self.TEXT_WHITE, name="Arial")
        title_cell.fill = PatternFill(
            start_color=self.PRIMARY, end_color=self.PRIMARY, fill_type="solid"
        )
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        self.ws.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        # Row 2: Metadata in one row
        meta_cell_a = self.ws[f"A{self.current_row}"]
        meta_cell_a.value = f"📅 {self.report_data.report_date}   |   📊 عدد العقود: {self.report_data.total_count}"
        meta_cell_a.font = Font(size=9, name="Arial", color="555555")
        meta_cell_a.alignment = Alignment(horizontal="center", vertical="center")
        self.ws.merge_cells(
            f"A{self.current_row}:{self.LAST_COL_LETTER}{self.current_row}"
        )
        self.ws.row_dimensions[self.current_row].height = 18
        self.current_row += 1

        # Set print title rows
        self.ws.print_title_rows = f"1:{self.current_row}"

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "#",  # Row number
            "اسم العميل",  # Customer Name
            "رقم الهاتف",  # Phone Number
            "رقم الاشتراك",  # Maintenance Contract Number
            "رقم المصعد",  # Elevator Number
            "موعد الزيارة المستحقة",  # Due Visit Date
            "تاريخ آخر زيارة",  # Last Visit Date
            "أيام التأخير",
            "الضمان",  # Warranty
        ]

        for col_idx, header_text in enumerate(headers, start=1):
            cell = self.ws.cell(row=self.current_row, column=col_idx)
            cell.value = header_text
            cell.font = Font(bold=True, size=11, color=self.TEXT_WHITE, name="Arial")
            cell.fill = PatternFill(
                start_color=self.ACCENT, end_color=self.ACCENT, fill_type="solid"
            )
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = Border(
                left=Side(style="thin", color="000000"),
                right=Side(style="thin", color="000000"),
                top=Side(style="thin", color="000000"),
                bottom=Side(style="thin", color="000000"),
            )

        self.ws.row_dimensions[self.current_row].height = 22

        # Update print title to include table header
        self.ws.print_title_rows = f"1:{self.current_row}"

        self.current_row += 1

    def _add_region_row(self, region_name: str):
        """Add a region separator row"""
        self.ws.merge_cells(
            f"A{self.current_row}:{self.LAST_COL_LETTER}{self.current_row}"
        )
        cell = self.ws[f"A{self.current_row}"]
        cell.value = f"📍 منطقة: {region_name}"
        cell.font = Font(bold=True, size=12, color=self.TEXT_WHITE, name="Arial")
        cell.fill = PatternFill(
            start_color=self.REGION_BG, end_color=self.REGION_BG, fill_type="solid"
        )
        cell.alignment = Alignment(horizontal="center", vertical="center")
        self.ws.row_dimensions[self.current_row].height = 20
        self.current_row += 1

    def _add_district_row(self, district_name: str):
        """Add a district separator row"""
        self.ws.merge_cells(
            f"A{self.current_row}:{self.LAST_COL_LETTER}{self.current_row}"
        )
        cell = self.ws[f"A{self.current_row}"]
        cell.value = f"🏘️ حي: {district_name}"
        cell.font = Font(bold=True, size=11, color=self.PRIMARY, name="Arial")
        cell.fill = PatternFill(
            start_color=self.DISTRICT_BG, end_color=self.DISTRICT_BG, fill_type="solid"
        )
        cell.alignment = Alignment(horizontal="right", vertical="center")
        self.ws.row_dimensions[self.current_row].height = 18
        self.current_row += 1

    def _add_data_rows(self):
        """Add data rows grouped by region then district"""
        # ✅ ترتيب حسب المنطقة ثم الحي
        contracts = sorted(
            self.report_data.contracts, key=lambda c: (c.region_name, c.district_name)
        )

        current_region = None
        current_district = None
        row_counter = 0  # للتلوين المتعاقب داخل كل مجموعة

        for contract in contracts:
            # ✅ صف المنطقة إذا تغيرت
            if contract.region_name != current_region:
                current_region = contract.region_name
                current_district = None
                row_counter = 0
                self._add_region_row(current_region)

            # ✅ صف الحي إذا تغير
            if contract.district_name != current_district:
                current_district = contract.district_name
                row_counter = 0
                self._add_district_row(current_district)

            fill_color = self.ROW_ALT if row_counter % 2 == 1 else None

            cells_data = [
                (row_counter + 1, "center"),  # Row number
                (contract.customer_name, "right"),  # Customer Name
                (contract.phone_number, "center"),  # Phone Number
                (contract.maintenance_contract_no, "center"),  # Maintenance Contract No
                (contract.elevator_no, "center"),  # Elevator Number
                (contract.next_visit_date, "center"),  # Due Visit Date
                (contract.last_visit_date, "center"),  # Last Visit Date
                (contract.days_overdue, "center"),  # ✅ جديد
                (
                    "✅ ساري" if contract.has_warranty else "❌ منتهي",
                    "center",
                ),  # Warranty
            ]

            for col_idx, (value, alignment) in enumerate(cells_data, start=1):
                cell = self.ws.cell(row=self.current_row, column=col_idx)
                cell.value = value
                cell.font = Font(size=11, name="Arial")
                cell.alignment = Alignment(horizontal=alignment, vertical="center")

                if fill_color:
                    cell.fill = PatternFill(
                        start_color=fill_color, end_color=fill_color, fill_type="solid"
                    )

                cell.border = Border(
                    left=Side(style="thin", color="D3D3D3"),
                    right=Side(style="thin", color="D3D3D3"),
                    top=Side(style="thin", color="D3D3D3"),
                    bottom=Side(style="thin", color="D3D3D3"),
                )

            self.ws.row_dimensions[self.current_row].height = 18
            self.current_row += 1
            row_counter += 1

    def _add_empty_state(self):
        """Add empty state message when no contracts found"""
        self.ws.merge_cells(
            f"A{self.current_row}:{self.LAST_COL_LETTER}{self.current_row}"
        )
        empty_cell = self.ws[f"A{self.current_row}"]
        empty_cell.value = "⚠️ لا توجد عقود صيانة مطابقة للفلاتر"
        empty_cell.font = Font(bold=True, size=11, name="Arial")
        empty_cell.fill = PatternFill(
            start_color=self.WARNING, end_color=self.WARNING, fill_type="solid"
        )
        empty_cell.alignment = Alignment(horizontal="center", vertical="center")
        self.ws.row_dimensions[self.current_row].height = 25

    def _apply_column_widths(self):
        """Apply fixed column widths optimized for A4 Landscape"""
        # #, اسم العميل, رقم الهاتف, رقم الاشتراك, رقم المصعد, موعد الزيارة, آخر زيارة, الضمان
        widths = [5, 22, 14, 14, 12, 18, 18, 12, 10]

        for col_num in range(1, self.TOTAL_COLS + 1):
            column_letter = get_column_letter(col_num)
            self.ws.column_dimensions[column_letter].width = widths[col_num - 1]


class ExcelContractExportGenerator:
    """
    Excel generator for contracts export with professional styling.
    Uses same styling as maintenance contracts export.
    """

    # Color scheme (same as maintenance contracts)
    PRIMARY = "2C3E50"  # Dark blue-gray for title
    ACCENT = "3498DB"  # Bright blue for headers
    ROW_ALT = "F2F2F2"  # Alternating rows
    TEXT_WHITE = "FFFFFF"
    WARNING = "E67E22"  # Orange for warnings

    def __init__(self, report_data: ContractsReportData):
        """Initialize generator with report data"""
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "العقود"
        self.current_row = 1

    def generate(self) -> bytes:
        """Generate Excel file as bytes"""
        # Setup RTL for Arabic
        self.ws.sheet_view.rightToLeft = True

        # Add sections
        self._add_title()
        self._add_metadata()

        if self.report_data.contracts:
            self._add_table_header()
            self._add_data_rows()
        else:
            self._add_empty_state()

        self._auto_adjust_columns()

        # Save to bytes
        from io import BytesIO

        buffer = BytesIO()
        self.wb.save(buffer)
        return buffer.getvalue()

    def _add_title(self):
        """Add report title section"""
        # Merge cells for title (A to L - 12 columns)
        self.ws.merge_cells(f"A{self.current_row}:L{self.current_row}")
        title_cell = self.ws[f"A{self.current_row}"]

        # Set title text
        title_cell.value = "📋 تقرير العقود"

        # Style title
        title_cell.font = Font(bold=True, size=18, color=self.TEXT_WHITE, name="Arial")
        title_cell.fill = PatternFill(
            start_color=self.PRIMARY, end_color=self.PRIMARY, fill_type="solid"
        )
        title_cell.alignment = Alignment(horizontal="center", vertical="center")

        # Set row height
        self.ws.row_dimensions[self.current_row].height = 30

        self.current_row += 2  # Skip a row

    def _add_metadata(self):
        """Add report metadata section"""
        # Report date
        date_label_cell = self.ws[f"A{self.current_row}"]
        date_label_cell.value = "📅 تاريخ التقرير"
        date_label_cell.font = Font(bold=True, size=11, name="Arial")
        date_label_cell.alignment = Alignment(horizontal="right")

        self.ws.merge_cells(f"A{self.current_row}:K{self.current_row}")

        date_value_cell = self.ws[f"L{self.current_row}"]
        date_value_cell.value = self.report_data.report_date
        date_value_cell.font = Font(size=11, name="Arial")
        date_value_cell.alignment = Alignment(horizontal="center")

        self.current_row += 1

        # Total count
        count_label_cell = self.ws[f"A{self.current_row}"]
        count_label_cell.value = "📊 عدد العقود"
        count_label_cell.font = Font(bold=True, size=11, name="Arial")
        count_label_cell.alignment = Alignment(horizontal="right")

        self.ws.merge_cells(f"A{self.current_row}:K{self.current_row}")

        count_value_cell = self.ws[f"L{self.current_row}"]
        count_value_cell.value = self.report_data.total_count
        count_value_cell.font = Font(size=11, name="Arial")
        count_value_cell.alignment = Alignment(horizontal="center")

        self.current_row += 2  # Skip a row before table

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "رقم العميل (ID)",  # Client ID
            "اسم العميل",  # Client Name
            "رقم الجوال",  # Client Phone
            "رقم العقد (ID)",  # Contract ID
            "رقم العقد",  # Contract Number
            "تاريخ العقد",  # Contract Date
            "حالة العقد",  # Contract Status
            "المدينة",  # City
            "المنطقة",  # Region
            "رقم المندوب (ID)",  # Sales Rep ID
            "اسم المندوب",  # Sales Rep Name
            "رقم المندوب",  # Sales Rep Phone
        ]

        # Add headers
        for col_idx, header_text in enumerate(headers, start=1):
            cell = self.ws.cell(row=self.current_row, column=col_idx)
            cell.value = header_text

            # Style header
            cell.font = Font(bold=True, size=12, color=self.TEXT_WHITE, name="Arial")
            cell.fill = PatternFill(
                start_color=self.ACCENT, end_color=self.ACCENT, fill_type="solid"
            )
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = Border(
                left=Side(style="thin", color="000000"),
                right=Side(style="thin", color="000000"),
                top=Side(style="thin", color="000000"),
                bottom=Side(style="thin", color="000000"),
            )

        # Set header row height
        self.ws.row_dimensions[self.current_row].height = 25

        self.current_row += 1

    def _add_data_rows(self):
        """Add data rows with alternating colors"""
        for idx, contract in enumerate(self.report_data.contracts):
            # Determine fill color (alternating)
            fill_color = self.ROW_ALT if idx % 2 == 1 else None

            # Add cells
            cells_data = [
                (contract.client_id, "center"),  # Client ID
                (contract.client_name, "right"),  # Client Name
                (contract.client_phone, "center"),  # Client Phone
                (contract.contract_id, "center"),  # Contract ID
                (contract.contract_number, "center"),  # Contract Number
                (contract.contract_date, "center"),  # Contract Date
                (contract.contract_status, "center"),  # Contract Status
                (contract.contract_city, "right"),  # City
                (contract.contract_region, "right"),  # Region
                (contract.sales_rep_id, "center"),  # Sales Rep ID
                (contract.sales_rep_name, "right"),  # Sales Rep Name
                (contract.sales_rep_phone, "center"),  # Sales Rep Phone
            ]

            for col_idx, (value, alignment) in enumerate(cells_data, start=1):
                cell = self.ws.cell(row=self.current_row, column=col_idx)
                cell.value = value
                cell.font = Font(size=11, name="Arial")
                cell.alignment = Alignment(horizontal=alignment, vertical="center")

                # Apply alternating fill
                if fill_color:
                    cell.fill = PatternFill(
                        start_color=fill_color, end_color=fill_color, fill_type="solid"
                    )

                # Add borders
                cell.border = Border(
                    left=Side(style="thin", color="D3D3D3"),
                    right=Side(style="thin", color="D3D3D3"),
                    top=Side(style="thin", color="D3D3D3"),
                    bottom=Side(style="thin", color="D3D3D3"),
                )

            # Set row height
            self.ws.row_dimensions[self.current_row].height = 20

            self.current_row += 1

    def _add_empty_state(self):
        """Add empty state message when no contracts found"""
        self.ws.merge_cells(f"A{self.current_row}:L{self.current_row}")
        empty_cell = self.ws[f"A{self.current_row}"]

        empty_cell.value = "⚠️ لا توجد عقود مطابقة للفلاتر"
        empty_cell.font = Font(bold=True, size=12, name="Arial")
        empty_cell.fill = PatternFill(
            start_color=self.WARNING, end_color=self.WARNING, fill_type="solid"
        )
        empty_cell.alignment = Alignment(horizontal="center", vertical="center")

        # Set row height
        self.ws.row_dimensions[self.current_row].height = 30

    def _auto_adjust_columns(self):
        """Auto-adjust column widths based on content"""
        for col_num in range(1, 13):  # Columns A to L (1 to 12)
            column_letter = get_column_letter(col_num)
            max_length = 0

            # Iterate through all rows in this column
            for row in self.ws[column_letter]:
                if row.value:
                    # Calculate length for Arabic and English text
                    cell_length = len(str(row.value))
                    if cell_length > max_length:
                        max_length = cell_length

            # Set width with padding (add extra space for comfort)
            # For Arabic text, use 1.2 factor for better spacing
            adjusted_width = min(max_length * 1.2 + 2, 50)  # Max width 50

            # Set minimum widths for readability
            if adjusted_width < 15:
                adjusted_width = 15

            self.ws.column_dimensions[column_letter].width = adjusted_width


class ExecutedManufacturingReportService:
    """
    Service for generating executed manufacturing requests report.
    """

    # Transition type translations
    TRANSITION_TYPE_TRANSLATIONS = {
        "stage_one": "المرحلة الأولى",
        "stage_two": "المرحلة الثانية",
        "stage_three": "المرحلة الثالثة",
        "stage_one_two": "المرحلة الأولى والثانية",
        "stage_two_three": "المرحلة الثانية والثالثة",
        "stage_one_two_three": "جميع المراحل",
    }

    @classmethod
    def get_executed_manufacturing_report(
        cls,
        queryset,
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> ExecutedManufacturingReportData:
        """
        Get executed manufacturing requests report data.

        Args:
            queryset: Pre-filtered ManufacturingRequest queryset
            from_date: Optional start date filter (ISO format YYYY-MM-DD)
            to_date: Optional end date filter (ISO format YYYY-MM-DD)

        Returns:
            ExecutedManufacturingReportData with request information
        """
        from datetime import datetime

        # Optimize query
        queryset = queryset.select_related(
            "contract__client__sales_rep",
            "stage_transition_request",
        )

        # Build request data list
        requests_data = []
        for mfg_request in queryset:
            # Client name
            client_name = cls._format_client_name(mfg_request.contract.client)

            # Sales rep name
            sales_rep_name = cls._format_sales_rep_name(
                mfg_request.contract.client.sales_rep
            )

            # Contract number
            contract_number = mfg_request.contract.contract_number

            # Transition type (translated)
            transition_type = cls._translate_transition_type(
                mfg_request.stage_transition_request.transition_type
            )

            # Execution date
            execution_date = cls._format_date(mfg_request.executed_at)

            request_data = ExecutedManufacturingData(
                client_name=client_name,
                sales_rep_name=sales_rep_name,
                contract_number=contract_number,
                transition_type=transition_type,
                execution_date=execution_date,
            )
            requests_data.append(request_data)

        # Build report data
        return ExecutedManufacturingReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            from_date=from_date,
            to_date=to_date,
            requests=requests_data,
            total_count=len(requests_data),
        )

    @classmethod
    def _format_client_name(cls, client) -> str:
        """Format client name with Arabic as primary, English as fallback."""
        if client.full_name_ar and client.full_name_ar.strip():
            return client.full_name_ar.strip()
        if client.full_name_en and client.full_name_en.strip():
            return client.full_name_en.strip()
        return "غير محدد"

    @classmethod
    def _format_sales_rep_name(cls, sales_rep) -> str:
        """Format sales rep name."""
        if sales_rep and hasattr(sales_rep, "full_name") and sales_rep.full_name:
            return sales_rep.full_name.strip()
        return "غير محدد"

    @classmethod
    def _format_date(cls, datetime_obj) -> str:
        """Format datetime object to date string."""
        if datetime_obj:
            return datetime_obj.strftime("%Y-%m-%d")
        return "غير محدد"

    @classmethod
    def _translate_transition_type(cls, transition_type: str) -> str:
        """Translate transition type to Arabic."""
        return cls.TRANSITION_TYPE_TRANSLATIONS.get(transition_type, transition_type)


class ExcelExecutedManufacturingReportGenerator:
    """
    Excel generator for executed manufacturing requests report with professional styling.
    """

    # Color scheme (same pattern as other reports)
    PRIMARY = "2C3E50"  # Dark blue-gray for title
    ACCENT = "3498DB"  # Bright blue for headers
    ROW_ALT = "F2F2F2"  # Alternating rows
    TEXT_WHITE = "FFFFFF"
    WARNING = "E67E22"  # Orange for warnings

    def __init__(self, report_data: ExecutedManufacturingReportData):
        """Initialize generator with report data"""
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "الطلبات المنفذة"
        self.current_row = 1

    def generate(self) -> bytes:
        """Generate Excel file as bytes"""
        # Setup RTL for Arabic
        self.ws.sheet_view.rightToLeft = True

        # Add sections
        self._add_title()
        self._add_metadata()

        if self.report_data.requests:
            self._add_table_header()
            self._add_data_rows()
        else:
            self._add_empty_state()

        self._auto_adjust_columns()

        # Save to bytes
        from io import BytesIO

        buffer = BytesIO()
        self.wb.save(buffer)
        return buffer.getvalue()

    def _add_title(self):
        """Add report title section"""
        # Merge cells for title (A to E - 5 columns)
        self.ws.merge_cells(f"A{self.current_row}:E{self.current_row}")
        title_cell = self.ws[f"A{self.current_row}"]

        # Set title text
        title_cell.value = "تقرير طلبات التصنيع المنفذة"

        # Style title
        title_cell.font = Font(bold=True, size=18, color=self.TEXT_WHITE, name="Arial")
        title_cell.fill = PatternFill(
            start_color=self.PRIMARY, end_color=self.PRIMARY, fill_type="solid"
        )
        title_cell.alignment = Alignment(horizontal="center", vertical="center")

        # Set row height
        self.ws.row_dimensions[self.current_row].height = 30

        self.current_row += 2  # Skip a row

    def _add_metadata(self):
        """Add report metadata section"""
        # Report date
        date_label_cell = self.ws[f"A{self.current_row}"]
        date_label_cell.value = "تاريخ التقرير"
        date_label_cell.font = Font(bold=True, size=11, name="Arial")
        date_label_cell.alignment = Alignment(horizontal="right")

        self.ws.merge_cells(f"A{self.current_row}:D{self.current_row}")

        date_value_cell = self.ws[f"E{self.current_row}"]
        date_value_cell.value = self.report_data.report_date
        date_value_cell.font = Font(size=11, name="Arial")
        date_value_cell.alignment = Alignment(horizontal="center")

        self.current_row += 1

        # Date range
        if self.report_data.from_date or self.report_data.to_date:
            range_label_cell = self.ws[f"A{self.current_row}"]
            range_label_cell.value = "الفترة"
            range_label_cell.font = Font(bold=True, size=11, name="Arial")
            range_label_cell.alignment = Alignment(horizontal="right")

            self.ws.merge_cells(f"A{self.current_row}:D{self.current_row}")

            from_str = self.report_data.from_date or "البداية"
            to_str = self.report_data.to_date or "الآن"
            range_value_cell = self.ws[f"E{self.current_row}"]
            range_value_cell.value = f"{from_str} - {to_str}"
            range_value_cell.font = Font(size=11, name="Arial")
            range_value_cell.alignment = Alignment(horizontal="center")

            self.current_row += 1

        # Total count
        count_label_cell = self.ws[f"A{self.current_row}"]
        count_label_cell.value = "عدد الطلبات"
        count_label_cell.font = Font(bold=True, size=11, name="Arial")
        count_label_cell.alignment = Alignment(horizontal="right")

        self.ws.merge_cells(f"A{self.current_row}:D{self.current_row}")

        count_value_cell = self.ws[f"E{self.current_row}"]
        count_value_cell.value = self.report_data.total_count
        count_value_cell.font = Font(size=11, name="Arial")
        count_value_cell.alignment = Alignment(horizontal="center")

        self.current_row += 2  # Skip a row before table

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "اسم العميل",  # Client Name
            "اسم المندوب",  # Sales Rep Name
            "رقم العقد",  # Contract Number
            "المرحلة المنجزة",  # Transition Type
            "تاريخ التنفيذ",  # Execution Date
        ]

        # Add headers
        for col_idx, header_text in enumerate(headers, start=1):
            cell = self.ws.cell(row=self.current_row, column=col_idx)
            cell.value = header_text

            # Style header
            cell.font = Font(bold=True, size=12, color=self.TEXT_WHITE, name="Arial")
            cell.fill = PatternFill(
                start_color=self.ACCENT, end_color=self.ACCENT, fill_type="solid"
            )
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = Border(
                left=Side(style="thin", color="000000"),
                right=Side(style="thin", color="000000"),
                top=Side(style="thin", color="000000"),
                bottom=Side(style="thin", color="000000"),
            )

        # Set header row height
        self.ws.row_dimensions[self.current_row].height = 25

        self.current_row += 1

    def _add_data_rows(self):
        """Add data rows with alternating colors"""
        for idx, request in enumerate(self.report_data.requests):
            # Determine fill color (alternating)
            fill_color = self.ROW_ALT if idx % 2 == 1 else None

            # Add cells
            cells_data = [
                (request.client_name, "right"),  # Client Name
                (request.sales_rep_name, "right"),  # Sales Rep Name
                (request.contract_number, "center"),  # Contract Number
                (request.transition_type, "center"),  # Transition Type
                (request.execution_date, "center"),  # Execution Date
            ]

            for col_idx, (value, alignment) in enumerate(cells_data, start=1):
                cell = self.ws.cell(row=self.current_row, column=col_idx)
                cell.value = value
                cell.font = Font(size=11, name="Arial")
                cell.alignment = Alignment(horizontal=alignment, vertical="center")

                # Apply alternating fill
                if fill_color:
                    cell.fill = PatternFill(
                        start_color=fill_color, end_color=fill_color, fill_type="solid"
                    )

                # Add borders
                cell.border = Border(
                    left=Side(style="thin", color="D3D3D3"),
                    right=Side(style="thin", color="D3D3D3"),
                    top=Side(style="thin", color="D3D3D3"),
                    bottom=Side(style="thin", color="D3D3D3"),
                )

            # Set row height
            self.ws.row_dimensions[self.current_row].height = 20

            self.current_row += 1

    def _add_empty_state(self):
        """Add empty state message when no requests found"""
        self.ws.merge_cells(f"A{self.current_row}:E{self.current_row}")
        empty_cell = self.ws[f"A{self.current_row}"]

        empty_cell.value = "لا توجد طلبات تصنيع منفذة في الفترة المحددة"
        empty_cell.font = Font(bold=True, size=12, name="Arial")
        empty_cell.fill = PatternFill(
            start_color=self.WARNING, end_color=self.WARNING, fill_type="solid"
        )
        empty_cell.alignment = Alignment(horizontal="center", vertical="center")

        # Set row height
        self.ws.row_dimensions[self.current_row].height = 30

    def _auto_adjust_columns(self):
        """Auto-adjust column widths based on content"""
        for col_num in range(1, 6):  # Columns A to E (1 to 5)
            column_letter = get_column_letter(col_num)
            max_length = 0

            # Iterate through all rows in this column
            for row in self.ws[column_letter]:
                if row.value:
                    # Calculate length for Arabic and English text
                    cell_length = len(str(row.value))
                    if cell_length > max_length:
                        max_length = cell_length

            # Set width with padding
            adjusted_width = min(max_length * 1.2 + 2, 50)  # Max width 50

            # Set minimum widths for readability
            if adjusted_width < 15:
                adjusted_width = 15

            self.ws.column_dimensions[column_letter].width = adjusted_width
