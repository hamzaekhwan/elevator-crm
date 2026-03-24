"""
Team export services for Excel generation.
"""

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


@dataclass
class TeamExportData:
    """Data structure for team export row"""

    team_id: str
    team_name: str
    branch_name: str
    coordinator_name: str
    coordinator_email: str
    coordinator_phone: str
    members_count: str
    is_active: str
    created_at: str


@dataclass
class TeamsReportData:
    """Complete report data with metadata"""

    report_date: str
    teams: list[TeamExportData]
    total_count: int


class TeamExportService:
    """Service for fetching and formatting team export data"""

    @classmethod
    def get_teams_export(cls, queryset) -> TeamsReportData:
        """
        Fetch and format teams data for export.

        Args:
            queryset: Team queryset (can be filtered)

        Returns:
            TeamsReportData with all formatted team information
        """
        # Optimize query with select_related and prefetch_related
        queryset = queryset.select_related(
            "branch",  # For branch data
            "coordinator",  # For coordinator data
        ).prefetch_related(
            "members"  # For counting members
        )

        # Build teams data list
        teams_data = []
        for team in queryset:
            # Team basic info
            team_id = str(team.id)
            team_name = team.name or "غير محدد"

            # Branch info
            branch_name = team.branch.name if team.branch else "غير محدد"

            # Coordinator info
            coordinator = team.coordinator
            coordinator_name = coordinator.full_name if coordinator else "غير محدد"
            coordinator_email = coordinator.email if coordinator else "غير محدد"
            coordinator_phone = cls._format_phone_number(
                coordinator.phone_number if coordinator else None
            )

            # Members count
            members_count = str(team.members.count())

            # Status
            is_active = "نشط" if team.is_active else "غير نشط"

            # Created date
            created_at = cls._format_date(team.created_at)

            teams_data.append(
                TeamExportData(
                    team_id=team_id,
                    team_name=team_name,
                    branch_name=branch_name,
                    coordinator_name=coordinator_name,
                    coordinator_email=coordinator_email,
                    coordinator_phone=coordinator_phone,
                    members_count=members_count,
                    is_active=is_active,
                    created_at=created_at,
                )
            )

        return TeamsReportData(
            report_date=datetime.now().strftime("%Y-%m-%d %H:%M"),
            teams=teams_data,
            total_count=len(teams_data),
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


class ExcelTeamExportGenerator:
    """Generator for creating Excel files from team data"""

    # Color scheme (Orange theme - different from previous exports)
    PRIMARY = "E67E22"  # Orange
    ACCENT = "D35400"  # Dark orange
    ROW_ALT = "F2F2F2"  # Light gray
    TEXT_WHITE = "FFFFFF"

    def __init__(self, report_data: TeamsReportData):
        self.report_data = report_data
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = "الفرق"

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
        # Merge cells for title (A1:I1 for 9 columns)
        self.ws.merge_cells("A1:I1")
        title_cell = self.ws["A1"]
        title_cell.value = "👨‍👩‍👧‍👦 تقرير الفرق"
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
        self.ws["A4"] = "إجمالي الفرق:"
        self.ws["B4"] = self.report_data.total_count
        self.ws["A4"].font = Font(name="Arial", size=11, bold=True)
        self.ws["B4"].font = Font(name="Arial", size=11)
        self.ws["B4"].alignment = Alignment(horizontal="right")

    def _add_table_header(self):
        """Add table header row"""
        headers = [
            "رقم الفريق (ID)",
            "اسم الفريق",
            "الفرع",
            "اسم المنسق",
            "بريد المنسق",
            "رقم المنسق",
            "عدد الأعضاء",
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
        """Add team data rows"""
        start_row = 7

        if not self.report_data.teams:
            # Empty state
            self.ws.merge_cells(f"A{start_row}:I{start_row}")
            cell = self.ws[f"A{start_row}"]
            cell.value = "⚠️ لا توجد فرق مطابقة للفلاتر"
            cell.font = Font(name="Arial", size=12, italic=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            self.ws.row_dimensions[start_row].height = 30
            return

        for idx, team in enumerate(self.report_data.teams, start=start_row):
            row_data = [
                team.team_id,
                team.team_name,
                team.branch_name,
                team.coordinator_name,
                team.coordinator_email,
                team.coordinator_phone,
                team.members_count,
                team.is_active,
                team.created_at,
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
        for col_num in range(1, 10):  # 9 columns
            column_letter = get_column_letter(col_num)
            max_length = 0

            # Check header length
            header_cell = self.ws[f"{column_letter}6"]
            if header_cell.value:
                max_length = len(str(header_cell.value))

            # Check data cells
            for row in range(7, 7 + len(self.report_data.teams)):
                cell = self.ws[f"{column_letter}{row}"]
                if cell.value:
                    cell_length = len(str(cell.value))
                    max_length = max(max_length, cell_length)

            # Calculate width (with Arabic spacing factor)
            adjusted_width = min(max_length * 1.2 + 2, 50)
            adjusted_width = max(adjusted_width, 15)  # Minimum width

            self.ws.column_dimensions[column_letter].width = adjusted_width
