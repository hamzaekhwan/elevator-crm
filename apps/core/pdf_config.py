from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm


@dataclass
class PDFConfig:
    # BASE_DIR
    BASE_DIR: Path = Path(__file__).parent.parent.parent

    # Page configuration - A4 Standard Size
    PAGE_WIDTH: float = 210 * mm
    PAGE_HEIGHT: float = 297 * mm

    # Colors
    PRIMARY: colors.Color = field(default_factory=lambda: colors.HexColor("#0A5AAE"))
    SECONDARY: colors.Color = field(default_factory=lambda: colors.HexColor("#1E88E5"))
    ACCENT: colors.Color = field(default_factory=lambda: colors.HexColor("#E29A80"))
    GREY: colors.Color = field(default_factory=lambda: colors.HexColor("#757575"))
    LIGHT_GREY: colors.Color = field(default_factory=lambda: colors.HexColor("#C8C8C8"))
    LIGHT_BG: colors.Color = field(default_factory=lambda: colors.HexColor("#F5F7FA"))
    TEXT_DARK: colors.Color = field(default_factory=lambda: colors.HexColor("#2C3E50"))
    TITLE_DARK: colors.Color = field(default_factory=lambda: colors.HexColor("#1A237E"))
    SUCCESS: colors.Color = field(default_factory=lambda: colors.HexColor("#7DE081"))
    HEADER_BG: colors.Color = field(default_factory=lambda: colors.HexColor("#0D47A1"))

    # Fonts
    FONT_FILE: Path = field(
        default=BASE_DIR / "static/fonts/NotoSansArabic-Regular.ttf"
    )
    FONT_NAME: str = "NotoSansArabic"
    BOLD_FONT_FILE: Path = field(
        default=BASE_DIR / "static/fonts/NotoSansArabic-Bold.ttf"
    )
    BOLD_FONT_NAME: str = "NotoSansArabic-Bold"

    # Assets
    LOGO_PATH: Path = field(default=BASE_DIR / "static/images/white_logo.png")
    STAMP_PATH: Path = field(default=BASE_DIR / "static/images/sales_stamp.png")
    SIGNATURE_PATH: Path = field(default=BASE_DIR / "static/images/signature.png")

    @property
    def page_size(self) -> tuple[float, float]:
        return (self.PAGE_WIDTH, self.PAGE_HEIGHT)


pdf_config = PDFConfig()


def reshaper(text: str) -> str:
    return get_display(arabic_reshaper.reshape(text))


def make_styles(font_info=(pdf_config.FONT_NAME, pdf_config.BOLD_FONT_NAME)):
    """Create enhanced paragraph styles"""
    regular_font, bold_font = font_info

    styles = getSampleStyleSheet()

    styles.add(
        ParagraphStyle(
            name="body-text-value",
            fontName=regular_font,
            fontSize=12,  # غير الرقم حسب ما تبي
            leading=14,
            alignment=TA_RIGHT,
            textColor=pdf_config.TEXT_DARK,
        )
    )

    styles.add(
        ParagraphStyle(
            name="main-title",
            fontName=bold_font,
            fontSize=22,
            leading=32,
            alignment=TA_CENTER,
            textColor=pdf_config.TITLE_DARK,
            spaceAfter=12,
        )
    )
    styles.add(
        ParagraphStyle(
            name="main-title-v2",
            fontName=bold_font,
            fontSize=17,
            leading=20,
            alignment=TA_CENTER,
            textColor=pdf_config.TITLE_DARK,
            spaceAfter=3,
        )
    )
    styles.add(
        ParagraphStyle(
            name="page-title",
            fontName=bold_font,
            fontSize=18,
            leading=26,
            alignment=TA_CENTER,
            textColor=colors.white,
        )
    )
    styles.add(
        ParagraphStyle(
            name="important-text",
            fontName=bold_font,
            fontSize=13,
            leading=17,
            alignment=TA_RIGHT,
            textColor=pdf_config.PRIMARY,
        )
    )
    styles.add(
        ParagraphStyle(
            name="section-header",
            fontName=bold_font,
            fontSize=17,
            leading=22,
            alignment=TA_CENTER,
            textColor=pdf_config.PRIMARY,
            spaceBefore=10,
            spaceAfter=10,
        )
    )
    styles.add(
        ParagraphStyle(
            name="section-header-q",
            fontName=bold_font,
            fontSize=17,
            leading=22,
            alignment=TA_CENTER,
            textColor=colors.white,
            spaceBefore=10,
            spaceAfter=10,
        )
    )
    styles.add(
        ParagraphStyle(
            name="body-text",
            fontName=regular_font,
            fontSize=13,
            leading=16,
            alignment=TA_RIGHT,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="body-text-small",
            fontName=regular_font,
            fontSize=10,
            leading=12,
            alignment=TA_RIGHT,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="item-style",
            fontName=bold_font,
            fontSize=13,
            leading=14,
            alignment=TA_RIGHT,
            textColor=pdf_config.SECONDARY,
        )
    )
    styles.add(
        ParagraphStyle(
            name="column-titile",
            fontName=bold_font,
            fontSize=14,
            leading=14,
            alignment=TA_RIGHT,
            textColor=colors.white,
        )
    )
    styles.add(
        ParagraphStyle(
            name="column-title",  # Correct spelling
            fontName=bold_font,
            fontSize=14,
            leading=14,
            alignment=TA_RIGHT,
            textColor=colors.white,
        )
    )
    styles.add(
        ParagraphStyle(
            name="item-style-owner-task",
            fontName=bold_font,
            fontSize=13,
            leading=14,
            alignment=TA_CENTER,
            textColor=pdf_config.LIGHT_GREY,
        )
    )
    styles.add(
        ParagraphStyle(
            name="opening-statement",
            fontName=regular_font,
            fontSize=16,
            leading=22,
            alignment=TA_CENTER,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="small-note",
            fontName=regular_font,
            fontSize=12,
            leading=14,
            alignment=TA_CENTER,
            textColor=colors.white,
        )
    )
    styles.add(
        ParagraphStyle(
            name="table-header",
            fontName=bold_font,
            fontSize=13,
            leading=16,
            alignment=TA_CENTER,
            textColor=colors.white,
        )
    )
    styles.add(
        ParagraphStyle(
            name="observation-text",
            fontName=regular_font,
            fontSize=12,
            leading=11,
            alignment=TA_CENTER,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="checklist-item-ar",
            fontName=bold_font,
            fontSize=13,
            leading=13,
            alignment=TA_RIGHT,
            textColor=pdf_config.SECONDARY,
        )
    )
    styles.add(
        ParagraphStyle(
            name="table-header-v2",
            fontName=bold_font,
            fontSize=13,
            leading=11,
            alignment=TA_CENTER,
            textColor=colors.white,
        )
    )
    styles.add(
        ParagraphStyle(
            name="note-text",
            fontName=regular_font,
            fontSize=13,
            leading=16,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#2C3E50"),
        )
    )
    styles.add(
        ParagraphStyle(
            name="subtitle",
            fontName=regular_font,
            fontSize=16,
            leading=20,
            alignment=TA_CENTER,
            textColor=pdf_config.SECONDARY,
            spaceAfter=4,
        )
    )
    styles.add(
        ParagraphStyle(
            name="subtitle-v2",
            fontName=regular_font,
            fontSize=13,
            leading=16,
            alignment=TA_CENTER,
            textColor=pdf_config.SECONDARY,
            spaceAfter=3,
        )
    )
    styles.add(
        ParagraphStyle(
            name="field-label-ar",
            fontName=bold_font,
            fontSize=12,
            leading=16,
            alignment=TA_RIGHT,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="field-label-en",
            fontName=bold_font,
            fontSize=12,
            leading=16,
            alignment=TA_LEFT,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="field-value-ar",
            fontName=regular_font,
            fontSize=14,
            leading=18,
            alignment=TA_RIGHT,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="field-value-ar-v2",
            fontName=regular_font,
            fontSize=12,
            leading=12,
            alignment=TA_RIGHT,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="field-label-en-v2",
            fontName=bold_font,
            fontSize=11,
            leading=13,
            alignment=TA_LEFT,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="field-label-ar-v2",
            fontName=bold_font,
            fontSize=11,
            leading=13,
            alignment=TA_RIGHT,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="field-value-en-v2",
            fontName=regular_font,
            fontSize=12,
            leading=12,
            alignment=TA_LEFT,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="field-value-center-v2",
            fontName=regular_font,
            fontSize=12,
            leading=12,
            alignment=TA_CENTER,
            textColor=pdf_config.TEXT_DARK,
        )
    )
    styles.add(
        ParagraphStyle(
            name="field-value-center",
            fontName=regular_font,
            fontSize=14,
            leading=18,
            alignment=TA_CENTER,
            textColor=pdf_config.TEXT_DARK,
        )
    )

    styles.add(
        ParagraphStyle(
            name="amount-style",
            fontName=bold_font,
            fontSize=18,
            leading=22,
            alignment=TA_CENTER,
            textColor=pdf_config.PRIMARY,
        )
    )
    styles.add(
        ParagraphStyle(
            name="date-style",
            fontName=bold_font,
            fontSize=14,
            leading=16,
            alignment=TA_CENTER,
            textColor=pdf_config.TEXT_DARK,
            spaceAfter=10,
        )
    )
    styles.add(
        ParagraphStyle(
            name="date-style-v2",
            parent=styles["Normal"],
            textColor=pdf_config.TEXT_DARK,
            alignment=TA_LEFT,
            fontSize=13,
        )
    )

    return styles


import re


def normalize_text(text: str) -> str:
    """
    إضافة مسافات حول الرموز الرابطة لمنع اعتبارها كلمة طويلة
    مثال: (230)سم*(180)سم → (230)سم * (180)سم
    """
    if not text:
        return text
    # مسافة حول *
    text = re.sub(r"\*", " * ", text)
    # مسافة حول x أو X بين أرقام
    text = re.sub(r"(?<=\d)[xX](?=\d)", " x ", text)
    # تنظيف المسافات المتعددة
    text = re.sub(r" +", " ", text)
    return text.strip()


def calculate_words_per_line(column_width_mm):
    """
    Calculate optimal words per line based on column width
    This ensures text wraps properly before reaching the edge
    """
    # Approximate calculation: ~2.5mm per Arabic character average
    chars_per_line = int(column_width_mm / 2.5)
    # Average Arabic word length is ~4-5 characters
    words_per_line = max(3, int(chars_per_line / 4.3))
    # Apply safety margin (90% of calculated value)
    return int(words_per_line * 0.95)


def sh_multiline(txt: str, column_width_mm: int) -> str:
    """
    Arabic text shaping with dynamic line breaking based on column width
    """
    if txt is None:
        return ""

    try:
        # تقسيم النص حسب فواصل الأسطر الموجودة أولاً
        lines = str(txt).split("\n")
        processed_lines = []

        for line in lines:
            if not line.strip():  # سطر فارغ
                processed_lines.append("")
                continue

            max_words = calculate_words_per_line(column_width_mm)
            words = line.split()

            if len(words) <= max_words:
                reshaped = arabic_reshaper.reshape(line)
                processed_lines.append(get_display(reshaped))
            else:
                # تقسيم السطر الطويل إلى عدة أسطر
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
    """
    Format a numeric value as a currency string with two decimals and thousands separators,
    e.g. 123456.5 -> '123,456.50 ر.س'
    Uses Decimal for precise rounding.
    """
    if value is None or value == "":
        return ""
    try:
        dec = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        # ensure we have an int and fraction part
        int_part, _ = str(dec).split(".")
        int_with_commas = f"{int(int_part):,}"
        return f"{int_with_commas} ر.س"
    except Exception:
        # fallback to safe string
        return str(value)
