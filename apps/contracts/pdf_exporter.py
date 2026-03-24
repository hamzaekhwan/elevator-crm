"""
Four-Page Contract PDF Exporter for Jood Elevators
===================================================
UPDATED:
- TABLE_WIDTH: 190mm throughout
- All content tables: unified FORM_BG + SECONDARY border (same as موضوع العقد)
- أولاً / ثانياً / ... = small PRIMARY-colored badge sitting directly above
  the content table, right-aligned — matching old PDF visual style
- Numbering: ثالثاً + رابعاً (p3) → خامساً + سادساً + سابعاً (p4), no duplicates
"""

import os
from io import BytesIO

from hijri_converter import convert
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from apps.core.four_page_contract_config import (
    FourPageContractConfig,
    format_currency,
    four_page_config,
    make_styles,
    reshaper,
    sh_multiline,
)


# =============================================================================
# SECTION LABEL HELPER
# Two rectangles side-by-side on the RIGHT, transparent fill on the left:
#
#   [فراغ شفاف          ] [ ثالثاً ] [ الصيانة المجانية ]
#
# Then the content table immediately below (full width).
# =============================================================================


def make_section_label(
    number: str, title: str, styles, config: FourPageContractConfig
) -> Table:
    """
    Two compact rectangles RIGHT-aligned above the content table.
    col order: [transparent fill] [PRIMARY title] [GREY number]
    Last column = rightmost on page.
    """
    from reportlab.lib.styles import ParagraphStyle as _PS
    from reportlab.lib.enums import TA_CENTER as _TAC

    GREY = colors.HexColor("#8C8888")

    NUM_W = 26 * mm
    ROW_H = 9 * mm

    ns = _PS(
        "_sn",
        fontName=config.BOLD_FONT_NAME,
        fontSize=13,
        leading=16,
        alignment=_TAC,
        textColor=colors.white,
    )
    ts = _PS(
        "_st",
        fontName=config.BOLD_FONT_NAME,
        fontSize=12,
        leading=15,
        alignment=_TAC,
        textColor=colors.white,
    )

    if title:
        # Two badges: [PRIMARY: title] [GREY: number] — right-aligned together
        TITLE_W = max(42 * mm, min(len(title) * 4.5 * mm + 12 * mm, 115 * mm))
        inner = Table(
            [[Paragraph(reshaper(title), ts), "", Paragraph(reshaper(number), ns)]],
            colWidths=[TITLE_W, 3 * mm, NUM_W],
            rowHeights=[ROW_H],
        )
        inner.setStyle(
            TableStyle(
                [
                    # العنوان — col0
                    ("BACKGROUND", (0, 0), (0, 0), config.PRIMARY),
                    ("ALIGN", (0, 0), (0, 0), "CENTER"),
                    ("VALIGN", (0, 0), (0, 0), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (0, 0), 2),
                    ("BOTTOMPADDING", (0, 0), (0, 0), 2),
                    ("LEFTPADDING", (0, 0), (0, 0), 8),
                    ("RIGHTPADDING", (0, 0), (0, 0), 8),
                    # فراغ — col1
                    ("BACKGROUND", (1, 0), (1, 0), colors.white),
                    ("LEFTPADDING", (1, 0), (1, 0), 0),
                    ("RIGHTPADDING", (1, 0), (1, 0), 0),
                    # الرقم — col2
                    ("BACKGROUND", (2, 0), (2, 0), GREY),
                    ("ALIGN", (2, 0), (2, 0), "CENTER"),
                    ("VALIGN", (2, 0), (2, 0), "MIDDLE"),
                    ("TOPPADDING", (2, 0), (2, 0), 2),
                    ("BOTTOMPADDING", (2, 0), (2, 0), 2),
                    ("LEFTPADDING", (2, 0), (2, 0), 6),
                    ("RIGHTPADDING", (2, 0), (2, 0), 6),
                ]
            )
        )
    else:
        # Number only badge
        inner = Table(
            [[Paragraph(reshaper(number), ns)]],
            colWidths=[NUM_W],
            rowHeights=[ROW_H],
        )
        inner.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, 0), GREY),
                    ("ALIGN", (0, 0), (0, 0), "CENTER"),
                    ("VALIGN", (0, 0), (0, 0), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (0, 0), 2),
                    ("BOTTOMPADDING", (0, 0), (0, 0), 2),
                    ("LEFTPADDING", (0, 0), (0, 0), 6),
                    ("RIGHTPADDING", (0, 0), (0, 0), 6),
                ]
            )
        )
    inner.hAlign = "RIGHT"
    return inner


def unified_content_style(config: FourPageContractConfig) -> list:
    """Unified TableStyle matching موضوع العقد: FORM_BG + SECONDARY border."""
    return [
        ("BACKGROUND", (0, 0), (-1, -1), config.FORM_BG),
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, config.LIGHT_GREY),
        ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
        ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
        ("LEFTPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
        ("RIGHTPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
    ]


def add_section(
    elements,
    number,
    title,
    content_rows,
    col_widths,
    config,
    styles,
    extra_cmds=None,
    spacer_after=True,
):
    """
    Append: [number badge right-aligned] + [tiny gap] + [content table] + optional spacer.
    """
    elements.append(make_section_label(number, title, styles, config))
    elements.append(Spacer(1, 1.5 * mm))  # small gap between badge and table

    tbl = Table(content_rows, colWidths=col_widths)
    cmds = unified_content_style(config)
    if extra_cmds:
        cmds += extra_cmds
    tbl.setStyle(TableStyle(cmds))
    elements.append(tbl)

    if spacer_after:
        elements.append(Spacer(1, config.SPACER_SMALL))


def _list_rows(terms: list, col_w_mm: int, styles) -> list:
    """Build 2-col bullet list rows: [text, bullet]."""
    return [
        [
            Paragraph(sh_multiline(t, col_w_mm), styles["body-text"]),
            Paragraph(reshaper("•"), styles["important-text"]),
        ]
        for t in terms
    ]


# =============================================================================
# HEADER & FOOTER
# =============================================================================


def draw_header(canvas: Canvas, doc, page_num: int, config: FourPageContractConfig):
    contract = getattr(doc, "contract", None)
    w, h = config.page_size
    hh = config.HEADER_HEIGHT

    canvas.saveState()

    canvas.setFillColor(config.PRIMARY)
    canvas.rect(0, h - hh, w, hh, fill=1, stroke=0)

    canvas.setStrokeColor(config.GOLD_LINE)
    canvas.setLineWidth(2)
    canvas.line(0, h - hh, w, h - hh)

    logo_path = str(config.LOGO_PATH)
    if os.path.exists(logo_path):
        try:
            iw, ih = 45 * mm, 20 * mm
            canvas.drawImage(
                logo_path,
                15 * mm,
                h - hh + (hh - ih) / 2,
                iw,
                ih,
                preserveAspectRatio=True,
                mask="auto",
            )
        except Exception:
            pass

    canvas.setFillColor(colors.white)
    font_bold = (
        config.BOLD_FONT_NAME
        if config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold"
    )
    font_reg = (
        config.FONT_NAME
        if config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica"
    )

    canvas.setFont(font_bold, 14)
    canvas.drawCentredString(w / 2, h - 12 * mm, reshaper("شركة مصاعد جود للمقاولات"))
    canvas.setFont(font_reg, 10)
    canvas.drawCentredString(
        w / 2, h - 18 * mm, reshaper("تميز في التصنيع والتركيب والصيانة")
    )

    canvas.setFont(font_reg, 9)
    if contract is not None:
        canvas.drawRightString(
            w - 15 * mm, h - 8 * mm, reshaper(f"رقم العقد: {contract.contract_number}")
        )
        canvas.drawRightString(w - 15 * mm, h - 14.5 * mm, str(contract.creating_date))
    canvas.drawRightString(w - 15 * mm, h - 21 * mm, reshaper(f"صفحة {page_num}"))
    canvas.restoreState()


def draw_footer(canvas: Canvas, doc, config: FourPageContractConfig):
    w, h = config.page_size
    fh = config.FOOTER_HEIGHT

    canvas.saveState()
    canvas.setFillColor(config.FOOTER_BG)
    canvas.rect(0, 0, w, fh, fill=1, stroke=0)

    canvas.setFillColor(colors.white)
    font_reg = (
        config.FONT_NAME
        if config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica"
    )
    font_bold = (
        config.BOLD_FONT_NAME
        if config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold"
    )

    canvas.setFont(font_reg, 8)
    canvas.drawCentredString(
        w / 2,
        fh - 6 * mm,
        reshaper(
            "السعودية | الفرع الأول: 05XXXXXXXX / الفرع الثاني: 05XXXXXXXX "
            "/ الفرع الثالث: 05XXXXXXXX / الفرع الرابع: 05XXXXXXXX"
        ),
    )
    canvas.setFont("Helvetica", 7)
    canvas.drawCentredString(
        w / 2,
        fh - 11 * mm,
        "K.S.A | Branch 1: 05XXXXXXXX / Branch 2: 05XXXXXXXX "
        "/ Branch 3: 05XXXXXXXX / Branch 4: 05XXXXXXXX",
    )
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(w / 2 - 80 * mm, fh - 16 * mm, "Unified No.")
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawCentredString(w / 2 - 30 * mm, fh - 16 * mm, "9200 084 19")
    canvas.setFont(font_bold, 9)
    canvas.drawString(w / 2 + 10 * mm, fh - 16 * mm, reshaper("الرقم الموحد"))
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(w / 2 + 40 * mm, fh - 16 * mm, "www.example.com")
    canvas.restoreState()


# =============================================================================
# PAGE 1 — Contract Title + Both Parties
# =============================================================================


def create_page_1(styles, contract, config: FourPageContractConfig):
    el = []
    el.append(Spacer(1, config.SPACER_TINY))

    # Title
    title_tbl = Table(
        [
            [
                Paragraph(
                    reshaper("عقد توريد وتركيب وتشغيل مصعد ركاب"),
                    styles["contract-title"],
                )
            ]
        ],
        colWidths=[config.TABLE_WIDTH],
    )
    title_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), config.LIGHT_BG),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
                ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
                ("LINEABOVE", (0, 0), (-1, 0), 3, config.PRIMARY),
                ("LINEBELOW", (0, -1), (-1, -1), 3, config.PRIMARY),
            ]
        )
    )
    el.append(title_tbl)
    el.append(Spacer(1, config.SPACER_TINY))

    # Agreement date
    cd = contract.creating_date
    hijri = convert.Gregorian(cd.year, cd.month, cd.day).to_hijri().dmyformat()
    agr_text = (
        f"تم بعون الله في يوم {cd.strftime('%Y/%m/%d')} "
        f"الموافق ({hijri}) الاتفاق بين كل من:"
    )
    agr_tbl = Table(
        [[Paragraph(sh_multiline(agr_text, 220), styles["important-text"])]],
        colWidths=[config.TABLE_WIDTH],
    )
    agr_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), config.FORM_BG),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
                ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_XLARGE),
                ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_XLARGE),
            ]
        )
    )
    el.append(agr_tbl)
    el.append(Spacer(1, config.SPACER_TINY))

    def party_header(label):
        t = Table(
            [[Paragraph(reshaper(label), styles["section-header"])]],
            colWidths=[config.TABLE_WIDTH],
        )
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), config.PRIMARY),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_MEDIUM),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_MEDIUM),
                ]
            )
        )
        return t

    def party_table(fields, party_dict):
        data = [
            [
                Paragraph(reshaper(party_dict.get(k, "")), styles["body-text"]),
                Paragraph(reshaper(lbl), styles["important-text-small"]),
            ]
            for k, lbl in fields
        ]
        t = Table(
            data, colWidths=[config.PARTY_TABLE_VALUE_COL, config.PARTY_TABLE_LABEL_COL]
        )
        t.setStyle(
            TableStyle(
                [
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, config.LIGHT_GREY),
                    ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
                    (
                        "ROWBACKGROUNDS",
                        (0, 0),
                        (-1, -1),
                        [colors.white, config.FORM_BG],
                    ),
                    ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_NORMAL),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_NORMAL),
                ]
            )
        )
        return t

    fields_1 = [
        ("company_name", "اسم الشركة بالسجل التجاري"),
        ("commerical_registration_number", "رقم السجل التجاري"),
        ("tax_number", "الرقم الضريبي"),
        ("telephone", "رقم الهاتف"),
        ("phone_number", "رقم الجوال"),
        ("email", "البريد الإلكتروني"),
        ("address", "عنوان الشركة"),
        ("building_number", "رقم المبنى / الوحدة"),
        ("postal_code", "الرمز البريدي / الرقم الإضافي"),
    ]
    fields_2 = [
        ("company_name", "اسم الشركة بالسجل التجاري / اسم المالك"),
        ("commerical_registration_number", "رقم السجل التجاري / رقم الهوية الشخصية"),
        ("tax_number", "الرقم الضريبي"),
        ("telephone", "رقم الهاتف"),
        ("phone_number", "رقم الجوال"),
        ("email", "البريد الإلكتروني"),
        ("address", "عنوان المبنى / الشركة"),
        ("building_number", "رقم المبنى / الوحدة"),
        ("postal_code", "الرمز البريدي / الرقم الإضافي"),
    ]

    el.append(party_header("الطرف الأول"))
    el.append(party_table(fields_1, contract.first_party))
    el.append(Spacer(1, config.SPACER_TINY))
    el.append(party_header("الطرف الثاني"))
    el.append(party_table(fields_2, contract.second_party))
    return el


# =============================================================================
# PAGE 2 — Contract Subject + أولاً + ثانياً + Payment + Banks
# =============================================================================


def create_page_2(styles, contract, config: FourPageContractConfig):
    el = []
    el.append(Spacer(1, config.SPACER_PAGE2_TOP))

    # موضوع العقد header
    subj_hdr = Table(
        [[Paragraph(reshaper("موضوع العقد"), styles["section-header"])]],
        colWidths=[config.TABLE_WIDTH],
    )
    subj_hdr.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
                ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
            ]
        )
    )
    el.append(subj_hdr)

    def _form_table(rows):
        t = Table(rows, colWidths=[config.TABLE_WIDTH])
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), config.FORM_BG),
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
                    ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
                    ("LEFTPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
                    ("RIGHTPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
                ]
            )
        )
        return t

    subj_rows = (
        [
            [Paragraph(sh_multiline(item, 230), styles["body-text"])]
            for item in contract.contract_subject
        ]
        if contract.contract_subject
        else [[Paragraph(sh_multiline("لا يوجد موضوع محدد", 230), styles["body-text"])]]
    )
    el.append(_form_table(subj_rows))

    desc = (
        f"وما جاء فيه من مواصفات ومقاييس وبدفع ثمن العقد البالغ "
        f"{format_currency(contract.contract_value)} على توريد المصعد وموضوع هذا العقد "
        f"بحسب العرض المقدم والسعر والدفعات الموضحة وفق الشروط التالية:"
    )
    el.append(_form_table([[Paragraph(sh_multiline(desc, 230), styles["body-text"])]]))
    el.append(Spacer(1, config.SPACER_TINY))

    # أولاً & ثانياً
    terms = getattr(contract, "contract_terms", [])
    add_section(
        el,
        "أولاً",
        "",
        [
            [
                Paragraph(
                    sh_multiline(terms[0] if terms else "", 230),
                    styles["important-text"],
                )
            ]
        ],
        [config.TABLE_WIDTH],
        config,
        styles,
        extra_cmds=[("ALIGN", (0, 0), (-1, -1), "CENTER")],
    )
    add_section(
        el,
        "ثانياً",
        "",
        [
            [
                Paragraph(
                    sh_multiline(terms[1] if len(terms) > 1 else "", 230),
                    styles["important-text"],
                )
            ]
        ],
        [config.TABLE_WIDTH],
        config,
        styles,
        extra_cmds=[("ALIGN", (0, 0), (-1, -1), "CENTER")],
    )

    # Payment table
    el.append(Paragraph(reshaper("طريقة الدفعات:"), styles["important-text"]))

    try:
        base_price = float(contract.contract_value) if contract.contract_value else 0
    except (ValueError, TypeError):
        base_price = 0

    pay_data = [
        [
            Paragraph(reshaper("المبلغ (ر.س)"), styles["table-header"]),
            Paragraph(reshaper("النسبة"), styles["table-header"]),
            Paragraph(reshaper("الوصف"), styles["table-header"]),
        ]
    ]
    for term in contract.payment_strategy:
        try:
            pct = float(str(term.get("percentage", 0)).replace("%", "").strip())
        except (ValueError, TypeError):
            pct = 0
        amount = base_price * pct / 100
        pct_str = f"{int(pct)}%" if pct == int(pct) else f"{pct}%"
        pay_data.append(
            [
                Paragraph(reshaper(format_currency(amount)), styles["body-text"]),
                Paragraph(reshaper(pct_str), styles["body-text"]),
                Paragraph(
                    sh_multiline(term.get("description", ""), 135), styles["body-text"]
                ),
            ]
        )

    pay_tbl = Table(
        pay_data,
        colWidths=[
            config.PAYMENT_TABLE_AMOUNT_COL,
            config.PAYMENT_TABLE_PERCENTAGE_COL,
            config.PAYMENT_TABLE_DESC_COL,
        ],
    )
    pay_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), config.PRIMARY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, config.FORM_BG]),
                ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_MEDIUM),
                ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_MEDIUM),
            ]
        )
    )
    el.append(pay_tbl)
    el.append(Spacer(1, config.SPACER_SMALL))

    # Bank accounts
    el.append(
        Paragraph(reshaper("أرقام حسابات الشركة في البنوك:"), styles["important-text"])
    )
    bank_data = [
        [
            Paragraph(reshaper(acc.get("second_number", "")), styles["body-text"]),
            Paragraph(reshaper(acc.get("first_number", "")), styles["body-text"]),
            Paragraph(reshaper(acc.get("bank_name", "")), styles["important-text"]),
        ]
        for acc in contract.bank_accounts
    ]
    if bank_data:
        bank_tbl = Table(
            bank_data,
            colWidths=[
                config.BANK_TABLE_IBAN_COL,
                config.BANK_TABLE_ACCOUNT_COL,
                config.BANK_TABLE_NAME_COL,
            ],
        )
        bank_tbl.setStyle(
            TableStyle(
                [
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, config.LIGHT_GREY),
                    ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
                    (
                        "ROWBACKGROUNDS",
                        (0, 0),
                        (-1, -1),
                        [colors.white, config.FORM_BG],
                    ),
                    ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_NORMAL),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_NORMAL),
                ]
            )
        )
        el.append(bank_tbl)
    return el


# =============================================================================
# PAGE 3 — ثالثاً (Maintenance + Warranty) + رابعاً (ملكية المصعد)
# =============================================================================


def create_page_3(styles, contract, config: FourPageContractConfig):
    el = []

    # ثالثاً — الصيانة المجانية
    default_maint = [
        "تقدم الشركة خدمات الصيانة الدورية المجانية لجميع أجزاء المصعد شاملة قطع الغيار لمدة سنتين تبدأ من تاريخ استلام العميل للمصعد.",
        "يتم تسليم المصعد إلى المالك عن طريق خطاب استلام خطي من الشركة عند الانتهاء من كافة الأعمال مع شهادة الضمان ومفاتيح الأمان.",
        "في حال عدم استلام العميل للمصعد خلال مدة أقصاها 30 يوم من تاريخ إخطار العميل سواء بالاتصال أو عن طريق رسالة نصية للهاتف المدون بالعقد تعتبر المدة التي تليها من ضمن مدة الصيانة المجانية ويعتبر المصعد قد سلم للعميل رسميًا.",
    ]
    maint_terms = getattr(contract, "free_maintenance", None) or default_maint

    add_section(
        el,
        "ثالثاً",
        "الصيانة المجانية",
        _list_rows(maint_terms, 175, styles),
        [config.LIST_TABLE_TEXT_COL, config.LIST_TABLE_BULLET_COL],
        config,
        styles,
        extra_cmds=[
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ALIGN", (1, 0), (1, -1), "CENTER"),
        ],
    )

    # الضمان (plain header, no section number)
    def _plain_header(label):
        t = Table(
            [[Paragraph(reshaper(label), styles["section-header"])]],
            colWidths=[config.TABLE_WIDTH],
        )
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), config.PRIMARY),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_MEDIUM),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_MEDIUM),
                ]
            )
        )
        return t

    el.append(_plain_header("الضمان"))
    warranty_intro_text = "تقدم الشركة ضمان لمدة عشر سنوات على المحرك ولوحة التحكم وفقا لشروط الضمان أدناه."
    w_intro = Table(
        [[Paragraph(sh_multiline(warranty_intro_text, 230), styles["body-text"])]],
        colWidths=[config.TABLE_WIDTH],
    )
    w_intro.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), config.FORM_BG),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
                ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_MEDIUM),
                ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_MEDIUM),
                ("LEFTPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
                ("RIGHTPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_LARGE),
            ]
        )
    )
    el.append(w_intro)
    el.append(Spacer(1, config.SPACER_SMALL))

    # شروط سريان الضمان
    el.append(_plain_header("شروط سريان الضمان"))
    default_warranty = [
        "أن يتم تجديد عقود الصيانة سنويا مع الطرف الأول بعد الضمان المجاني الموضح في ثالثاً.",
        "في حال تأخر الطرف الثاني بتجديد عقد الصيانة بعد انتهاء الضمان المجاني بمدة 30 يوم يسقط حقه في سريان الضمان.",
        "يبدأ الضمان من تاريخ انتهاء أعمال التركيب والتشغيل والتسليم النهائي بشرط سداد جميع الدفعات.",
        "لا تضمن الشركة الأضرار التي يسببها الغير سواء بشكل متعمد أو غير متعمد (المسروق والمكسور) والكوارث الطبيعية والحريق والهدم والناتجة عنها لا قدر الله أو في حال وصول الماء إلى المصعد.",
        "كما أن الشركة لا تضمن الأعطال الناتجة عن الإهمال أو سوء الاستخدام.",
        "لا يحق للعميل استدعاء شركة خارجية للقيام بأعمال الصيانة للمصعد وفي حال قيامه بذلك يسقط حقه بالضمان.",
    ]
    warranty_terms = getattr(contract, "warranty", None) or default_warranty

    w_tbl = Table(
        _list_rows(warranty_terms, 175, styles),
        colWidths=[config.LIST_TABLE_TEXT_COL, config.LIST_TABLE_BULLET_COL],
    )
    w_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), config.FORM_BG),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, config.LIGHT_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_NORMAL),
                ("BOTTOMPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_NORMAL),
                ("LEFTPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_NORMAL),
                ("RIGHTPADDING", (0, 0), (-1, -1), config.TABLE_PADDING_NORMAL),
            ]
        )
    )
    el.append(w_tbl)
    el.append(Spacer(1, config.SPACER_SMALL))

    # رابعاً — ملكية المصعد
    ownership_text = getattr(
        contract,
        "elevator_ownership",
        "يعتبر المصعد ملكاً لشركة مصاعد جود و لها حق التصرف فيه وبيعه ومنع تشغيله "
        "من قبل أي طرف حتى لو انتقلت ملكية المبنى لطرف آخر ما لم يتم تسديد قيمة "
        "المصعد كاملة حسب طريقة الدفعات",
    )
    add_section(
        el,
        "رابعاً",
        "ملكية المصعد",
        [[Paragraph(sh_multiline(ownership_text, 230), styles["note-text"])]],
        [config.TABLE_WIDTH],
        config,
        styles,
        extra_cmds=[("ALIGN", (0, 0), (-1, -1), "CENTER")],
        spacer_after=False,
    )
    return el


# =============================================================================
# PAGE 4 — خامساً + سادساً + سابعاً + Signatures
# =============================================================================


def create_page_4(styles, contract, config: FourPageContractConfig):
    el = []

    # خامساً — فترة التوريد
    default_period = [
        "120 يوماً عمل من تاريخ توقيع العقد واستلام البئر والاعتماد على ديكورات الأبواب والكابينة",
        "ولا تحتسب الإجازات الرسمية ويوم الجمعة ضمن المدة",
        "ولا تحتسب مدة التأخير الناتجة عن تأخر السداد أو أعمال التشطيب حول الأبواب أو تحبيس/صب الحفرة",
    ]
    period_terms = (
        getattr(contract, "supply_install_comm_period", None) or default_period
    )

    add_section(
        el,
        "خامساً",
        "فترة التوريد والتركيب والتشغيل للمصعد موضحة كما يلي :",
        _list_rows(period_terms, 165, styles),
        [config.LIST_TABLE_TEXT_COL, config.LIST_TABLE_BULLET_COL],
        config,
        styles,
        extra_cmds=[
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ALIGN", (1, 0), (1, -1), "CENTER"),
        ],
        spacer_after=False,
    )

    # شروط سريان المدة
    el.append(Paragraph(reshaper("شروط سريان المدّة:"), styles["important-text"]))

    default_validity = [
        "نظافة الحفرة مع وجود صبة نظافة",
        "اختيار ديكور الأبواب والكابينة",
        "سداد الدفعات في وقتها",
        "التكسيات حول الأبواب (رخام جبس خشب ...)",
        "تركيب قاطع كهربائي 60 أمبير مع توصيل كيبل 16ملم*4 خطوط ووصول التغذية الكهربائية من شركة الكهرباء",
    ]
    validity = getattr(contract, "validity_period", None) or default_validity

    cond_data = [
        [
            Paragraph(sh_multiline(c, 175), styles["body-text"]),
            Paragraph(reshaper(f"-{i}"), styles["important-text"]),
        ]
        for i, c in enumerate(validity, 1)
    ]
    cond_tbl = Table(
        cond_data,
        colWidths=[config.LIST_TABLE_TEXT_COL, config.LIST_TABLE_BULLET_COL],
    )
    cond_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), config.FORM_BG),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, config.LIGHT_GREY),
                ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, config.FORM_BG]),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    el.append(cond_tbl)

    note_tbl = Table(
        [
            [
                Paragraph(
                    reshaper(
                        "ملاحظة: أي تأخير بالشروط أعلاه يتم احتساب التأخير وتضاف على باقي المدة"
                    ),
                    styles["small-note"],
                )
            ]
        ],
        colWidths=[config.TABLE_WIDTH],
    )
    note_tbl.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("BACKGROUND", (0, 0), (-1, -1), config.FORM_BG),
                ("BOX", (0, 0), (-1, -1), 0.5, config.LIGHT_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    el.append(note_tbl)
    el.append(Spacer(1, config.SPACER_SMALL))

    # سادساً — فسخ العقد
    termination_text = "يحق للطرفين فسخ العقد قبل البدء بالعمل وعليه يترتب على الطرف الفاسخ للعقد تحمل قيمة (10 %) من قيمة العقد الاجمالي تدفع للطرف الاخر."

    add_section(
        el,
        "سادساً",
        "فسخ العقد",
        [[Paragraph(sh_multiline(termination_text, 180), styles["note-text"])]],
        [config.TABLE_WIDTH],
        config,
        styles,
        extra_cmds=[("ALIGN", (0, 0), (-1, -1), "CENTER")],
    )

    # سابعاً — تأخر السداد
    delay_text = "في حال تأخر الطرف الثاني بسداد الدفعات بحسب مراحل العمل الموضحة في بند طريقة الدفعات والاعمال المدنية المترتبة عليه فان أيام التأخير تضاف على فترة التوريد والتركيب.."
    add_section(
        el,
        "سابعاً",
        "تأخر السداد",
        [[Paragraph(sh_multiline(delay_text, 180), styles["note-text"])]],
        [config.TABLE_WIDTH],
        config,
        styles,
        extra_cmds=[("ALIGN", (0, 0), (-1, -1), "CENTER")],
    )

    # Signatures
    sig_data = [
        [
            Paragraph(reshaper("الطرف الثاني"), styles["section-header"]),
            Paragraph(reshaper("الطرف الأول"), styles["section-header"]),
        ],
        [
            Paragraph(
                reshaper(
                    contract.second_party.get(
                        "company_name", "________________________"
                    )
                ),
                styles["body-text"],
            ),
            Paragraph(reshaper("شركة مصاعد جود للمقاولات"), styles["body-text"]),
        ],
        [
            Paragraph(reshaper("التاريخ: _______________"), styles["body-text"]),
            Paragraph(reshaper("التاريخ: _______________"), styles["body-text"]),
        ],
    ]
    sig_tbl = Table(
        sig_data,
        colWidths=[110 * mm, 70 * mm],
        rowHeights=[9 * mm, 11 * mm, 13 * mm],
    )
    sig_tbl.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (0, 0), (-1, 0), config.PRIMARY),
                ("BACKGROUND", (0, 1), (-1, -1), config.FORM_BG),
                ("BOX", (0, 0), (-1, -1), 1, config.SECONDARY),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, config.LIGHT_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    el.append(sig_tbl)
    return el


# =============================================================================
# PAGE CALLBACK & BUILDER
# =============================================================================


def on_every_page(canvas: Canvas, doc, config: FourPageContractConfig):
    page_num = canvas.getPageNumber()
    draw_header(canvas, doc, page_num, config)
    if page_num >= 4:
        draw_footer(canvas, doc, config)


def build_contract(contract, output_path: str = None) -> bytes:
    """
    Build 4-page contract PDF.

    Args:
        contract:    Contract model instance
        output_path: Optional file path

    Returns:
        bytes: PDF content
    """
    config = four_page_config

    pdfmetrics.registerFont(TTFont(config.FONT_NAME, str(config.FONT_FILE)))
    pdfmetrics.registerFont(TTFont(config.BOLD_FONT_NAME, str(config.BOLD_FONT_FILE)))

    styles = make_styles((config.FONT_NAME, config.BOLD_FONT_NAME), config)

    buffer = BytesIO()
    w, h = config.page_size
    sm = config.SIDE_MARGIN
    tm = config.TOP_MARGIN
    bm = config.BOTTOM_MARGIN
    bmf = config.BOTTOM_MARGIN_FOOTER
    fp = config.FRAME_PADDING

    normal_frame = Frame(
        sm,
        bm,
        w - 2 * sm,
        h - tm - bm,
        leftPadding=fp,
        rightPadding=fp,
        topPadding=fp,
        bottomPadding=fp,
        showBoundary=0,
    )
    footer_frame = Frame(
        sm,
        bmf,
        w - 2 * sm,
        h - tm - bmf,
        leftPadding=fp,
        rightPadding=fp,
        topPadding=fp,
        bottomPadding=fp,
        showBoundary=0,
    )

    doc = BaseDocTemplate(
        buffer,
        pagesize=config.page_size,
        rightMargin=sm,
        leftMargin=sm,
        topMargin=tm,
        bottomMargin=bm,
        title="عقد توريد وتركيب مصعد ركاب",
        author="شركة مصاعد جود",
        subject="عقد مصعد كهربائي",
    )
    doc.contract = contract
    doc.config = config

    def page_cb(canvas, doc):
        on_every_page(canvas, doc, config)

    doc.addPageTemplates(
        [
            PageTemplate(id="Normal", frames=[normal_frame], onPage=page_cb),
            PageTemplate(id="Footer", frames=[footer_frame], onPage=page_cb),
        ]
    )

    story = []
    story.extend(create_page_1(styles, contract, config))
    story.append(PageBreak())
    story.extend(create_page_2(styles, contract, config))
    story.append(PageBreak())
    story.extend(create_page_3(styles, contract, config))
    story.append(PageBreak())
    story.extend(create_page_4(styles, contract, config))

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()

    if output_path:
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    return pdf_bytes
