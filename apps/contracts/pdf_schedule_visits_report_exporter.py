import os
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)


def load_report_data(maintenance_contract, schedule_visits):
    """Load all data needed for the report."""
    from django.utils import timezone

    visits_data = []
    for sv in schedule_visits:
        is_completed = sv.completion_date is not None
        is_overdue = not is_completed and sv.visit_date < timezone.now().date()

        technician_name = ""
        if sv.maintenance:
            technician_name = sv.maintenance.full_name

        # If completed via MaintenanceVisit, get technician from there
        if is_completed and hasattr(sv, "completed_visit") and sv.completed_visit:
            technician_name = sv.completed_visit.maintenance.full_name

        visits_data.append(
            {
                "visit_number": sv.visit_number,
                "visit_date": sv.visit_date.strftime("%Y/%m/%d"),
                "is_completed": is_completed,
                "is_overdue": is_overdue,
                "completion_date": sv.completion_date.strftime("%Y/%m/%d")
                if sv.completion_date
                else "-",
                "technician_name": technician_name or "-",
            }
        )

    mc = maintenance_contract
    subscription_no = ""
    if mc.subscription:
        subscription_no = mc.subscription.subscription_no

    return {
        "client_name": mc.client_name or "",
        "client_phone": str(mc.client_phone or ""),
        "subscription_no": subscription_no,
        "region": mc.region or "",
        "address": mc.address or "",
        "city": mc.city or "",
        "start_date": mc.start_date.strftime("%Y/%m/%d") if mc.start_date else "-",
        "end_date": mc.end_date.strftime("%Y/%m/%d") if mc.end_date else "-",
        "visits": visits_data,
        "total_visits": mc.schedule_visits.count(),
        "completed_count": mc.schedule_visits.filter(
            completion_date__isnull=False
        ).count(),
    }


def draw_report_header(canvas: Canvas, doc, report_data: dict = None):
    """Draw header on every page with company branding and report title."""
    from apps.core.pdf_config import pdf_config, reshaper

    w, h = doc.pagesize
    header_height = 28 * mm

    canvas.saveState()

    # Blue header bar
    canvas.setFillColor(pdf_config.PRIMARY)
    canvas.rect(0, h - header_height, w, header_height, fill=1, stroke=0)

    # Gold separator line
    canvas.setStrokeColor(colors.HexColor("#FFD700"))
    canvas.setLineWidth(2)
    canvas.line(0, h - header_height, w, h - header_height)

    # Logo on the left
    if os.path.exists(pdf_config.LOGO_PATH):
        try:
            iw, ih = 40 * mm, 22 * mm
            x = 12 * mm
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
        except Exception:
            pass

    # Company name centered
    canvas.setFillColor(colors.white)
    canvas.setFont(
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold",
        13,
    )
    company_name = reshaper("شركة مصاعد جود للمقاولات")
    canvas.drawCentredString(w / 2, h - 11 * mm, company_name)

    # Tagline
    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        9,
    )
    tagline = reshaper("تميز في التصنيع والتركيب والصيانة")
    canvas.drawCentredString(w / 2, h - 17 * mm, tagline)

    # Report title below header bar
    canvas.setFillColor(pdf_config.PRIMARY)
    canvas.setFont(
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold",
        16,
    )
    title = reshaper("تقرير الزيارات")
    canvas.drawCentredString(w / 2, h - header_height - 10 * mm, title)

    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        12,
    )
    subtitle = "Schedule Visits Report"
    canvas.drawCentredString(w / 2, h - header_height - 16 * mm, subtitle)

    canvas.restoreState()


def draw_report_footer(canvas: Canvas, doc):
    """Draw footer with emergency numbers and branch info."""
    from apps.core.pdf_config import pdf_config, reshaper

    w, _h = doc.pagesize
    footer_height = 18 * mm

    canvas.saveState()

    # Top separator line
    canvas.setFillColor(pdf_config.PRIMARY)
    canvas.rect(0, footer_height - 2, w, 1, fill=1, stroke=0)

    # Emergency numbers in red rounded box
    emergency_text = reshaper("رقم الطوارئ: 05XXXXXXXX / 05XXXXXXXX .Emergency No ")

    bold_font = (
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold"
    )
    regular_font = (
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica"
    )

    canvas.setFont(bold_font, 10)
    text_width = canvas.stringWidth(emergency_text, bold_font, 10)

    rect_x = (w - text_width) / 2 - 8
    rect_y = footer_height - 6 * mm
    rect_width = text_width + 16
    rect_height = 4 * mm

    canvas.setFillColor(colors.red)
    canvas.roundRect(rect_x, rect_y, rect_width, rect_height, 3, fill=1, stroke=1)

    canvas.setFillColor(colors.white)
    canvas.drawCentredString(w / 2, footer_height - 5 * mm, emergency_text)

    # Branch info
    canvas.setFillColor(pdf_config.SECONDARY)
    canvas.setFont(regular_font, 9)
    branches = reshaper(
        "السعودية | الفرع الأول: 05XXXXXXXX / الفرع الثاني: 05XXXXXXXX / الفرع الثالث: 05XXXXXXXX / الفرع الرابع: 05XXXXXXXX"
    )
    canvas.drawCentredString(w / 2, footer_height - 10 * mm, branches)

    # Bottom info
    canvas.setFont(regular_font, 8)
    bottom_info = "P.O Box XXXXX - C.R XXXXXXXXXX | VAT: XXXXXXXXXXXXXXX | www.example.com | Unified No.: XXXXXXXXX"
    canvas.drawCentredString(w / 2, footer_height - 14 * mm, bottom_info)

    canvas.restoreState()


def create_client_info_table(styles, report_data):
    """Create client information table at the top of the report."""
    from apps.core.pdf_config import pdf_config, reshaper, sh_multiline

    data = [
        [
            Paragraph(
                report_data["start_date"] + "  -  " + report_data["end_date"],
                styles["field-value-center-v2"],
            ),
            Paragraph(reshaper("فترة العقد:"), styles["field-label-ar-v2"]),
            Paragraph(
                sh_multiline(report_data["client_name"], 70),
                styles["field-value-center-v2"],
            ),
            Paragraph(reshaper("اسم العميل:"), styles["field-label-ar-v2"]),
        ],
        [
            Paragraph(report_data["client_phone"], styles["field-value-center-v2"]),
            Paragraph(reshaper("رقم الهاتف:"), styles["field-label-ar-v2"]),
            Paragraph(report_data["subscription_no"], styles["field-value-center-v2"]),
            Paragraph(reshaper("رقم الاشتراك:"), styles["field-label-ar-v2"]),
        ],
        [
            Paragraph(
                sh_multiline(report_data["city"], 60),
                styles["field-value-center-v2"],
            ),
            Paragraph(reshaper("المدينة:"), styles["field-label-ar-v2"]),
            Paragraph(
                sh_multiline(report_data["region"], 70),
                styles["field-value-center-v2"],
            ),
            Paragraph(reshaper("المنطقة:"), styles["field-label-ar-v2"]),
        ],
    ]

    col_widths = [55 * mm, 30 * mm, 60 * mm, 30 * mm]
    info_table = Table(data, colWidths=col_widths, rowHeights=[9 * mm, 9 * mm, 9 * mm])

    info_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (1, 0), (1, -1), pdf_config.LIGHT_BG),
                ("BACKGROUND", (3, 0), (3, -1), pdf_config.LIGHT_BG),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )

    return info_table


def create_summary_table(styles, report_data):
    """Create a small summary row showing total/completed/remaining visits."""
    from apps.core.pdf_config import pdf_config, reshaper

    total = report_data["total_visits"]
    completed = report_data["completed_count"]
    remaining = total - completed

    data = [
        [
            Paragraph(str(remaining), styles["field-value-center-v2"]),
            Paragraph(reshaper("المتبقية"), styles["field-label-ar-v2"]),
            Paragraph(str(completed), styles["field-value-center-v2"]),
            Paragraph(reshaper("المنفذة"), styles["field-label-ar-v2"]),
            Paragraph(str(total), styles["field-value-center-v2"]),
            Paragraph(reshaper("إجمالي الزيارات"), styles["field-label-ar-v2"]),
        ]
    ]

    col_widths = [22 * mm, 25 * mm, 22 * mm, 25 * mm, 22 * mm, 32 * mm]
    summary_table = Table(data, colWidths=col_widths, rowHeights=[8 * mm])

    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (1, 0), (1, 0), pdf_config.LIGHT_BG),
                ("BACKGROUND", (3, 0), (3, 0), pdf_config.LIGHT_BG),
                ("BACKGROUND", (5, 0), (5, 0), pdf_config.LIGHT_BG),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )

    return summary_table


def create_visits_table(styles, report_data):
    """Create the main visits table with status indicators."""
    from apps.core.pdf_config import pdf_config, reshaper, sh_multiline

    # Table header (RTL order: right-to-left columns)
    header_row = [
        Paragraph(reshaper("الفني"), styles["table-header-v2"]),
        Paragraph(reshaper("تاريخ التنفيذ"), styles["table-header-v2"]),
        Paragraph(reshaper("الحالة"), styles["table-header-v2"]),
        Paragraph(reshaper("تاريخ الزيارة"), styles["table-header-v2"]),
        Paragraph(reshaper("رقم الزيارة"), styles["table-header-v2"]),
        Paragraph("#", styles["table-header-v2"]),
    ]

    table_data = [header_row]

    for idx, visit in enumerate(report_data["visits"], 1):
        if visit["is_completed"]:
            status_text = reshaper("منفذة")
            status_color = colors.HexColor("#27AE60")
        elif visit["is_overdue"]:
            status_text = reshaper("متأخرة")
            status_color = colors.HexColor("#E67E22")
        else:
            status_text = reshaper("غير منفذة")
            status_color = colors.HexColor("#95A5A6")

        status_para = Paragraph(
            f'<font color="{status_color.hexval()}">{status_text}</font>',
            styles["field-value-center-v2"],
        )

        row = [
            Paragraph(
                sh_multiline(visit["technician_name"], 35),
                styles["field-value-center-v2"],
            ),
            Paragraph(visit["completion_date"], styles["field-value-center-v2"]),
            status_para,
            Paragraph(visit["visit_date"], styles["field-value-center-v2"]),
            Paragraph(str(visit["visit_number"]), styles["field-value-center-v2"]),
            Paragraph(str(idx), styles["field-value-center-v2"]),
        ]
        table_data.append(row)

    col_widths = [35 * mm, 30 * mm, 25 * mm, 30 * mm, 25 * mm, 12 * mm]

    visits_table = Table(
        table_data,
        colWidths=col_widths,
        rowHeights=[10 * mm] + [9 * mm] * len(report_data["visits"]),
        repeatRows=1,  # Repeat header on each page
    )

    visits_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), pdf_config.PRIMARY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, pdf_config.LIGHT_BG],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )

    return visits_table


def build_schedule_visits_report(maintenance_contract, schedule_visits):
    """
    Build the complete PDF report for schedule visits.
    Uses a two-pass approach to draw footer only on the last page.
    """
    from apps.core.pdf_config import make_styles, pdf_config

    report_data = load_report_data(maintenance_contract, schedule_visits)

    pdfmetrics.registerFont(TTFont(pdf_config.FONT_NAME, pdf_config.FONT_FILE))
    pdfmetrics.registerFont(
        TTFont(pdf_config.BOLD_FONT_NAME, pdf_config.BOLD_FONT_FILE)
    )

    styles = make_styles((pdf_config.FONT_NAME, pdf_config.BOLD_FONT_NAME))

    # A4 page size
    w = pdf_config.PAGE_WIDTH
    h = pdf_config.PAGE_HEIGHT
    top_margin = 48 * mm  # Space for header + report title
    footer_margin = 22 * mm  # Space reserved for footer
    side_margin = 15 * mm

    # --- Pass 1: count total pages ---
    pass1_buffer = BytesIO()
    page_counter = [0]

    def count_pages(canvas, doc):
        draw_report_header(canvas, doc, report_data)
        page_counter[0] = doc.page

    pass1_frame = Frame(
        side_margin,
        footer_margin,
        w - 2 * side_margin,
        h - top_margin - footer_margin,
        leftPadding=5,
        rightPadding=5,
        topPadding=5,
        bottomPadding=5,
    )
    pass1_doc = BaseDocTemplate(
        pass1_buffer,
        pagesize=(w, h),
        rightMargin=side_margin,
        leftMargin=side_margin,
        topMargin=top_margin,
        bottomMargin=footer_margin,
    )
    pass1_doc.addPageTemplates(
        [PageTemplate(id="Count", frames=[pass1_frame], onPage=count_pages)]
    )
    pass1_doc.build(_build_story(styles, report_data))
    total_pages = page_counter[0]
    pass1_buffer.close()

    # --- Pass 2: build final PDF with footer on last page only ---
    buffer = BytesIO()

    def on_page(canvas, doc):
        draw_report_header(canvas, doc, report_data)
        if doc.page == total_pages:
            draw_report_footer(canvas, doc)

    frame = Frame(
        side_margin,
        footer_margin,
        w - 2 * side_margin,
        h - top_margin - footer_margin,
        leftPadding=5,
        rightPadding=5,
        topPadding=5,
        bottomPadding=5,
    )
    doc = BaseDocTemplate(
        buffer,
        pagesize=(w, h),
        rightMargin=side_margin,
        leftMargin=side_margin,
        topMargin=top_margin,
        bottomMargin=footer_margin,
        title="تقرير الزيارات",
        author="شركة مصاعد جود",
    )
    doc.addPageTemplates([PageTemplate(id="Normal", frames=[frame], onPage=on_page)])
    doc.build(_build_story(styles, report_data))

    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes


def _build_story(styles, report_data):
    """Build the flowable story (content) for the PDF."""
    elements = []

    elements.append(create_client_info_table(styles, report_data))
    elements.append(Spacer(1, 3 * mm))

    elements.append(create_summary_table(styles, report_data))
    elements.append(Spacer(1, 5 * mm))

    elements.append(create_visits_table(styles, report_data))

    return elements
