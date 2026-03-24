"""
Quote export services for Excel generation.
"""

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


@dataclass
class QuoteExportData:
    """Data structure for quote export row"""

    # معلومات العميل
    client_id: str
    client_name: str
    client_phone: str
    # معلومات عرض السعر
    quote_id: str
    quote_number: str
    quote_date: str
    address: str
    valid_until: str
    price_before_tax: str
    # معلومات مندوب المبيعات
    sales_rep_id: str
    sales_rep_name: str
    sales_rep_phone: str


@dataclass
class QuotesReportData:
    """Complete report data with metadata"""

    report_date: str
    quotes: list[QuoteExportData]
    total_count: int


class QuoteExportService:
    """Service for fetching and formatting quote export data"""

    @classmethod
    def get_quotes_export(cls, queryset) -> QuotesReportData:
        """
        Fetch and format quotes data for export.

        Args:
            queryset: Quote queryset (can be filtered)

        Returns:
            QuotesReportData with all formatted quote information
        """
        # Optimize query with select_related
        queryset = queryset.select_related(
            "client",  # For client data
            "client__sales_rep",  # For sales rep data
        )

        # Build quotes data list
        quotes_data = []
        for quote in queryset:
            # Client info
            client_id = str(quote.client.id) if quote.client else "غير محدد"
            client_name = cls._format_client_name(quote.client)
            client_phone = cls._format_phone_number(
                quote.client.phone_number if quote.client else None
            )

            # Quote info
            quote_id = str(quote.id)
            quote_number = quote.quote_number or "غير محدد"
            quote_date = cls._format_date(quote.creating_date)
            address = quote.address or "غير محدد"
            valid_until = cls._format_date(quote.valid_until)
            price_before_tax = cls._format_price(quote.price_before_tax)

            # Sales rep info
            sales_rep = quote.client.sales_rep if quote.client else None
            sales_rep_id = str(sales_rep.id) if sales_rep else "غير محدد"
            sales_rep_name = sales_rep.full_name if sales_rep else "غير محدد"
            sales_rep_phone = cls._format_phone_number(
                sales_rep.phone_number if sales_rep else None
            )

            quotes_data.append(
                QuoteExportData(
                    client_id=client_id,
                    client_name=client_name,
                    client_phone=client_phone,
                    quote_id=quote_id,
                    quote_number=quote_number,
                    quote_date=quote_date,
                    address=address,
                    valid_until=valid_until,
                    price_before_tax=price_before_tax,
                    sales_rep_id=sales_rep_id,
                    sales_rep_name=sales_rep_name,
                    sales_rep_phone=sales_rep_phone,
                )
            )

        return QuotesReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            quotes=quotes_data,
            total_count=len(quotes_data),
        )

    @staticmethod
    def _format_client_name(client) -> str:
        """Format client name (Arabic preferred)"""
        if not client:
            return "غير محدد"
        if client.full_name_ar:
            return client.full_name_ar
        if client.full_name_en:
            return client.full_name_en
        return "غير محدد"

    @staticmethod
    def _format_phone_number(phone_number) -> str:
        """Format phone number"""
        if not phone_number:
            return "غير محدد"
        return str(phone_number)

    @staticmethod
    def _format_date(date_obj) -> str:
        """Format date to YYYY-MM-DD"""
        if not date_obj:
            return "غير محدد"
        return date_obj.strftime("%Y-%m-%d")

    @staticmethod
    def _format_price(price) -> str:
        """Format price amount"""
        if price is None:
            return "0.00"
        return f"{float(price):,.2f}"


class ExcelQuoteExportGenerator:
    """Generator for creating Excel files from quote data"""

    # Color scheme (different from contracts - new colors)
    PRIMARY = "1ABC9C"  # Turquoise
    ACCENT = "16A085"  # Dark turquoise
    ROW_ALT = "F2F2F2"  # Light gray
    TEXT_WHITE = "FFFFFF"

    def __init__(self, report_data: QuotesReportData):
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "عروض الأسعار"

        # Enable RTL (Right-to-Left) for Arabic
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
        # Merge cells for title (A1:K1 for 11 columns)
        self.ws.merge_cells("A1:K1")
        title_cell = self.ws["A1"]
        title_cell.value = "📊 تقرير عروض الأسعار"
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
        self.ws["A4"] = "إجمالي عروض الأسعار:"
        self.ws["B4"] = self.report_data.total_count
        self.ws["A4"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B4"].font = Font(name="Arial", size=11)
        self.ws["B4"].alignment = Alignment(horizontal="right")

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "رقم العميل (ID)",
            "اسم العميل",
            "رقم الجوال",
            "رقم عرض السعر (ID)",
            "رقم عرض السعر",
            "تاريخ عرض السعر",
            "المدينة",
            "صالح حتى",
            "السعر قبل الضريبة",
            "رقم المندوب (ID)",
            "اسم المندوب",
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
        """Add quote data rows"""
        start_row = 7

        if not self.report_data.quotes:
            # Empty state
            self.ws.merge_cells(f"A{start_row}:K{start_row}")
            cell = self.ws[f"A{start_row}"]
            cell.value = "⚠️ لا توجد عروض أسعار مطابقة للفلاتر"
            cell.font = Font(name="Arial", size=12, italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.ws.row_dimensions[start_row].height = 30
            return

        for idx, quote in enumerate(self.report_data.quotes, start=start_row):
            row_data = [
                quote.client_id,
                quote.client_name,
                quote.client_phone,
                quote.quote_id,
                quote.quote_number,
                quote.quote_date,
                quote.address,
                quote.valid_until,
                quote.price_before_tax,
                quote.sales_rep_id,
                quote.sales_rep_name,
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
        for col_num in range(1, 12):  # 11 columns
            column_letter = get_column_letter(col_num)
            max_length = 0

            # Check header length
            header_cell = self.ws[f"{column_letter}6"]
            if header_cell.value:
                max_length = len(str(header_cell.value))

            # Check data cells
            for row in range(7, 7 + len(self.report_data.quotes)):
                cell = self.ws[f"{column_letter}{row}"]
                if cell.value:
                    cell_length = len(str(cell.value))
                    max_length = max(max_length, cell_length)

            # Calculate width (with Arabic spacing factor)
            adjusted_width = min(max_length * 1.2 + 2, 50)
            adjusted_width = max(adjusted_width, 15)  # Minimum width

            self.ws.column_dimensions[column_letter].width = adjusted_width
