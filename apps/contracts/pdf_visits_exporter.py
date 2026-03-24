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
    Image,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)


def load_visit_data(visit):
    from apps.contracts.models import MaintenanceVisitType

    mc = visit.maintenance_contract

    visit_number = None
    total_visits = None

    if visit.visit_type == MaintenanceVisitType.REGULAR:
        # عدد الزيارات الدورية المكتملة (إجمالي)
        completed_regular_visits = mc.schedule_visits.filter(
            completion_date__isnull=False
        ).count()

        visit_number = completed_regular_visits + 1
        total_visits = mc.schedule_visits.count()

    return {
        # client info
        "client_name_ar": visit.maintenance_contract.client_name,
        "client_address_ar": visit.maintenance_contract.address,
        "client_phone_number": str(visit.maintenance_contract.client_phone),
        "client_signature": visit.client_signature.path
        if visit.client_signature
        else None,
        # subscribe info
        "subscribe_no": visit.maintenance_contract.subscription.subscription_no,
        # maintenance user info
        "maintenance_user_name": visit.maintenance.full_name,
        # visit info
        "visit_date": visit.visit_date.strftime("%Y/%m/%d"),
        "visit_note": visit.note or "",
        "visit_replaced_parts": visit.replaced_parts or "",
        "visit_checklist": visit.items,
        # نوع الزيارة
        "visit_type": visit.visit_type,
        # ✅ رقم الزيارة (إجمالي)
        "visit_number": visit_number,
        "total_visits": total_visits,
    }


def load_footer_info():
    return {
        "emergency_no1": "05XXXXXXXX",
        "emergency_no2": "05XXXXXXXX",
    }


def draw_header(canvas: Canvas, doc, visit_data: dict = None):
    from apps.core.pdf_config import pdf_config, reshaper

    w, h = doc.pagesize
    header_height = 24 * mm

    canvas.saveState()

    canvas.setFillColor(pdf_config.PRIMARY)
    canvas.rect(0, h - header_height, w, header_height, fill=1, stroke=0)

    canvas.setStrokeColor(colors.HexColor("#FFD700"))
    canvas.setLineWidth(2)
    canvas.line(0, h - header_height, w, h - header_height)

    # ✅ رقم الزيارة في اليمين (فقط للدورية)
    if visit_data and visit_data.get("visit_number") and visit_data.get("total_visits"):
        canvas.setFillColor(colors.white)
        canvas.setFont(
            pdf_config.BOLD_FONT_NAME
            if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
            else "Helvetica-Bold",
            12,
        )
        # ✅ النص بالعربي
        visit_text = reshaper(
            f"الزيارة رقم {visit_data['total_visits']}/{visit_data['visit_number']}"
        )
        canvas.drawRightString(w - 15 * mm, h - 15 * mm, visit_text)

    # الشعار في اليسار
    if os.path.exists(pdf_config.LOGO_PATH):
        try:
            iw, ih = 45 * mm, 25 * mm
            x = 15 * mm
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
            print(f"خطأ في الشعار / Logo error: {e}")

    canvas.setFillColor(colors.white)
    canvas.setFont(
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold",
        12,
    )
    company_name = reshaper("شركة مصاعد جود للمقاولات")
    canvas.drawCentredString(w / 2, h - 10 * mm, company_name)

    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        9,
    )
    tagline = reshaper("تميز في التصنيع والتركيب والصيانة")
    canvas.drawCentredString(w / 2, h - 15 * mm, tagline)

    canvas.restoreState()


def draw_footer(canvas: Canvas, doc):
    from apps.core.pdf_config import pdf_config, reshaper

    w, h = doc.pagesize
    footer_height = 18 * mm

    canvas.saveState()

    canvas.setFillColor(pdf_config.PRIMARY)
    canvas.rect(0, footer_height - 2, w, 1, fill=1, stroke=0)

    footer_info = load_footer_info()
    emergency_text = reshaper(
        f"رقم الطوارئ: {footer_info['emergency_no1']} / {footer_info['emergency_no2']} .Emergency No "
    )

    canvas.setFont(
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold",
        11,
    )

    text_width = canvas.stringWidth(
        emergency_text,
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold",
        11,
    )

    rect_x = (w - text_width) / 2 - 8
    rect_y = footer_height - 6 * mm
    rect_width = text_width + 16
    rect_height = 4 * mm
    corner_radius = 3

    canvas.setFillColor(colors.red)
    canvas.setStrokeColor(colors.red)
    canvas.roundRect(
        rect_x, rect_y, rect_width, rect_height, corner_radius, fill=1, stroke=1
    )

    # كتابة النص باللون الأبيض
    canvas.setFillColor(colors.white)
    canvas.drawCentredString(w / 2, footer_height - 5 * mm, emergency_text)

    # معلومات الفروع / Branch info
    canvas.setFillColor(pdf_config.SECONDARY)
    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        11,
    )
    branches = reshaper(
        "السعودية | الفرع الأول: 05XXXXXXXX / الفرع الثاني: 05XXXXXXXX / الفرع الثالث: 05XXXXXXXX / الفرع الرابع: 05XXXXXXXX"
    )
    canvas.drawCentredString(w / 2, footer_height - 10 * mm, branches)

    # المعلومات السفلية / Bottom info
    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        9,
    )
    bottom_info = "P.O Box XXXXX - C.R XXXXXXXXXX | VAT: XXXXXXXXXXXXXXX | www.example.com | Unified No.: XXXXXXXXX"
    canvas.drawCentredString(w / 2, footer_height - 14 * mm, bottom_info)

    canvas.restoreState()


def create_client_table_info(styles, visit):
    from apps.core.pdf_config import pdf_config, reshaper, sh_multiline

    client_data = [
        [
            Paragraph("Name:", styles["field-label-en-v2"]),
            Paragraph(
                sh_multiline(visit["client_name_ar"], 90),
                styles["field-value-center-v2"],
            ),
            "",
            Paragraph(reshaper("الاسم:"), styles["field-label-ar-v2"]),
        ],
        [
            Paragraph("Address:", styles["field-label-en-v2"]),
            Paragraph(
                sh_multiline(visit["client_address_ar"], 90),
                styles["field-value-center-v2"],
            ),
            "",
            Paragraph(reshaper("العنوان:"), styles["field-label-ar-v2"]),
        ],
        [
            Paragraph("Subscribe No:", styles["field-label-en-v2"]),
            Paragraph(visit["subscribe_no"], styles["field-value-center-v2"]),
            "",
            Paragraph(reshaper("رقم الاشتراك:"), styles["field-label-ar-v2"]),
        ],
        [
            Paragraph("Client Mobile:", styles["field-label-en-v2"]),
            Paragraph(visit["client_phone_number"], styles["field-value-center-v2"]),
            "",
            Paragraph(reshaper("هاتف العميل:"), styles["field-label-ar-v2"]),
        ],
    ]

    info_table = Table(
        client_data,
        colWidths=[30 * mm, 77.5 * mm, 77.5 * mm, 30 * mm],
        rowHeights=[10 * mm, 10 * mm, 6 * mm, 6 * mm],
    )

    info_table.setStyle(
        TableStyle(
            [
                # دمج العمودين الثاني والثالث في جميع الأسطر
                ("SPAN", (1, 0), (2, 0)),
                ("SPAN", (1, 1), (2, 1)),
                ("SPAN", (1, 2), (2, 2)),
                ("SPAN", (1, 3), (2, 3)),
                # خلفية أعمدة التسميات
                ("BACKGROUND", (0, 0), (0, -1), pdf_config.LIGHT_BG),
                ("BACKGROUND", (3, 0), (3, -1), pdf_config.LIGHT_BG),
                # المحاذاة والوضع
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                # الحدود
                ("GRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                # الحشو
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )

    return info_table


def create_checklist_table(styles, visit: dict):
    """إنشاء جدول قائمة التحقق الرئيسي / Create main checklist table"""
    from apps.core.pdf_config import pdf_config, sh_multiline

    checklist_data = [
        [
            Paragraph("Executive of<br/>work", styles["table-header-v2"]),
            Paragraph("Observation", styles["table-header-v2"]),
            Paragraph("Items Activities", styles["table-header-v2"]),
        ]
    ]
    for item in visit["visit_checklist"]:
        combined_text = f"{item['arabic']}  {item['english']}"

        checklist_data.append(
            [
                "✓" if item["executed"] else "✗",
                Paragraph(
                    sh_multiline(item["observation"], 50), styles["observation-text"]
                ),
                Paragraph(
                    sh_multiline(combined_text, 110), styles["checklist-item-ar"]
                ),
            ]
        )

    checklist_table = Table(
        checklist_data,
        colWidths=[30 * mm, 50 * mm, 135 * mm],
        rowHeights=[12 * mm] + [13 * mm] * (len(checklist_data) - 1),
    )

    checklist_table.setStyle(
        TableStyle(
            [
                # رأس الجدول
                ("BACKGROUND", (0, 0), (-1, 0), pdf_config.PRIMARY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ALIGN", (0, 0), (-1, 0), "CENTER"),
                ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
                ("BOLD", (0, 0), (-1, 0), 1),
                # صفوف البيانات
                ("ALIGN", (0, 1), (0, -1), "CENTER"),
                ("ALIGN", (1, 1), (1, -1), "CENTER"),
                ("ALIGN", (2, 1), (2, -1), "RIGHT"),
                ("VALIGN", (0, 1), (-1, -1), "MIDDLE"),
                # تنسيق عمود التنفيذ
                ("TEXTCOLOR", (0, 1), (0, -1), pdf_config.SECONDARY),
                ("FONTSIZE", (0, 1), (0, -1), 12),
                ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                # الحدود
                ("GRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                # ألوان الصفوف المتناوبة
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, pdf_config.LIGHT_BG],
                ),
                # الحشو
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )

    return checklist_table


def create_additional_info_table(styles, visit: dict, is_regular: bool = True):
    from apps.core.pdf_config import pdf_config, reshaper, sh_multiline

    # تحديد الأحجام حسب نوع الزيارة
    if is_regular:
        # زيارة دورية - أحجام عادية
        note_row_height = 16 * mm
        parts_row_height = 13 * mm
    else:
        # زيارة أعطال - أحجام أكبر
        note_row_height = 45 * mm
        parts_row_height = 30 * mm

    additional_data = [
        [
            Paragraph(
                sh_multiline(visit["visit_note"], 180), styles["field-value-ar-v2"]
            ),
            Paragraph(reshaper("الملاحظات:"), styles["field-label-ar-v2"]),
        ],
        [
            Paragraph(
                sh_multiline(visit["visit_replaced_parts"], 180),
                styles["field-value-ar-v2"],
            ),
            Paragraph(reshaper("القطع التي تم تبديلها:"), styles["field-label-ar-v2"]),
        ],
    ]

    additional_table = Table(
        additional_data,
        colWidths=[175 * mm, 40 * mm],
        rowHeights=[note_row_height, parts_row_height],
    )

    additional_table.setStyle(
        TableStyle(
            [
                # الخلفية فقط لعمود التسميات (العمود 1)
                ("BACKGROUND", (1, 0), (1, 0), pdf_config.LIGHT_BG),  # صف الملاحظات
                ("BACKGROUND", (1, 1), (1, 1), pdf_config.LIGHT_BG),  # صف القطع
                # المحاذاة
                ("ALIGN", (0, 0), (0, -1), "RIGHT"),
                ("ALIGN", (1, 0), (1, -1), "CENTER"),
                # النص في الأعلى للقيم وفي المنتصف للتسميات
                ("VALIGN", (0, 0), (0, -1), "TOP"),
                ("VALIGN", (1, 0), (1, -1), "MIDDLE"),
                # الحدود
                ("GRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                # الحشو
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    return additional_table


def create_signatures_table(styles, visit: dict, is_regular: bool = True):
    """إنشاء جدول التوقيعات مع صورة توقيع العميل"""
    from apps.core.pdf_config import pdf_config, reshaper, sh_multiline

    # تحديد الأحجام حسب نوع الزيارة
    if is_regular:
        row_height = 15 * mm
        sig_width = 60 * mm
        sig_height = 10 * mm
    else:
        # زيارة أعطال - أحجام أكبر
        row_height = 25 * mm
        sig_width = 70 * mm
        sig_height = 15 * mm

    try:
        if visit["client_signature"] and os.path.exists(visit["client_signature"]):
            customer_signature = Image(
                visit["client_signature"], width=sig_width, height=sig_height
            )
        else:
            customer_signature = Paragraph(
                reshaper("___________________"), styles["field-value-ar-v2"]
            )
    except Exception as e:
        print(f"Failed to load signature image: {e}")
        customer_signature = Paragraph(
            reshaper("___________________"), styles["field-value-ar-v2"]
        )

    sig_data = [
        [
            Paragraph(
                sh_multiline(visit["maintenance_user_name"], 65),
                styles["field-value-ar-v2"],
            ),
            Paragraph(reshaper("اسم وتوقيع الفني:"), styles["field-label-ar-v2"]),
            customer_signature,
            Paragraph(reshaper("توقيع العميل:"), styles["field-label-ar-v2"]),
        ]
    ]

    sig_table = Table(
        sig_data,
        colWidths=[70 * mm, 35 * mm, 70 * mm, 35 * mm],
        rowHeights=[row_height],
    )

    sig_table.setStyle(
        TableStyle(
            [
                # الخلفية فقط لأعمدة التسميات (1 و 3)
                ("BACKGROUND", (1, 0), (1, 0), pdf_config.LIGHT_BG),
                ("BACKGROUND", (3, 0), (3, 0), pdf_config.LIGHT_BG),
                # المحاذاة
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                # الحدود
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                ("GRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                # الحشو
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    return sig_table


def create_maintenance_page(styles, visit):
    """إنشاء صفحة قائمة الصيانة الكاملة / Create the complete maintenance checklist page"""
    from apps.contracts.models import MaintenanceVisitType
    from apps.core.pdf_config import reshaper

    elements = []

    # تحديد العنوان حسب نوع الزيارة
    is_regular = visit["visit_type"] == MaintenanceVisitType.REGULAR

    if is_regular:
        title_ar = "قائمة كشف بالصيانة الدورية"
        title_en = "Periodic Maintenance Checklist"
    else:
        title_ar = "قائمة كشف بأعطال الصيانة"
        title_en = "Emergency Maintenance Checklist"

    # عناصر التاريخ والعنوان بالصف نفسه
    date_par = Paragraph(f"<b>{visit['visit_date']}</b>", styles["date-style"])
    title_par = Paragraph(reshaper(title_ar), styles["main-title"])
    subtitle_par = Paragraph(title_en, styles["subtitle"])

    title_table_data = [[date_par, title_par, ""]]

    title_table = Table(
        title_table_data, colWidths=["20%", "60%", "20%"], hAlign="LEFT"
    )
    title_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (0, 0), "LEFT"),
                ("ALIGN", (1, 0), (1, 0), "CENTER"),
                ("ALIGN", (2, 0), (2, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (0, 0), 37),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("BOX", (0, 0), (-1, -1), 0, colors.white),
            ]
        )
    )

    elements.append(title_table)
    elements.append(subtitle_par)
    elements.append(Spacer(1, 3 * mm))

    # معلومات العميل
    elements.append(create_client_table_info(styles, visit))
    elements.append(Spacer(1, 2 * mm))

    # جدول الفحص - فقط للزيارات الدورية
    if is_regular and visit["visit_checklist"]:
        elements.append(create_checklist_table(styles, visit))
        elements.append(Spacer(1, 2 * mm))

    # الملاحظات والقطع المستبدلة (تمرير is_regular لتحديد الحجم)
    elements.append(create_additional_info_table(styles, visit, is_regular))
    elements.append(Spacer(1, 2 * mm))

    # التوقيعات (تمرير is_regular لتحديد الحجم)
    elements.append(create_signatures_table(styles, visit, is_regular))

    return elements


def build_maintenance_visit_document(visit, output_path: str | None = None):
    from apps.contracts.models import MaintenanceVisitType
    from apps.core.pdf_config import make_styles, pdf_config

    visit_type = visit.visit_type
    visit_data = load_visit_data(visit)

    pdfmetrics.registerFont(TTFont(pdf_config.FONT_NAME, pdf_config.FONT_FILE))
    pdfmetrics.registerFont(
        TTFont(pdf_config.BOLD_FONT_NAME, pdf_config.BOLD_FONT_FILE)
    )

    styles = make_styles((pdf_config.FONT_NAME, pdf_config.BOLD_FONT_NAME))

    buffer = BytesIO()

    w = 270 * mm
    h = 366 * mm
    top_margin = 28 * mm
    bottom_margin = 22 * mm
    side_margin = 15 * mm

    normal_frame = Frame(
        side_margin,
        bottom_margin,
        w - 2 * side_margin,
        h - top_margin - bottom_margin,
        leftPadding=5,
        rightPadding=5,
        topPadding=5,
        bottomPadding=5,
        showBoundary=0,
    )

    if visit_type == MaintenanceVisitType.REGULAR:
        title_ar = "قائمة كشف بالصيانة الدورية"
        title_en = "Periodic Maintenance Checklist"
    else:
        title_ar = "قائمة كشف بأعطال الصيانة"
        title_en = "Emergency Maintenance Checklist"

    doc = BaseDocTemplate(
        buffer,
        pagesize=(w, h),
        rightMargin=side_margin,
        leftMargin=side_margin,
        topMargin=top_margin,
        bottomMargin=bottom_margin,
        title=title_ar,
        author="شركة مصاعد جود",
        subject=title_en,
    )

    # ✅ هذا الجزء المهم - تأكد أنه موجود!
    def on_every_page_with_data(canvas, doc):
        draw_header(canvas, doc, visit_data)  # ← تمرير visit_data
        draw_footer(canvas, doc)

    normal_template = PageTemplate(
        id="Normal",
        frames=[normal_frame],
        onPage=on_every_page_with_data,  # ← استخدام الـ callback الجديد
    )

    doc.addPageTemplates([normal_template])

    story = create_maintenance_page(styles, visit_data)
    doc.build(story)

    pdf_bytes = buffer.getvalue()
    if output_path:
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    buffer.close()
    return pdf_bytes
