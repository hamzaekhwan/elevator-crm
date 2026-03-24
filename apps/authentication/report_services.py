"""
User export services for Excel generation.
"""

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


@dataclass
class UserExportData:
    """Data structure for user export row"""

    user_id: str
    full_name: str
    email: str
    phone_number: str
    role: str  # معربة
    branch_name: str
    country: str
    is_active: str
    is_staff: str
    date_joined: str


@dataclass
class UsersReportData:
    """Complete report data with metadata"""

    report_date: str
    users: list[UserExportData]
    total_count: int


class UserExportService:
    """Service for fetching and formatting user export data"""

    # Role translations (Arabic)
    ROLE_TRANSLATIONS = {
        "admin": "مدير النظام",
        "sales_rep": "مندوب مبيعات",
        "sales_coord": "منسق مبيعات",
        "accountant": "محاسب",
        "warehouse_keeper": "أمين مستودع",
        "maintenance": "صيانة",
        "factory_manager": "مدير المصنع",
    }

    @classmethod
    def get_users_export(cls, queryset) -> UsersReportData:
        """
        Fetch and format users data for export.

        Args:
            queryset: User queryset (can be filtered)

        Returns:
            UsersReportData with all formatted user information
        """
        # Optimize query with select_related
        queryset = queryset.select_related(
            "branch",  # For branch data
        )

        # Build users data list
        users_data = []
        for user in queryset:
            # User basic info
            user_id = str(user.id)
            full_name = user.full_name or "غير محدد"
            email = user.email or "غير محدد"
            phone_number = cls._format_phone_number(user.phone_number)

            # Role info (translated)
            role = cls._translate_role(user.role)

            # Branch info
            branch_name = user.branch.name if user.branch else "غير محدد"

            # Country
            country = user.country.name if user.country else "غير محدد"

            # Status flags
            is_active = "نشط" if user.is_active else "غير نشط"
            is_staff = "نعم" if user.is_staff else "لا"

            # Date joined
            date_joined = cls._format_date(user.date_joined)

            users_data.append(
                UserExportData(
                    user_id=user_id,
                    full_name=full_name,
                    email=email,
                    phone_number=phone_number,
                    role=role,
                    branch_name=branch_name,
                    country=country,
                    is_active=is_active,
                    is_staff=is_staff,
                    date_joined=date_joined,
                )
            )

        return UsersReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            users=users_data,
            total_count=len(users_data),
        )

    @staticmethod
    def _format_phone_number(phone_number) -> str:
        """Format phone number"""
        if not phone_number:
            return "غير محدد"
        return str(phone_number)

    @staticmethod
    def _format_date(date_obj) -> str:
        """Format datetime to YYYY-MM-DD"""
        if not date_obj:
            return "غير محدد"
        if hasattr(date_obj, "date"):
            return date_obj.date().strftime("%Y-%m-%d")
        return date_obj.strftime("%Y-%m-%d")

    @staticmethod
    def _translate_role(role: str) -> str:
        """Translate user role from English to Arabic"""
        return UserExportService.ROLE_TRANSLATIONS.get(role, role)


class ExcelUserExportGenerator:
    """Generator for creating Excel files from user data"""

    # Color scheme (Green theme - different from previous exports)
    PRIMARY = "27AE60"  # Green
    ACCENT = "229954"  # Dark green
    ROW_ALT = "F2F2F2"  # Light gray
    TEXT_WHITE = "FFFFFF"

    def __init__(self, report_data: UsersReportData):
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "المستخدمين"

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
        # Merge cells for title (A1:J1 for 10 columns)
        self.ws.merge_cells("A1:J1")
        title_cell = self.ws["A1"]
        title_cell.value = "👤 تقرير المستخدمين"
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
        self.ws["A4"] = "إجمالي المستخدمين:"
        self.ws["B4"] = self.report_data.total_count
        self.ws["A4"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B4"].font = Font(name="Arial", size=11)
        self.ws["B4"].alignment = Alignment(horizontal="right")

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "رقم المستخدم (ID)",
            "الاسم الكامل",
            "البريد الإلكتروني",
            "رقم الجوال",
            "الدور الوظيفي",
            "الفرع",
            "الدولة",
            "الحالة",
            "موظف؟",
            "تاريخ الانضمام",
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
        """Add user data rows"""
        start_row = 7

        if not self.report_data.users:
            # Empty state
            self.ws.merge_cells(f"A{start_row}:J{start_row}")
            cell = self.ws[f"A{start_row}"]
            cell.value = "⚠️ لا يوجد مستخدمين مطابقون للفلاتر"
            cell.font = Font(name="Arial", size=12, italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.ws.row_dimensions[start_row].height = 30
            return

        for idx, user in enumerate(self.report_data.users, start=start_row):
            row_data = [
                user.user_id,
                user.full_name,
                user.email,
                user.phone_number,
                user.role,
                user.branch_name,
                user.country,
                user.is_active,
                user.is_staff,
                user.date_joined,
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
        for col_num in range(1, 11):  # 10 columns
            column_letter = get_column_letter(col_num)
            max_length = 0

            # Check header length
            header_cell = self.ws[f"{column_letter}6"]
            if header_cell.value:
                max_length = len(str(header_cell.value))

            # Check data cells
            for row in range(7, 7 + len(self.report_data.users)):
                cell = self.ws[f"{column_letter}{row}"]
                if cell.value:
                    cell_length = len(str(cell.value))
                    max_length = max(max_length, cell_length)

            # Calculate width (with Arabic spacing factor)
            adjusted_width = min(max_length * 1.2 + 2, 50)
            adjusted_width = max(adjusted_width, 15)  # Minimum width

            self.ws.column_dimensions[column_letter].width = adjusted_width
