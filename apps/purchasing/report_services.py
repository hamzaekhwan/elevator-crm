"""
Supplier Report Services

Business logic for generating supplier purchase reports with Excel export.
Uses Transaction + TransactionItem for accurate original quantities.

Follows Clean Architecture and SOLID principles.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from apps.inventory.models import Transaction, TransactionItem
from apps.purchasing.models import Supplier


# ============================================================================
# DATA CLASSES
# ============================================================================


@dataclass
class ProductReportData:
    """Data structure for a single transaction entry"""

    product_name: str
    product_code: str
    warehouse_name: str
    unit_name: str
    quantity: Decimal  # الكمية الأصلية المدخلة
    invoice_number: str | None
    entry_date: datetime | None


@dataclass
class SupplierReportData:
    """Complete supplier report data"""

    supplier: Supplier
    products: list[ProductReportData]
    total_entries: int
    total_quantity: Decimal
    from_date: str | None
    to_date: str | None


# ============================================================================
# SUPPLIER REPORT SERVICE
# ============================================================================


class SupplierReportService:
    """
    Service for fetching supplier purchase history.
    Uses Transaction (IN type) + TransactionItem for accurate original quantities.
    """

    @staticmethod
    def get_supplier_report_data(
        supplier_id: int,
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> SupplierReportData:
        """
        Fetch supplier purchase history from IN transactions.

        Args:
            supplier_id: The supplier's database ID
            from_date: Optional start date filter (ISO format)
            to_date: Optional end date filter (ISO format)

        Returns:
            SupplierReportData: Complete report data with original quantities

        Raises:
            Supplier.DoesNotExist: If supplier not found
        """
        supplier = Supplier.objects.get(pk=supplier_id, is_deleted=False)

        # جلب حركات الإدخال (IN) للمورد
        transactions = Transaction.objects.filter(
            supplier=supplier,
            transaction_type=Transaction.TransactionType.IN,
        ).select_related("target_warehouse")

        if from_date:
            transactions = transactions.filter(created_at__gte=from_date)
        if to_date:
            transactions = transactions.filter(created_at__lte=to_date)

        # جلب عناصر الحركات
        transaction_ids = transactions.values_list("id", flat=True)

        transaction_items = (
            TransactionItem.objects.filter(transaction_id__in=transaction_ids)
            .select_related(
                "transaction",
                "transaction__target_warehouse",
                "product",
                "product__unit",
                "extra_unit",
            )
            .order_by("-transaction__created_at")
        )

        # تحويل إلى بيانات التقرير
        products_data = SupplierReportService._convert_to_report_data(transaction_items)

        # حساب الإجماليات
        total_entries = len(products_data)
        total_quantity = sum(p.quantity for p in products_data)

        return SupplierReportData(
            supplier=supplier,
            products=products_data,
            total_entries=total_entries,
            total_quantity=total_quantity,
            from_date=from_date,
            to_date=to_date,
        )

    @staticmethod
    def _convert_to_report_data(transaction_items) -> list[ProductReportData]:
        """
        Convert each TransactionItem to ProductReportData.
        """
        products_list = []

        for item in transaction_items:
            # تحديد اسم الوحدة
            unit_name = SupplierReportService._get_unit_display_name(item)

            # حساب الكمية الفعلية
            quantity = Decimal(str(item.quantity))

            products_list.append(
                ProductReportData(
                    product_name=item.product.name,
                    product_code=item.product.code,
                    warehouse_name=item.transaction.target_warehouse.name
                    if item.transaction.target_warehouse
                    else "-",
                    unit_name=unit_name,
                    quantity=quantity,
                    invoice_number=item.transaction.invoice_number,
                    entry_date=item.transaction.created_at,
                )
            )

        return products_list

    @staticmethod
    def _get_unit_display_name(item: TransactionItem) -> str:
        """Get human-readable unit display name"""
        if item.extra_unit and item.eu_quantity_at_insert:
            return (
                f"{item.extra_unit.name} "
                f"({item.eu_quantity_at_insert} {item.product.unit.name})"
            )
        return item.product.unit.name


# ============================================================================
# EXCEL REPORT GENERATOR
# ============================================================================


class ExcelReportGenerator:
    """
    Service for generating Excel reports with professional styling.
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

    def generate_supplier_report(self, report_data: SupplierReportData) -> Workbook:
        """Generate complete Excel report for supplier."""
        self.sheet.title = "تقرير المورد"
        self.sheet.sheet_view.rightToLeft = True

        self._add_title()
        self._add_supplier_info(report_data)
        self._add_table_header()
        self._add_products_data(report_data.products)
        self._add_summary(report_data)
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
        self.sheet.merge_cells("A1:H1")
        cell = self.sheet["A1"]
        cell.value = "تقرير مشتريات المورد"
        cell.font = self.styles["title"]["font"]
        cell.fill = self.styles["title"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[1].height = 35
        self.current_row = 3

    def _add_supplier_info(self, report_data: SupplierReportData):
        """Add supplier information section"""
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "معلومات المورد:"
        cell.font = self.styles["info"]["font"]
        cell.fill = self.styles["info"]["fill"]
        self.sheet.row_dimensions[self.current_row].height = 25
        self.current_row += 1

        self._add_info_row("الاسم:", report_data.supplier.name)
        self._add_info_row("رقم الهاتف:", str(report_data.supplier.phone_number))
        self._add_info_row("تاريخ التقرير:", datetime.now().strftime("%Y-%m-%d %H:%M"))

        if report_data.from_date or report_data.to_date:
            period = f"من {report_data.from_date or 'البداية'} إلى {report_data.to_date or 'الآن'}"
            self._add_info_row("الفترة:", period)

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
            "المستودع",
            "الوحدة",
            "الكمية",
            "رقم الفاتورة",
            "تاريخ الإدخال",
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

    def _add_products_data(self, products: list[ProductReportData]):
        """Add products data rows"""
        for idx, product in enumerate(products, start=1):
            row_fill = (
                PatternFill(
                    start_color=self.COLOR_ROW_ALT,
                    end_color=self.COLOR_ROW_ALT,
                    fill_type="solid",
                )
                if idx % 2 == 0
                else None
            )

            self._add_data_cell(1, idx, "center", row_fill)
            self._add_data_cell(2, product.product_name, "right", row_fill)
            self._add_data_cell(3, product.product_code, "center", row_fill)
            self._add_data_cell(4, product.warehouse_name, "right", row_fill)
            self._add_data_cell(5, product.unit_name, "right", row_fill)
            self._add_data_cell(6, float(product.quantity), "center", row_fill, "#,##0")
            self._add_data_cell(7, product.invoice_number or "-", "center", row_fill)

            entry_date = (
                product.entry_date.strftime("%Y-%m-%d %H:%M")
                if product.entry_date
                else ""
            )
            self._add_data_cell(8, entry_date, "center", row_fill)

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

    def _add_summary(self, report_data: SupplierReportData):
        """Add summary section"""
        self.current_row += 1

        self.sheet.merge_cells(f"A{self.current_row}:H{self.current_row}")
        cell = self.sheet[f"A{self.current_row}"]
        cell.value = "الملخص"
        cell.font = self.styles["summary"]["font"]
        cell.fill = self.styles["summary"]["fill"]
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = self.styles["title"]["border"]
        self.sheet.row_dimensions[self.current_row].height = 30
        self.current_row += 1

        self._add_summary_row("إجمالي عمليات الإدخال:", report_data.total_entries)
        self._add_summary_row(
            "إجمالي الكمية:", float(report_data.total_quantity), "#,##0"
        )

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


# ============================================================================
# SUPPLIERS EXPORT (unchanged)
# ============================================================================


@dataclass
class SupplierExportData:
    """Data structure for supplier export row"""

    supplier_id: str
    supplier_name: str
    phone_number: str
    is_active: str
    created_at: str


@dataclass
class SuppliersReportData:
    """Complete suppliers report data with metadata"""

    report_date: str
    suppliers: list[SupplierExportData]
    total_count: int


class SupplierExportService:
    """Service for fetching and formatting supplier export data"""

    @classmethod
    def get_suppliers_export(cls, queryset) -> SuppliersReportData:
        queryset = queryset.filter(is_deleted=False).order_by("name")

        suppliers_data = []
        for supplier in queryset:
            supplier_data = SupplierExportData(
                supplier_id=str(supplier.id),
                supplier_name=supplier.name,
                phone_number=cls._format_phone_number(supplier.phone_number),
                is_active="نشط" if supplier.is_active else "غير نشط",
                created_at=cls._format_date(supplier.created_at),
            )
            suppliers_data.append(supplier_data)

        return SuppliersReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            suppliers=suppliers_data,
            total_count=len(suppliers_data),
        )

    @staticmethod
    def _format_phone_number(phone_number) -> str:
        if not phone_number:
            return "غير محدد"
        return str(phone_number)

    @staticmethod
    def _format_date(date_obj) -> str:
        if not date_obj:
            return "غير محدد"
        return date_obj.strftime("%Y-%m-%d %H:%M")


class ExcelSupplierExportGenerator:
    """Generator for creating Excel files from supplier data"""

    PRIMARY = "1ABC9C"
    ACCENT = "16A085"
    ROW_ALT = "F2F2F2"
    TEXT_WHITE = "FFFFFF"

    def __init__(self, report_data: SuppliersReportData):
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "الموردون"
        self.ws.sheet_view.rightToLeft = True

    def generate(self) -> bytes:
        self._add_title()
        self._add_metadata()
        self._add_table_header()
        self._add_data_rows()
        self._auto_adjust_columns()

        output = BytesIO()
        self.wb.save(output)
        output.seek(0)
        return output.getvalue()

    def _add_title(self):
        self.ws.merge_cells("A1:E1")
        title_cell = self.ws["A1"]
        title_cell.value = "🚚 تقرير الموردين"
        title_cell.font = Font(name="Arial", size=18, bold=True, color=self.TEXT_WHITE)
        title_cell.fill = PatternFill(
            start_color=self.PRIMARY, end_color=self.PRIMARY, fill_type="solid"
        )
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        self.ws.row_dimensions[1].height = 30

    def _add_metadata(self):
        self.ws["A3"] = "تاريخ التقرير:"
        self.ws["B3"] = self.report_data.report_date
        self.ws["A3"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B3"].font = Font(name="Arial", size=11)
        self.ws["B3"].alignment = Alignment(horizontal="right")

        self.ws["A4"] = "إجمالي الموردين:"
        self.ws["B4"] = self.report_data.total_count
        self.ws["A4"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B4"].font = Font(name="Arial", size=11)
        self.ws["B4"].alignment = Alignment(horizontal="right")

    def _add_table_header(self):
        headers = [
            "رقم المورد (ID)",
            "اسم المورد",
            "رقم الهاتف",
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
        start_row = 7

        if not self.report_data.suppliers:
            self.ws.merge_cells(f"A{start_row}:E{start_row}")
            cell = self.ws[f"A{start_row}"]
            cell.value = "⚠️ لا يوجد موردون مطابقون للفلاتر"
            cell.font = Font(name="Arial", size=12, italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.ws.row_dimensions[start_row].height = 30
            return

        for idx, supplier in enumerate(self.report_data.suppliers, start=start_row):
            row_data = [
                supplier.supplier_id,
                supplier.supplier_name,
                supplier.phone_number,
                supplier.is_active,
                supplier.created_at,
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
        for col_num in range(1, 6):
            column_letter = get_column_letter(col_num)
            max_length = 0

            header_cell = self.ws[f"{column_letter}6"]
            if header_cell.value:
                max_length = len(str(header_cell.value))

            for row in range(7, 7 + len(self.report_data.suppliers)):
                cell = self.ws[f"{column_letter}{row}"]
                if cell.value:
                    cell_length = len(str(cell.value))
                    max_length = max(max_length, cell_length)

            adjusted_width = min(max_length * 1.2 + 2, 50)
            adjusted_width = max(adjusted_width, 15)

            self.ws.column_dimensions[column_letter].width = adjusted_width
