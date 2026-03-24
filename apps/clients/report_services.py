"""
Client export services for Excel generation.
"""

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


@dataclass
class ClientExportData:
    """Data structure for client export row"""

    # معلومات العميل الأساسية
    client_id: str
    full_name_ar: str
    full_name_en: str
    phone_number: str
    city: str
    address_ar: str
    client_type: str  # معربة
    client_source: str  # معربة
    date_joined: str
    # معلومات مندوب المبيعات
    sales_rep_name: str
    sales_rep_phone: str
    sales_rep_email: str
    branch_name: str


@dataclass
class ClientsReportData:
    """Complete report data with metadata"""

    report_date: str
    clients: list[ClientExportData]
    total_count: int


class ClientExportService:
    """Service for fetching and formatting client export data"""

    # Type translations (Arabic)
    TYPE_TRANSLATIONS = {
        "broker": "سمسار",
        "company": "شركة",
        "individual": "فرد",
    }

    # Source translations (Arabic)
    SOURCE_TRANSLATIONS = {
        "former_client": "عميل سابق",
        "referral": "إحالة",
        "social_media": "وسائل التواصل الاجتماعي",
        "website": "موقع الويب",
    }

    @classmethod
    def get_clients_export(cls, queryset) -> ClientsReportData:
        """
        Fetch and format clients data for export.

        Args:
            queryset: Client queryset (can be filtered)

        Returns:
            ClientsReportData with all formatted client information
        """
        # Optimize query with select_related
        queryset = queryset.select_related(
            "sales_rep",  # For sales rep data
            "sales_rep__branch",  # For branch data
        )

        # Build clients data list
        clients_data = []
        for client in queryset:
            # Client basic info
            client_id = str(client.id)
            full_name_ar = client.full_name_ar or "غير محدد"
            full_name_en = client.full_name_en or "غير محدد"
            phone_number = cls._format_phone_number(client.phone_number)
            city = client.city or "غير محدد"
            address_ar = client.address_ar or "غير محدد"
            client_type = cls._translate_type(client.type)
            client_source = cls._translate_source(client.source)
            date_joined = cls._format_date(client.date_joined)

            # Sales rep info
            sales_rep = client.sales_rep
            sales_rep_name = sales_rep.full_name if sales_rep else "غير محدد"
            sales_rep_phone = cls._format_phone_number(
                sales_rep.phone_number if sales_rep else None
            )
            sales_rep_email = sales_rep.email if sales_rep else "غير محدد"

            # Branch info
            branch = sales_rep.branch if sales_rep else None
            branch_name = branch.name if branch else "غير محدد"

            clients_data.append(
                ClientExportData(
                    client_id=client_id,
                    full_name_ar=full_name_ar,
                    full_name_en=full_name_en,
                    phone_number=phone_number,
                    city=city,
                    address_ar=address_ar,
                    client_type=client_type,
                    client_source=client_source,
                    date_joined=date_joined,
                    sales_rep_name=sales_rep_name,
                    sales_rep_phone=sales_rep_phone,
                    sales_rep_email=sales_rep_email,
                    branch_name=branch_name,
                )
            )

        return ClientsReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            clients=clients_data,
            total_count=len(clients_data),
        )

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
    def _translate_type(client_type: str) -> str:
        """Translate client type from English to Arabic"""
        return ClientExportService.TYPE_TRANSLATIONS.get(client_type, client_type)

    @staticmethod
    def _translate_source(client_source: str) -> str:
        """Translate client source from English to Arabic"""
        return ClientExportService.SOURCE_TRANSLATIONS.get(client_source, client_source)


class ExcelClientExportGenerator:
    """Generator for creating Excel files from client data"""

    # Color scheme (Purple/Violet theme - different from previous exports)
    PRIMARY = "9B59B6"  # Purple
    ACCENT = "8E44AD"  # Dark purple
    ROW_ALT = "F2F2F2"  # Light gray
    TEXT_WHITE = "FFFFFF"

    def __init__(self, report_data: ClientsReportData):
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "العملاء"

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
        # Merge cells for title (A1:M1 for 13 columns)
        self.ws.merge_cells("A1:M1")
        title_cell = self.ws["A1"]
        title_cell.value = "👥 تقرير العملاء"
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
        self.ws["A4"] = "إجمالي العملاء:"
        self.ws["B4"] = self.report_data.total_count
        self.ws["A4"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B4"].font = Font(name="Arial", size=11)
        self.ws["B4"].alignment = Alignment(horizontal="right")

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "رقم العميل (ID)",
            "الاسم (عربي)",
            "الاسم (إنجليزي)",
            "رقم الجوال",
            "المدينة",
            "العنوان",
            "نوع العميل",
            "مصدر العميل",
            "تاريخ الانضمام",
            "اسم المندوب",
            "رقم المندوب",
            "بريد المندوب",
            "الفرع",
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
        """Add client data rows"""
        start_row = 7

        if not self.report_data.clients:
            # Empty state
            self.ws.merge_cells(f"A{start_row}:M{start_row}")
            cell = self.ws[f"A{start_row}"]
            cell.value = "⚠️ لا يوجد عملاء مطابقون للفلاتر"
            cell.font = Font(name="Arial", size=12, italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.ws.row_dimensions[start_row].height = 30
            return

        for idx, client in enumerate(self.report_data.clients, start=start_row):
            row_data = [
                client.client_id,
                client.full_name_ar,
                client.full_name_en,
                client.phone_number,
                client.city,
                client.address_ar,
                client.client_type,
                client.client_source,
                client.date_joined,
                client.sales_rep_name,
                client.sales_rep_phone,
                client.sales_rep_email,
                client.branch_name,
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
        for col_num in range(1, 14):  # 13 columns
            column_letter = get_column_letter(col_num)
            max_length = 0

            # Check header length
            header_cell = self.ws[f"{column_letter}6"]
            if header_cell.value:
                max_length = len(str(header_cell.value))

            # Check data cells
            for row in range(7, 7 + len(self.report_data.clients)):
                cell = self.ws[f"{column_letter}{row}"]
                if cell.value:
                    cell_length = len(str(cell.value))
                    max_length = max(max_length, cell_length)

            # Calculate width (with Arabic spacing factor)
            adjusted_width = min(max_length * 1.2 + 2, 50)
            adjusted_width = max(adjusted_width, 15)  # Minimum width

            self.ws.column_dimensions[column_letter].width = adjusted_width
