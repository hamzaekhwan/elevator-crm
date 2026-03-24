#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Professional Arabic PDF Quote Generator - 4 Pages Version (A4)
Integrated with Django models for dynamic data
Requirements:
    pip install reportlab arabic-reshaper python-bidi
"""

import os
from collections import OrderedDict
from io import BytesIO
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from apps.core.pdf_config import (
    format_currency,
    make_styles,
    pdf_config,
    reshaper,
    sh_multiline,
    normalize_text,
)


# ================== Header & Footer ==================
def draw_header(canvas: Canvas, doc, quote, page_num: int):
    """Draw professional header with company info - A4 optimized"""
    w, h = pdf_config.page_size
    header_height = 25 * mm

    canvas.saveState()

    # Header background
    canvas.setFillColor(pdf_config.PRIMARY)
    canvas.rect(0, h - header_height, w, header_height, fill=1, stroke=0)

    # Gold line
    canvas.setStrokeColor(colors.HexColor("#FFD700"))
    canvas.setLineWidth(1.5)
    canvas.line(0, h - header_height, w, h - header_height)

    # Logo
    if os.path.exists(pdf_config.LOGO_PATH):
        try:
            iw, ih = 35 * mm, 16 * mm
            x = 8 * mm
            y = h - header_height + (header_height - ih) / 2
            canvas.drawImage(
                pdf_config.LOGO_PATH,
                x,
                y,
                iw,
                ih,
                preserveAspectRatio=True,
                mask="auto",
            )
        except Exception as e:
            print("Logo error:", e)

    # Company name
    canvas.setFillColor(colors.white)
    canvas.setFont(
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold",
        10,
    )
    canvas.drawCentredString(w / 2, h - 10 * mm, reshaper("شركة مصاعد جود للمقاولات"))

    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        8,
    )
    canvas.drawCentredString(
        w / 2, h - 15 * mm, reshaper("تميز في التصنيع والتركيب و الصيانة")
    )

    # Quote number and date
    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        7,
    )
    quote_number = reshaper(f"رقم العرض: {quote.quote_number}")
    canvas.drawRightString(w - 8 * mm, h - 7 * mm, quote_number)

    date_text = str(quote.creating_date)
    canvas.drawRightString(w - 8 * mm, h - 12 * mm, date_text)

    page_text = reshaper(f"صفحة {page_num}")
    canvas.drawRightString(w - 8 * mm, h - 17 * mm, page_text)

    canvas.restoreState()


def draw_footer(canvas: Canvas, doc):
    """Draw footer with company information - A4 optimized"""
    w, h = pdf_config.page_size
    footer_height = 18 * mm

    canvas.saveState()

    # Gray background
    canvas.setFillColor(colors.HexColor("#8C8888"))
    canvas.rect(0, 0, w, footer_height, fill=1, stroke=0)

    # Company branches info
    canvas.setFillColor(colors.white)
    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        7,
    )
    line1 = reshaper(
        "السعودية | الفرع الأول: 05XXXXXXXX / الفرع الثاني: 05XXXXXXXX / الفرع الثالث: 05XXXXXXXX / الفرع الرابع: 05XXXXXXXX"
    )
    canvas.drawCentredString(w / 2, footer_height - 5 * mm, line1)

    canvas.setFont("Helvetica", 6)
    line2 = "K.S.A | Branch 1: 05XXXXXXXX / Branch 2: 05XXXXXXXX / Branch 3: 05XXXXXXXX / Branch 4: 05XXXXXXXX"
    canvas.drawCentredString(w / 2, footer_height - 9 * mm, line2)

    # Unified number and website
    canvas.setFont("Helvetica-Bold", 7)
    canvas.drawString(w / 2 - 65 * mm, footer_height - 14 * mm, "Unified No.")
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawCentredString(w / 2 - 25 * mm, footer_height - 14 * mm, "9200 084 19")
    canvas.setFont(
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold",
        7,
    )
    arabic_unified = reshaper("الرقم الموحد")
    canvas.drawString(w / 2 + 5 * mm, footer_height - 14 * mm, arabic_unified)
    canvas.setFont("Helvetica-Bold", 7)
    canvas.drawString(
        w / 2 + 30 * mm, footer_height - 14 * mm, "www.example.com"
    )

    canvas.restoreState()


# ================== Page Creation Functions ==================
def create_page_1(styles, quote, item=None):
    """
    Page 1: Cover + Offer Info + General Specifications - A4 optimized
    """
    elements = []

    # Select item if not provided
    if item is None:
        item = quote.items.first()

    elements.append(Spacer(1, 4 * mm))

    # Main title
    title_table = Table(
        [
            [
                Paragraph(
                    reshaper("العرض الفني والمالي "),
                    styles["main-title"],
                )
            ]
        ],
        colWidths=[170 * mm],
    )
    title_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.LIGHT_BG),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LINEABOVE", (0, 0), (-1, 0), 2, pdf_config.PRIMARY),
                ("LINEBELOW", (0, -1), (-1, -1), 2, pdf_config.PRIMARY),
            ]
        )
    )
    elements.append(title_table)

    elements.append(Spacer(1, 3 * mm))

    # Opening statement - hardcoded as in original
    opening_text = """تتشرف شركة مصاعد جود للمقاولات بتقديم العرض الفني و المالي 
 وفق المواصفات الموضحة أدناه ."""
    elements.append(
        Paragraph(
            sh_multiline(opening_text, 160),
            styles["opening-statement"],
        )
    )

    elements.append(Spacer(1, 2 * mm))
    # Customer & Sales Info in two columns
    info_data = [
        # صف 1: عناية - كامل العرض (عمودين مدمجين)
        [
            Paragraph(
                f"<b>{sh_multiline(quote.concerned or '', 140)}</b>",
                styles["body-text-value"],
            ),
            "",  # merged
            "",  # merged
            Paragraph(reshaper("عناية:"), styles["item-style"]),
        ],
        # صف 2: العنوان - كامل العرض
        [
            Paragraph(
                f"<b>{sh_multiline(quote.address or '', 140)}</b>",
                styles["body-text-value"],
            ),
            "",  # merged
            "",  # merged
            Paragraph(reshaper("العنوان:"), styles["item-style"]),
        ],
        # صف 3: رقم الجوال + مسؤول المبيعات (4 أعمدة)
        [
            Paragraph(
                f"<b>{reshaper(quote.client.sales_rep.full_name)}</b>",
                styles["body-text-value"],
            ),
            Paragraph(reshaper("مسؤول المبيعات:"), styles["item-style"]),
            Paragraph(
                f"<b>{reshaper(quote.client.phone_number)}</b>",
                styles["body-text-value"],
            ),
            Paragraph(reshaper("رقم الجوال:"), styles["item-style"]),
        ],
        # صف 4: جوال المبيعات + طبيعة المشروع
        [
            Paragraph(
                f"<b>{reshaper(quote.client.sales_rep.phone_number)}</b>",
                styles["body-text-value"],
            ),
            Paragraph(reshaper("رقم الجوال:"), styles["item-style"]),
            Paragraph(
                f"<b>{sh_multiline(quote.project_type or '', 50)}</b>",
                styles["body-text-value"],
            ),
            Paragraph(reshaper("طبيعة المشروع:"), styles["item-style"]),
        ],
    ]

    info_table = Table(info_data, colWidths=[55 * mm, 40 * mm, 55 * mm, 40 * mm])
    info_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (-1, -1),
                    [colors.white, pdf_config.LIGHT_BG],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                # دمج أول 3 أعمدة في صف العناية والعنوان
                ("SPAN", (0, 0), (2, 0)),  # صف عناية
                ("SPAN", (0, 1), (2, 1)),  # صف العنوان
            ]
        )
    )
    elements.append(info_table)

    elements.append(Spacer(1, 3 * mm))

    # General Specifications Header
    header_table = Table(
        [[Paragraph(reshaper("المواصفات العامة"), styles["page-title"])]],
        colWidths=[170 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 1 * mm))

    # General Specifications - 4 columns layout
    spec_data = item.elevator_spec if item else {}
    spec_items = [
        ("عدد المصاعد", spec_data.get("quantity", "")),
        ("نوع المصعد", spec_data.get("elevator_type", "")),
        ("نظام التشغيل", spec_data.get("operation_system", "")),
        ("السرعة", spec_data.get("speed_ms", "")),
        ("عدد الوقفات", spec_data.get("stops_number", "")),
        ("نوع المحرك", spec_data.get("engine", "")),
        ("الحمولة", spec_data.get("capacity_kg", "")),
        ("قياس البئر", spec_data.get("well_dimensions", "")),
        ("عدد الأشخاص", spec_data.get("capacity_persons", "")),
        ("قياس ونوع الأبواب", spec_data.get("doors_type", "")),
        ("قياس الصاعدة التقريبي (+-5)سم", spec_data.get("cabin_dimensions", "")),
        ("عدد مداخل الكبينة", spec_data.get("entrances_number", "")),
        ("عدد الأبواب", spec_data.get("doors_count", "")),
        ("عمق الحفرة", spec_data.get("hole_depth", "")),
        ("موضع المحرك", spec_data.get("engine_location", "")),
        # ("قياس الباب الخارجي", spec_data.get("outdoor_dimensions", "")),
        ("نوع لوحة التحكم", spec_data.get("control_panel", "")),
        ("البطارية", spec_data.get("emergency_device", "")),
        ("وظيفة البطارية", spec_data.get("emergency_function", "")),
    ]

    # Build rows (2 pairs per row)
    spec_rows = []
    for i in range(0, len(spec_items), 2):
        row_cells = []

        # Left pair
        if i + 1 < len(spec_items):
            label2, val2 = spec_items[i + 1]
            row_cells.append(
                Paragraph(
                    sh_multiline(normalize_text(str(val2)), 50),
                    styles["body-text-value"],
                )
            )
            row_cells.append(Paragraph(sh_multiline(label2, 28), styles["item-style"]))
        else:
            row_cells.extend(["", ""])

        # Right pair
        label1, val1 = spec_items[i]
        row_cells.append(
            Paragraph(
                sh_multiline(normalize_text(str(val1)), 50), styles["body-text-value"]
            )
        )
        row_cells.append(Paragraph(sh_multiline(label1, 28), styles["item-style"]))

        spec_rows.append(row_cells)

    spec_table = Table(spec_rows, colWidths=[57 * mm, 37 * mm, 57 * mm, 37 * mm])
    spec_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (1, 0), (1, -1), pdf_config.LIGHT_BG),
                ("BACKGROUND", (3, 0), (3, -1), pdf_config.LIGHT_BG),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(spec_table)

    return elements


def create_page_2(styles, quote, item=None):
    """
    Page 2: Cabin Specs + Safety Systems + Civil Works - A4 optimized
    With dynamic spacing based on content volume to fit all content in one page
    """
    elements = []

    # Select item if not provided
    if item is None:
        item = quote.items.first()

    # Calculate content counts for dynamic sizing
    safety_list = item.security_spec if item else []
    tasks = item.work_requirements if item else []
    total_dynamic_items = len(safety_list) + len(tasks)

    # Determine spacing and padding based on content volume
    # More items = tighter spacing to fit everything
    if total_dynamic_items > 20:
        section_spacing = 0.5 * mm
        table_padding = 1
        header_padding = 1.5
        inner_spacing = 0.5 * mm
    elif total_dynamic_items > 12:
        section_spacing = 1 * mm
        table_padding = 1.5
        header_padding = 2
        inner_spacing = 1 * mm
    else:
        section_spacing = 2 * mm
        table_padding = 2
        header_padding = 3
        inner_spacing = 1.5 * mm

    # ===== Cabin Specifications =====
    header_table = Table(
        [[Paragraph(reshaper("مواصفات الصاعدة"), styles["page-title"])]],
        colWidths=[170 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), header_padding),
                ("BOTTOMPADDING", (0, 0), (-1, -1), header_padding),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, inner_spacing))

    # Room spec items
    spec_data = item.room_spec if item else {}
    cabin_items = [
        ("الحوائط الخارجية", spec_data.get("external_walls", "")),
        ("الحوائط الداخلية", spec_data.get("interior_walls", "")),
        ("السقف", spec_data.get("roof", "")),
        ("الإنارة", spec_data.get("lighting", "")),
        ("مروحة مخفية", spec_data.get("fan", "")),
        ("الانتركم", spec_data.get("intercom", "")),
        ("ستارة ضوئية", spec_data.get("ligth_curtain", "")),
        ("باب الصاعدة", spec_data.get("door", "")),
        ("شاشة الأزرار", spec_data.get("buttons_screen", "")),
        ("مرآة داخلية", spec_data.get("mirror", "")),
        ("جرس إنذار", spec_data.get("alarm", "")),
        ("أرضية الصاعدة", spec_data.get("floor", "")),
        ("تشطيب الصاعدة", spec_data.get("cabin_finishing", "")),
    ]

    # Build cabin rows
    cabin_rows = []
    for i in range(0, len(cabin_items), 2):
        row = []
        # Left pair
        if i + 1 < len(cabin_items):
            label2, val2 = cabin_items[i + 1]
            row.append(
                Paragraph(sh_multiline(str(val2), 50), styles["body-text-value"])
            )
            row.append(Paragraph(sh_multiline(label2, 28), styles["item-style"]))
        else:
            row.extend(["", ""])

        # Right pair
        label1, val1 = cabin_items[i]
        row.append(Paragraph(sh_multiline(str(val1), 50), styles["body-text-value"]))
        row.append(Paragraph(sh_multiline(label1, 28), styles["item-style"]))

        cabin_rows.append(row)

    cabin_table = Table(cabin_rows, colWidths=[55 * mm, 37 * mm, 55 * mm, 37 * mm])
    cabin_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (1, 0), (1, -1), pdf_config.LIGHT_BG),
                ("BACKGROUND", (3, 0), (3, -1), pdf_config.LIGHT_BG),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.SECONDARY),
                ("TOPPADDING", (0, 0), (-1, -1), table_padding),
                ("BOTTOMPADDING", (0, 0), (-1, -1), table_padding),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    elements.append(cabin_table)

    elements.append(Spacer(1, section_spacing + 1 * mm))

    # ===== Safety Systems =====
    safety_header = Table(
        [[Paragraph(reshaper("دلائل الحركة وأجهزة الأمان"), styles["page-title"])]],
        colWidths=[170 * mm],
    )
    safety_header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), header_padding),
                ("BOTTOMPADDING", (0, 0), (-1, -1), header_padding),
            ]
        )
    )
    elements.append(safety_header)
    elements.append(Spacer(1, inner_spacing))

    safety_rows = []
    for i in range(0, len(safety_list), 2):
        row = []
        # Left pair
        if i + 1 < len(safety_list):
            entry2 = safety_list[i + 1]
            if isinstance(entry2, dict):
                row.append(
                    Paragraph(
                        sh_multiline(entry2.get("description", ""), 50),
                        styles["body-text-value"],
                    )
                )
                row.append(
                    Paragraph(
                        sh_multiline(entry2.get("title", ""), 28), styles["item-style"]
                    )
                )
            else:
                row.extend(["", ""])
        else:
            row.extend(["", ""])

        # Right pair
        if i < len(safety_list):
            entry1 = safety_list[i]
            if isinstance(entry1, dict):
                row.append(
                    Paragraph(
                        sh_multiline(entry1.get("description", ""), 50),
                        styles["body-text-value"],
                    )
                )
                row.append(
                    Paragraph(
                        sh_multiline(entry1.get("title", ""), 28), styles["item-style"]
                    )
                )
            else:
                row.extend(["", ""])

        safety_rows.append(row)

    if not safety_rows:
        safety_rows = [["", "", "لا توجد معلومات", ""]]

    safety_table = Table(safety_rows, colWidths=[55 * mm, 37 * mm, 55 * mm, 37 * mm])
    safety_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (1, 0), (1, -1), pdf_config.LIGHT_BG),
                ("BACKGROUND", (3, 0), (3, -1), pdf_config.LIGHT_BG),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 0.5, pdf_config.PRIMARY),
                ("TOPPADDING", (0, 0), (-1, -1), table_padding),
                ("BOTTOMPADDING", (0, 0), (-1, -1), table_padding),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    elements.append(safety_table)

    elements.append(Spacer(1, section_spacing))

    # ===== Civil Works =====
    civil_works_on_owner = item.civil_works_on_owner if item else True

    if civil_works_on_owner:
        civil_works_title = "الأعمال التحضيرية والمدنية التي تتعين على المالك"
    else:
        civil_works_price = getattr(item, "civil_works_price", "") or ""
        civil_works_title = (
            f"الأعمال الإنشائية والمدنية في الموقع وقيمتها ({civil_works_price} ر.س)"
        )

    header_table2 = Table(
        [
            [
                Paragraph(
                    reshaper(civil_works_title),
                    styles["page-title"],
                )
            ]
        ],
        colWidths=[190 * mm],
    )
    header_table2.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), header_padding),
                ("BOTTOMPADDING", (0, 0), (-1, -1), header_padding),
            ]
        )
    )
    elements.append(header_table2)
    elements.append(Spacer(1, inner_spacing))

    task_rows = []
    for idx, task in enumerate(tasks, start=1):
        task_text = task if isinstance(task, str) else task.get("description", "")
        task_rows.append(
            [
                Paragraph(sh_multiline(task_text, 175), styles["body-text-value"]),
                Paragraph(reshaper("•"), styles["item-style"]),
            ]
        )

    if not task_rows:
        task_rows = [["لا توجد مهام محددة", ""]]

    task_table = Table(task_rows, colWidths=[180 * mm, 10 * mm])
    task_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TEXTCOLOR", (1, 0), (1, -1), pdf_config.PRIMARY),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (-1, -1),
                    [colors.white, pdf_config.LIGHT_BG],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), table_padding + 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), table_padding + 1),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(task_table)

    return elements


def create_page_3(styles, quote, item=None):
    """
    Page 3: Warranty and Maintenance + Delivery Terms - A4 optimized
    """
    elements = []

    # Select item if not provided
    if item is None:
        item = quote.items.first()

    # Header - Warranty
    header_table = Table(
        [[Paragraph(reshaper("الصيانة والضمان"), styles["page-title"])]],
        colWidths=[170 * mm],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 2 * mm))

    # Warranty items
    warranty_list = item.maintainance_warranty if item else []

    warranty_rows = []
    for item_text in warranty_list:
        warranty_text = (
            item_text
            if isinstance(item_text, str)
            else item_text.get("description", "")
        )
        warranty_rows.append(
            [
                Paragraph(sh_multiline(warranty_text, 170), styles["body-text-value"]),
                Paragraph(reshaper("•"), styles["item-style"]),
            ]
        )

    if not warranty_rows:
        warranty_rows = [["لا توجد بنود ضمان", ""]]

    warranty_table = Table(warranty_rows, colWidths=[160 * mm, 10 * mm])
    warranty_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TEXTCOLOR", (-1, 0), (-1, -1), pdf_config.SUCCESS),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (-1, -1),
                    [colors.white, colors.HexColor("#F1F8F4")],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(warranty_table)

    elements.append(Spacer(1, 3 * mm))

    # Bottom note
    note_text = (
        "ملكية المصعد: يعتبر المصعد ملكاً لشركة مصاعد جود و لها حق التصرف فيه و يمنع تشغيله من قبل أي طرف حتى لو "
        "انتقلت ملكية البناء لطرف آخر مالم تسدد قيمة المصعد كاملة حسب طريقة الدفعات"
    )
    note_table = Table(
        [[Paragraph(sh_multiline(note_text, 170), styles["small-note"])]],
        colWidths=[170 * mm],
    )
    note_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(note_table)

    elements.append(Spacer(1, 5 * mm))

    # ===== Delivery Terms Section =====
    delivery_header = Table(
        [[Paragraph(reshaper("فترة التوريد والتركيب"), styles["page-title"])]],
        colWidths=[170 * mm],
    )
    delivery_header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    elements.append(delivery_header)
    elements.append(Spacer(1, 2 * mm))

    duration_list = item.duration if item else []
    delivery_rows = []
    for desc_item in duration_list:
        desc_text = (
            desc_item
            if isinstance(desc_item, str)
            else desc_item.get("description", "")
        )
        delivery_rows.append(
            [
                Paragraph(sh_multiline(desc_text, 150), styles["body-text-value"]),
                Paragraph(reshaper("•"), styles["item-style"]),
            ]
        )

    if not delivery_rows:
        delivery_rows = [["لا توجد معلومات عن فترة التوريد", ""]]

    delivery_table = Table(delivery_rows, colWidths=[160 * mm, 10 * mm])
    delivery_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TEXTCOLOR", (-1, 0), (-1, -1), pdf_config.ACCENT),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (-1, -1),
                    [colors.white, colors.HexColor("#F8F9FA")],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(delivery_table)

    return elements


from num2words import num2words


def tafqeet(amount):
    """تحويل مبلغ رقمي إلى تفقيط عربي"""
    if not amount:
        return ""
    try:
        amount = float(amount)
    except (ValueError, TypeError):
        return ""

    riyals = int(amount)
    halalas = round((amount - riyals) * 100)
    riyal_text = num2words(riyals, lang="ar")

    if halalas > 0:
        halala_text = num2words(halalas, lang="ar")
        return f"{riyal_text} ريال سعودي و {halala_text} هللة فقط لا غير"
    else:
        return f"{riyal_text} ريال سعودي فقط لا غير"


def format_number_only(amount):
    """تنسيق الرقم بالفواصل بدون عملة"""
    try:
        amount = float(amount)
        if amount == int(amount):
            return f"{int(amount):,}"
        return f"{amount:,.2f}"
    except (ValueError, TypeError):
        return "0"


def create_page_4(styles, quote, item=None):
    """
    Page 4: Optional Addons + Price + Signatures - A4 optimized
    """
    elements = []

    # Select item if not provided
    if item is None:
        item = quote.items.first()

    # ===== Optional Addons Section (only if addons exist) =====
    try:
        col_title_style = styles["column-title"]
    except Exception:
        try:
            col_title_style = styles["column-titile"]  # Handle typo in original
        except Exception:
            col_title_style = styles["body-text"]

    optional_reqs = item.optional_requirements if item else []
    # Filter to only valid dict entries that have actual data
    valid_addons = [
        a
        for a in optional_reqs
        if isinstance(a, dict) and (a.get("item") or a.get("price"))
    ]

    if valid_addons:
        addons_header = Table(
            [
                [
                    Paragraph(
                        reshaper(
                            "إضافات اختيارية (غير شاملة ضريبة القيمة المضافة 15%)"
                        ),
                        styles["page-title"],
                    )
                ]
            ],
            colWidths=[190 * mm],
        )
        addons_header.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 1),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                ]
            )
        )
        elements.append(addons_header)
        elements.append(Spacer(1, 1 * mm))

        # Addons table
        addon_data = [
            # [
            #     Paragraph(reshaper("السعر (ريال)"), col_title_style),
            #     Paragraph(reshaper("الإضافة"), col_title_style),
            # ]
        ]

        for addon in valid_addons:
            addon_data.append(
                [
                    Paragraph(
                        reshaper(format_currency(addon.get("price", 0))),
                        styles["body-text-value"],
                    ),
                    Paragraph(
                        sh_multiline(addon.get("item", ""), 155),
                        styles["body-text-value"],
                    ),
                ]
            )

        addon_table = Table(addon_data, colWidths=[35 * mm, 155 * mm])
        addon_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), pdf_config.SECONDARY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                    ("BOX", (0, 0), (-1, -1), 1, pdf_config.SECONDARY),
                    ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(addon_table)

        elements.append(Spacer(1, 1 * mm))

    # ===== Enhanced Price Block =====
    price_header = Table(
        [[Paragraph(reshaper("السعر و الدفعات"), styles["page-title"])]],
        colWidths=[190 * mm],
    )
    price_header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    elements.append(price_header)

    # Subtle highlight color for the numeric price
    NUM_HIGHLIGHT = "#D6EAF8"

    # Build price display rows dynamically based on flags
    price_display_rows = []

    # 1. السعر قبل الضريبة (بدون 15%)
    if getattr(quote, "show_price_before_tax", False) and quote.price_before_tax:
        num_only = format_number_only(quote.price_before_tax)
        tafqeet_text = tafqeet(quote.price_before_tax)
        price_display_rows.append(
            [
                Paragraph(
                    f"<para alignment='center'>"
                    f"<font size='12'><b>{reshaper(tafqeet_text)}</b></font>"
                    f"&nbsp;&nbsp;"
                    f"<font size='16' backColor='{NUM_HIGHLIGHT}'>&nbsp;({reshaper(num_only)})&nbsp;</font>"
                    f"</para>",
                    styles["body-text"],
                )
            ]
        )
        price_display_rows.append(
            [
                Paragraph(
                    f"<para alignment='center'>{reshaper('السعر قبل الضريبة (بدون 15%)')}</para>",
                    styles["body-text-value"],
                )
            ]
        )

    # 2. السعر بعد إضافة الضريبة (15%)
    if getattr(quote, "show_price_after_tax", True) and quote.price_after_tax:
        num_only = format_number_only(quote.price_after_tax)
        tafqeet_text = tafqeet(quote.price_after_tax)
        price_display_rows.append(
            [
                Paragraph(
                    f"<para alignment='center'>"
                    f"<font size='12'><b>{reshaper(tafqeet_text)}</b></font>"
                    f"&nbsp;&nbsp;"
                    f"<font size='18' backColor='{NUM_HIGHLIGHT}'>&nbsp;({reshaper(num_only)})&nbsp;</font>"
                    f"</para>",
                    styles["body-text"],
                )
            ]
        )
        price_display_rows.append(
            [
                Paragraph(
                    f"<para alignment='center'>{reshaper('السعر شامل ضريبة القيمة المضافة (15%)')}</para>",
                    styles["body-text-value"],
                )
            ]
        )

    # 3. السعر بعد الخصم
    if (
        getattr(quote, "show_price_after_discount", False)
        and quote.price_after_discount
    ):
        num_only = format_number_only(quote.price_after_discount)
        tafqeet_text = tafqeet(quote.price_after_discount)
        discount_text = (
            f"السعر بعد الخصم ({quote.discount_type}) - شامل ضريبة القيمة المضافة(15%)"
            if quote.discount_type
            else "السعر بعد الخصم - شامل ضريبة القيمة المضافة(15%)"
        )
        price_display_rows.append(
            [
                Paragraph(
                    f"<para alignment='center'>"
                    f"<font size='12'><b>{reshaper(tafqeet_text)}</b></font>"
                    f"&nbsp;&nbsp;"
                    f"<font size='18' backColor='{NUM_HIGHLIGHT}'>&nbsp;({reshaper(num_only)})&nbsp;</font>"
                    f"</para>",
                    styles["body-text"],
                )
            ]
        )
        price_display_rows.append(
            [
                Paragraph(
                    f"<para alignment='center'>{reshaper(discount_text)}</para>",
                    styles["body-text-value"],
                )
            ]
        )

    # Show price table if we have prices
    if price_display_rows:
        price_display = Table(price_display_rows, colWidths=[190 * mm])

        # Build dynamic style - no lines, clean look
        table_style = [
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F5F5F5")),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]

        # Add padding and highlight for price rows
        for i in range(0, len(price_display_rows), 2):
            # Price row - highlighted background with more padding for bigger text
            table_style.append(
                ("BACKGROUND", (0, i), (-1, i), colors.HexColor("#E8F4FD"))
            )
            table_style.append(("TOPPADDING", (0, i), (0, i), 10))
            table_style.append(("BOTTOMPADDING", (0, i), (0, i), 6))
            # Subtitle row
            if i + 1 < len(price_display_rows):
                table_style.append(
                    ("BACKGROUND", (0, i + 1), (-1, i + 1), colors.HexColor("#E8F4FD"))
                )  # أضف هذا
                table_style.append(("TOPPADDING", (0, i + 1), (0, i + 1), 2))
                table_style.append(("BOTTOMPADDING", (0, i + 1), (0, i + 1), 8))
        price_display.setStyle(TableStyle(table_style))
        elements.append(price_display)

    # Price info - contain value only (centered) with different color
    if quote.contain:
        # elements.append(Spacer(1, 1 * mm))
        contain_table = Table(
            [
                [
                    Paragraph(
                        f"<para alignment='center'>{sh_multiline(quote.contain, 190)}</para>",
                        styles["body-text-value"],
                    )
                ]
            ],
            colWidths=[190 * mm],
        )
        contain_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#E8F4FD")),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        elements.append(contain_table)

    # Valid until - smaller box
    if quote.valid_until:
        elements.append(Spacer(1, 1 * mm))
        valid_table = Table(
            [
                [
                    Paragraph(
                        f"<para alignment='center'>{reshaper(f'ساري لغاية: {quote.valid_until}')}</para>",
                        styles["body-text-value"],
                    )
                ]
            ],
            colWidths=[50 * mm],
        )
        valid_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF3E0")),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("BOX", (0, 0), (-1, -1), 0.5, pdf_config.ACCENT),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        # Center the small table
        centered_valid = Table([[valid_table]], colWidths=[190 * mm])
        centered_valid.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER")]))
        elements.append(centered_valid)

    # Payment schedule - only show if there are valid entries
    payment_strategy = item.payment_strategy if item else []

    # Filter valid payment entries
    valid_payments = [
        entry
        for entry in payment_strategy
        if isinstance(entry, dict)
        and (entry.get("description") or entry.get("percentage"))
    ]

    if valid_payments:
        elements.append(Spacer(1, 1 * mm))

        # Determine the last applicable price based on priority:
        # price_after_discount > price_after_tax > price_before_tax
        base_price = 0
        if (
            getattr(quote, "show_price_after_discount", False)
            and quote.price_after_discount
        ):
            base_price = float(quote.price_after_discount)
        elif getattr(quote, "show_price_after_tax", True) and quote.price_after_tax:
            base_price = float(quote.price_after_tax)
        elif getattr(quote, "show_price_before_tax", False) and quote.price_before_tax:
            base_price = float(quote.price_before_tax)

        payment_data = [
            [
                Paragraph(reshaper("المبلغ (ر.س)"), col_title_style),
                Paragraph(reshaper("النسبة"), col_title_style),
                Paragraph(reshaper("طريقة الدفعات"), col_title_style),
            ]
        ]

        for entry in valid_payments:
            # Extract numeric percentage value
            pct_str = entry.get("percentage", "0")
            try:
                pct_value = float(str(pct_str).replace("%", "").strip())
            except (ValueError, TypeError):
                pct_value = 0
            calculated_amount = base_price * pct_value / 100

            payment_data.append(
                [
                    Paragraph(
                        reshaper(format_currency(calculated_amount)),
                        styles["body-text-value"],
                    ),
                    Paragraph(
                        reshaper(entry.get("percentage", "")),
                        styles["body-text-value"],
                    ),
                    Paragraph(
                        sh_multiline(entry.get("description", ""), 120),
                        styles["body-text-value"],
                    ),
                ]
            )

        payment_table = Table(payment_data, colWidths=[35 * mm, 20 * mm, 130 * mm])
        payment_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), pdf_config.SECONDARY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                    ("BOX", (0, 0), (-1, -1), 1, pdf_config.SECONDARY),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#F8F9FA")],
                    ),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        elements.append(payment_table)

    elements.append(Spacer(1, 2 * mm))

    # ===== Signatures =====
    stamp_flowable = (
        Image(pdf_config.STAMP_PATH, width=25 * mm, height=18 * mm)
        if os.path.exists(pdf_config.STAMP_PATH)
        else Paragraph(reshaper("شركة مصاعد جود للمقاولات"), styles["body-text"])
    )

    sig_data = [
        [
            Paragraph(reshaper("توقيع العميل"), styles["item-style"]),
            Paragraph(reshaper("شركة مصاعد جود للمقاولات"), styles["item-style"]),
        ],
        [
            Paragraph(reshaper(quote.client.full_name_ar), styles["body-text"]),
            stamp_flowable,
        ],
    ]

    sig_table = Table(
        sig_data, colWidths=[110 * mm, 70 * mm], rowHeights=[8 * mm, 18 * mm]
    )
    sig_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (0, 0), (-1, 0), pdf_config.LIGHT_BG),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(sig_table)

    return elements


# ================== Document Builder ==================
def build_document(quote, output_path: str | None = None) -> bytes:
    """
    Build the 4-page A4 PDF for the given Quote and return bytes.
    If output_path is provided, PDF bytes are also written to that file.

    Args:
        quote: Quote model instance from database
        output_path: Optional file path to save PDF

    Returns:
        bytes: PDF file content
    """
    # Prepare fonts/styles
    pdfmetrics.registerFont(TTFont(pdf_config.FONT_NAME, pdf_config.FONT_FILE))
    pdfmetrics.registerFont(
        TTFont(pdf_config.BOLD_FONT_NAME, pdf_config.BOLD_FONT_FILE)
    )
    registerFontFamily(
        pdf_config.FONT_NAME,
        normal=pdf_config.FONT_NAME,
        bold=pdf_config.BOLD_FONT_NAME,
    )

    styles = make_styles((pdf_config.FONT_NAME, pdf_config.BOLD_FONT_NAME))

    # Use a buffer so we can return bytes
    buffer = BytesIO()

    # Document setup - A4 size
    w, h = pdf_config.page_size  # A4: 210 × 297 mm
    top_margin = 26 * mm
    bottom_margin = 16 * mm
    side_margin = 12 * mm

    # Create frame
    main_frame = Frame(
        side_margin,
        bottom_margin,
        w - 2 * side_margin,
        h - top_margin - bottom_margin,
        leftPadding=3,
        rightPadding=3,
        topPadding=3,
        bottomPadding=3,
        showBoundary=0,
    )

    doc = BaseDocTemplate(
        buffer,
        pagesize=pdf_config.page_size,
        rightMargin=side_margin,
        leftMargin=side_margin,
        topMargin=top_margin,
        bottomMargin=bottom_margin,
        title=f"عرض سعر {quote.quote_number}",
        author="شركة مصاعد جود",
    )

    def on_every_page(canvas_obj, doc_obj):
        """Called on every page"""
        page_num = canvas_obj.getPageNumber()
        draw_header(canvas_obj, doc_obj, quote, page_num)
        # Show footer on pages 3-4
        if page_num >= 3:
            draw_footer(canvas_obj, doc_obj)

    main_template = PageTemplate(id="Main", frames=[main_frame], onPage=on_every_page)
    doc.addPageTemplates([main_template])

    # pick the first QuoteItem (if any)
    item = quote.items.first()
    if not item:
        raise ValueError(
            f"Quote {quote.quote_number} must have at least one QuoteItem to generate PDF"
        )

    # Build story (4 pages)
    story = []

    # Page 1: Cover + General Specs
    story.extend(create_page_1(styles, quote, item))
    story.append(PageBreak())

    # Page 2: Cabin + Safety + Civil Works
    story.extend(create_page_2(styles, quote, item))
    story.append(PageBreak())

    # Page 3: Warranty + Delivery
    story.extend(create_page_3(styles, quote, item))
    story.append(PageBreak())

    # Page 4: Addons + Price + Signatures
    story.extend(create_page_4(styles, quote, item))

    # Build PDF
    doc.build(story)

    pdf_bytes = buffer.getvalue()
    buffer.close()

    # Write to disk if path provided
    if output_path:
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    return pdf_bytes
