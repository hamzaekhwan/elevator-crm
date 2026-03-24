"""
Four-Page Contract PDF Configuration
=====================================
UPDATED:
- TABLE_WIDTH: 190mm
- FONT_SIZE_BODY_TEXT: 12
- FONT_SIZE_NOTE_TEXT: 12
- FONT_SIZE_IMPORTANT_TEXT: 12
- FONT_SIZE_TABLE_HEADER: 12
- Unified table style (all sections use same FORM_BG + SECONDARY border like موضوع العقد)
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm


@dataclass
class FourPageContractConfig:
    """
    Configuration class for 4-page contract PDF generation.
    """

    # =========================================================================
    # BASE DIRECTORY
    # =========================================================================
    BASE_DIR: Path = Path(__file__).parent.parent.parent

    # =========================================================================
    # PAGE CONFIGURATION - A4 Standard Size
    # =========================================================================
    PAGE_WIDTH: float = 210 * mm
    PAGE_HEIGHT: float = 297 * mm

    # =========================================================================
    # LAYOUT MEASUREMENTS
    # =========================================================================
    # UPDATED: 190mm table width
    TABLE_WIDTH: float = 190 * mm

    # Margins
    TOP_MARGIN: float = 30 * mm
    BOTTOM_MARGIN: float = 15 * mm
    BOTTOM_MARGIN_FOOTER: float = 50 * mm
    SIDE_MARGIN: float = 10 * mm

    # Header and Footer dimensions
    HEADER_HEIGHT: float = 32 * mm
    FOOTER_HEIGHT: float = 20 * mm

    # Frame padding
    FRAME_PADDING: float = 5

    # =========================================================================
    # COLORS
    # =========================================================================
    PRIMARY: colors.Color = field(default_factory=lambda: colors.HexColor("#0A5AAE"))
    SECONDARY: colors.Color = field(default_factory=lambda: colors.HexColor("#1E88E5"))
    ACCENT: colors.Color = field(default_factory=lambda: colors.HexColor("#E29A80"))
    GREY: colors.Color = field(default_factory=lambda: colors.HexColor("#757575"))
    LIGHT_GREY: colors.Color = field(default_factory=lambda: colors.HexColor("#E0E0E0"))
    LIGHT_BG: colors.Color = field(default_factory=lambda: colors.HexColor("#F5F7FA"))
    TEXT_DARK: colors.Color = field(default_factory=lambda: colors.HexColor("#2C3E50"))
    TITLE_DARK: colors.Color = field(default_factory=lambda: colors.HexColor("#1A237E"))
    SUCCESS: colors.Color = field(default_factory=lambda: colors.HexColor("#7DE081"))
    HEADER_BG: colors.Color = field(default_factory=lambda: colors.HexColor("#0D47A1"))

    GOLD_LINE: colors.Color = field(default_factory=lambda: colors.HexColor("#FFD700"))
    FOOTER_BG: colors.Color = field(default_factory=lambda: colors.HexColor("#8C8888"))

    # Unified content background (same as موضوع العقد)
    FORM_BG: colors.Color = field(default_factory=lambda: colors.HexColor("#F8F9FA"))

    # =========================================================================
    # FONTS
    # =========================================================================
    FONT_FILE: Path = field(
        default_factory=lambda: Path(__file__).parent.parent.parent
        / "static/fonts/NotoSansArabic-Regular.ttf"
    )
    FONT_NAME: str = "NotoSansArabic"
    BOLD_FONT_FILE: Path = field(
        default_factory=lambda: Path(__file__).parent.parent.parent
        / "static/fonts/NotoSansArabic-Bold.ttf"
    )
    BOLD_FONT_NAME: str = "NotoSansArabic-Bold"

    # =========================================================================
    # ASSETS
    # =========================================================================
    LOGO_PATH: Path = field(
        default_factory=lambda: Path(__file__).parent.parent.parent
        / "static/images/white_logo.png"
    )

    # =========================================================================
    # FONT SIZES - UPDATED: body/note/important/table-header → 12
    # =========================================================================
    FONT_SIZE_CONTRACT_TITLE: int = 18
    FONT_SIZE_SECTION_HEADER: int = 13
    FONT_SIZE_BODY_TEXT: int = 12  # Updated from 11
    FONT_SIZE_BODY_SMALL_TEXT: int = 11  # Updated from 11
    FONT_SIZE_NOTE_TEXT: int = 12  # Updated from 11
    FONT_SIZE_IMPORTANT_TEXT: int = 12  # Updated from 11
    FONT_SIZE_TABLE_HEADER: int = 12  # Updated from 11

    # Leading values
    LEADING_CONTRACT_TITLE: int = 22
    LEADING_SECTION_HEADER: int = 16
    LEADING_BODY_TEXT: int = 15  # Slightly increased for font 12
    LEADING_NOTE_TEXT: int = 15
    LEADING_IMPORTANT_TEXT: int = 16
    LEADING_TABLE_HEADER: int = 15

    # =========================================================================
    # TABLE COLUMN WIDTHS - UPDATED for 190mm total width
    # =========================================================================
    # Party info table columns (110mm + 80mm = 190mm)
    PARTY_TABLE_VALUE_COL: float = 110 * mm
    PARTY_TABLE_LABEL_COL: float = 80 * mm

    # Payment table columns (40mm + 35mm + 115mm = 190mm)
    PAYMENT_TABLE_AMOUNT_COL: float = 40 * mm
    PAYMENT_TABLE_PERCENTAGE_COL: float = 25 * mm
    PAYMENT_TABLE_DESC_COL: float = 125 * mm

    # Bank table columns (80mm + 55mm + 55mm = 190mm)
    BANK_TABLE_IBAN_COL: float = 80 * mm
    BANK_TABLE_ACCOUNT_COL: float = 55 * mm
    BANK_TABLE_NAME_COL: float = 55 * mm

    # List table columns (170mm + 20mm = 190mm)
    LIST_TABLE_TEXT_COL: float = 170 * mm
    LIST_TABLE_BULLET_COL: float = 20 * mm

    # Signature table columns (95mm + 95mm = 190mm)
    SIG_TABLE_COL: float = 95 * mm

    # =========================================================================
    # TABLE PADDING VALUES
    # =========================================================================
    TABLE_PADDING_SMALL: int = 4
    TABLE_PADDING_NORMAL: int = 5
    TABLE_PADDING_MEDIUM: int = 6
    TABLE_PADDING_LARGE: int = 8
    TABLE_PADDING_XLARGE: int = 10

    # =========================================================================
    # SPACER VALUES - Reduced to keep within 4 pages
    # =========================================================================
    SPACER_TINY: float = 2 * mm
    SPACER_SMALL: float = 3 * mm
    SPACER_NORMAL: float = 4 * mm
    SPACER_MEDIUM: float = 5 * mm
    SPACER_LARGE: float = 7 * mm
    SPACER_PAGE2_TOP: float = 10 * mm

    @property
    def page_size(self) -> tuple[float, float]:
        """Return page size as tuple."""
        return (self.PAGE_WIDTH, self.PAGE_HEIGHT)


# Create singleton instance
four_page_config = FourPageContractConfig()


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


def reshaper(text: str) -> str:
    if text is None:
        return ""
    try:
        reshaped = arabic_reshaper.reshape(str(text))
        return get_display(reshaped)
    except Exception:
        return str(text)


def calculate_words_per_line(column_width_mm: int) -> int:
    chars_per_line = int(column_width_mm / 2.5)
    words_per_line = max(3, int(chars_per_line / 4.5))
    return int(words_per_line * 0.9)


def sh_multiline(txt: str, column_width_mm: int) -> str:
    if txt is None:
        return ""
    try:
        lines = str(txt).split("\n")
        processed_lines = []
        for line in lines:
            if not line.strip():
                processed_lines.append("")
                continue
            max_words = calculate_words_per_line(column_width_mm)
            words = line.split()
            if len(words) <= max_words:
                reshaped = arabic_reshaper.reshape(line)
                processed_lines.append(get_display(reshaped))
            else:
                chunks = []
                current_chunk = []
                for word in words:
                    current_chunk.append(word)
                    if len(current_chunk) >= max_words:
                        chunk_text = " ".join(current_chunk)
                        reshaped = arabic_reshaper.reshape(chunk_text)
                        chunks.append(get_display(reshaped))
                        current_chunk = []
                if current_chunk:
                    chunk_text = " ".join(current_chunk)
                    reshaped = arabic_reshaper.reshape(chunk_text)
                    chunks.append(get_display(reshaped))
                processed_lines.extend(chunks)
        return "<br/>".join(processed_lines)
    except Exception:
        return str(txt)


def format_currency(value) -> str:
    if value is None or value == "":
        return ""
    try:
        dec = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        int_part, _ = str(dec).split(".")
        int_with_commas = f"{int(int_part):,}"
        return f"{int_with_commas} ر.س"
    except Exception:
        return str(value)


def make_styles(
    font_info: tuple[str, str] = None,
    config: FourPageContractConfig = None,
):
    """
    Create paragraph styles.
    All body/note/important/table-header styles use font size 12.
    """
    if config is None:
        config = four_page_config

    if font_info is None:
        regular_font = config.FONT_NAME
        bold_font = config.BOLD_FONT_NAME
    else:
        regular_font, bold_font = font_info

    styles = getSampleStyleSheet()

    # Contract Title
    styles.add(
        ParagraphStyle(
            name="contract-title",
            fontName=bold_font,
            fontSize=config.FONT_SIZE_CONTRACT_TITLE,  # 18
            leading=config.LEADING_CONTRACT_TITLE,  # 22
            alignment=TA_CENTER,
            textColor=config.TITLE_DARK,
            spaceAfter=12,
        )
    )

    # Section Header (inside blue bar)
    styles.add(
        ParagraphStyle(
            name="section-header",
            fontName=bold_font,
            fontSize=config.FONT_SIZE_SECTION_HEADER,  # 13
            leading=config.LEADING_SECTION_HEADER,  # 16
            alignment=TA_CENTER,
            textColor=colors.white,
            spaceBefore=6,
            spaceAfter=6,
        )
    )

    # Body Text - font 12
    styles.add(
        ParagraphStyle(
            name="body-text",
            fontName=regular_font,
            fontSize=config.FONT_SIZE_BODY_TEXT,  # 12
            leading=config.LEADING_BODY_TEXT,  # 15
            alignment=TA_RIGHT,
            textColor=config.TEXT_DARK,
        )
    )

    # Note Text - font 12
    styles.add(
        ParagraphStyle(
            name="note-text",
            fontName=regular_font,
            fontSize=config.FONT_SIZE_NOTE_TEXT,  # 12
            leading=config.LEADING_NOTE_TEXT,  # 15
            alignment=TA_CENTER,
            textColor=config.TEXT_DARK,
        )
    )

    # Important Text - font 12, bold, PRIMARY color
    styles.add(
        ParagraphStyle(
            name="important-text",
            fontName=bold_font,
            fontSize=config.FONT_SIZE_IMPORTANT_TEXT,  # 12
            leading=config.LEADING_IMPORTANT_TEXT,  # 16
            alignment=TA_RIGHT,
            textColor=config.PRIMARY,
        )
    )
    styles.add(
        ParagraphStyle(
            name="important-text-small",
            fontName=bold_font,
            fontSize=config.FONT_SIZE_BODY_SMALL_TEXT,  # 12
            leading=config.LEADING_IMPORTANT_TEXT,  # 16
            alignment=TA_RIGHT,
            textColor=config.PRIMARY,
        )
    )

    # Table Header - font 12
    styles.add(
        ParagraphStyle(
            name="table-header",
            fontName=bold_font,
            fontSize=config.FONT_SIZE_TABLE_HEADER,  # 12
            leading=config.LEADING_TABLE_HEADER,  # 15
            alignment=TA_CENTER,
            textColor=colors.white,
        )
    )

    # Section Number (أولاً، ثانياً...) — rendered inside header row now,
    # kept here for any standalone use
    styles.add(
        ParagraphStyle(
            name="section-number",
            fontName=bold_font,
            fontSize=14,
            leading=18,
            alignment=TA_RIGHT,
            textColor=colors.white,
            spaceBefore=4,
            spaceAfter=2,
        )
    )

    # Small Note
    styles.add(
        ParagraphStyle(
            name="small-note",
            fontName=regular_font,
            fontSize=10,
            leading=13,
            alignment=TA_CENTER,
            textColor=config.TEXT_DARK,
            spaceBefore=2,
            spaceAfter=2,
        )
    )

    return styles
