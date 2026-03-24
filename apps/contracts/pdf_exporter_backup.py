import os
from io import BytesIO

from hijri_converter import convert
from icecream import ic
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

from apps.core.pdf_config import (
    format_currency,
    make_styles,
    pdf_config,
    reshaper,
    sh_multiline,
)


def draw_header(canvas: Canvas, doc, page_num: int):
    """
    Draw header. This function reads contract from doc.contract if available.
    """
    # Try to get contract from doc (set in build_contract)
    contract = getattr(doc, "contract", None)

    w, h = pdf_config.page_size
    header_height = 32 * mm

    canvas.saveState()

    canvas.setFillColor(pdf_config.PRIMARY)
    canvas.rect(0, h - header_height, w, header_height, fill=1, stroke=0)

    canvas.setStrokeColor(colors.HexColor("#FFD700"))
    canvas.setLineWidth(2)
    canvas.line(0, h - header_height, w, h - header_height)

    if os.path.exists(pdf_config.LOGO_PATH):
        try:
            iw, ih = 45 * mm, 20 * mm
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
            ic("Logo error:", e)

    canvas.setFillColor(colors.white)
    canvas.setFont(
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold",
        12,
    )
    canvas.drawCentredString(w / 2, h - 12 * mm, reshaper("شركة مصاعد جود للمقاولات"))
    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        10,
    )
    canvas.drawCentredString(
        w / 2, h - 18 * mm, reshaper("تميز في التصنيع والتركيب و الصيانة")
    )

    # contract-specific fields (safe-guarded if contract is None)
    if contract is not None:
        contract_number = reshaper(f"رقم العقد: {contract.contract_number}")
        canvas.drawRightString(w - 15 * mm, h - 8 * mm, contract_number)

        date_text = str(contract.creating_date)
        canvas.drawRightString(w - 15 * mm, h - 14.5 * mm, date_text)

    page_text = reshaper(f"صفحة {page_num}")
    canvas.drawRightString(w - 15 * mm, h - 21 * mm, page_text)

    canvas.restoreState()


def draw_footer(canvas: Canvas, doc):
    """Draw contract footer"""
    w, h = pdf_config.page_size
    footer_height = 20 * mm

    canvas.saveState()
    canvas.setFillColor(colors.HexColor("#8C8888"))
    canvas.rect(0, 0, w, footer_height, fill=1, stroke=0)

    # Company branches info
    canvas.setFillColor(colors.white)
    canvas.setFont(
        pdf_config.FONT_NAME
        if pdf_config.FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica",
        8,
    )
    line1 = reshaper(
        "السعودية | الفرع الأول: 05XXXXXXXX / الفرع الثاني: 05XXXXXXXX / الفرع الثالث: 05XXXXXXXX / الفرع الرابع: 05XXXXXXXX"
    )
    canvas.drawCentredString(w / 2, footer_height - 6 * mm, line1)

    canvas.setFont("Helvetica", 7)
    line2 = "K.S.A | Branch 1: 05XXXXXXXX / Branch 2: 05XXXXXXXX / Branch 3: 05XXXXXXXX / Branch 4: 05XXXXXXXX"
    canvas.drawCentredString(w / 2, footer_height - 11 * mm, line2)

    # Unified number and website
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(w / 2 - 80 * mm, footer_height - 16 * mm, "Unified No.")
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawCentredString(w / 2 - 30 * mm, footer_height - 16 * mm, "9200 084 19")
    canvas.setFont(
        pdf_config.BOLD_FONT_NAME
        if pdf_config.BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold",
        9,
    )
    arabic_unified = reshaper("الرقم الموحد")
    canvas.drawString(w / 2 + 10 * mm, footer_height - 16 * mm, arabic_unified)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(
        w / 2 + 40 * mm, footer_height - 16 * mm, "www.example.com"
    )

    canvas.restoreState()


def create_page_1(styles, contract):
    elements = []
    elements.append(Spacer(1, 10 * mm))

    title_table = Table(
        [
            [
                Paragraph(
                    reshaper("عقد توريد وتركيب وتشغيل مصعد ركاب"), styles["main-title"]
                ),
            ]
        ],
        colWidths=[190 * mm],
    )
    title_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.LIGHT_BG),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 15),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 15),
                ("LINEABOVE", (0, 0), (-1, 0), 3, pdf_config.PRIMARY),
                ("LINEBELOW", (0, -1), (-1, -1), 3, pdf_config.PRIMARY),
            ]
        )
    )
    elements.append(title_table)

    elements.append(Spacer(1, 8 * mm))
    contract_date = contract.creating_date
    hijri_date = (
        convert.Gregorian(contract_date.year, contract_date.month, contract_date.day)
        .to_hijri()
        .dmyformat()
    )

    agreement_text = f"تم بعون الله في اليوم {contract_date.strftime('%Y/%m/%d')} الموافق {hijri_date} تم الاتفاق بين كل من:"
    agreement_table = Table(
        [[Paragraph(reshaper(agreement_text), styles["important-text"])]],
        colWidths=[230 * mm],
    )
    agreement_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8F9FA")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.SECONDARY),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    elements.append(agreement_table)

    elements.append(Spacer(1, 6 * mm))

    first_party_info = [
        ("company_name", "اسم الشركة بالسجل التجاري"),
        ("commerical_registration_number", "رقم السجل التحاري"),
        ("tax_number", "الرقم الضريبي"),
        ("telephone", "رقم الهاتف"),
        ("phone_number", "رقم الجوال"),
        ("email", "البريد الإلكتروني"),
        ("address", "عنوان الشركة"),
        ("building_number", "رقم المبنى / الوحدة"),
        ("postal_code", "الرمز البريدي / الرقم الإضافي"),
    ]

    first_party_header = Table(
        [[Paragraph(reshaper("الطرف الأول"), styles["section-header-q"])]],
        colWidths=[230 * mm],
    )
    first_party_header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(first_party_header)

    first_party_data = []
    for key, label in first_party_info:
        first_party_data.append(
            [
                Paragraph(
                    reshaper(contract.first_party.get(key, "")),
                    styles["body-text"],
                ),
                Paragraph(reshaper(label), styles["important-text"]),
            ]
        )
    first_party_table = Table(first_party_data, colWidths=[140 * mm, 90 * mm])
    first_party_table.setStyle(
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
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(first_party_table)
    elements.append(Spacer(1, 6 * mm))

    second_party_info = [
        ("company_name", "اسم الشركة بالسجل التجاري / اسم المالك"),
        ("commerical_registration_number", "رقم السجل التجاري / رقم الهوية الشخصية"),
        ("tax_number", "الرقم الضريبي"),
        ("telephone", "رقم الهاتف"),
        ("phone_number", "رقم الجوال"),
        ("email", "البريد الإلكتروني"),
        ("address", "عنوان الشركة"),
        ("building_number", "رقم المبنى / الوحدة"),
        ("postal_code", "الرمز البريدي / الرقم الإضافي"),
    ]
    second_party_header = Table(
        [[Paragraph(reshaper("الطرف الثاني"), styles["section-header-q"])]],
        colWidths=[230 * mm],
    )
    second_party_header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(second_party_header)

    second_party_data = []
    for key, label in second_party_info:
        second_party_data.append(
            [
                Paragraph(
                    reshaper(contract.second_party.get(key, "")),
                    styles["body-text"],
                ),
                Paragraph(reshaper(label), styles["important-text"]),
            ]
        )
    second_party_table = Table(second_party_data, colWidths=[140 * mm, 90 * mm])
    second_party_table.setStyle(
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
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(second_party_table)

    return elements


def create_page_2(styles, contract):
    elements = []

    subject_header = Table(
        [[Paragraph(reshaper("موضوع العقد"), styles["section-header-q"])]],
        colWidths=[230 * mm],
    )
    subject_header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(subject_header)

    # subject_content: each item is its own single-cell row
    subject_rows = (
        [
            [Paragraph(sh_multiline(item, 220), styles["body-text"])]
            for item in contract.contract_subject
        ]
        if contract.contract_subject
        else [[Paragraph(sh_multiline("لا يوجد موضوع محدد", 220), styles["body-text"])]]
    )
    subject_content = Table(subject_rows, colWidths=[230 * mm])
    subject_content.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8F9FA")),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.SECONDARY),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(subject_content)

    project_description = f"وما جاء فيه من مواصفات ومقاييس وبدفع ثمن العقد البالغ {format_currency(contract.contract_value)} على توريد المصعد وموضوع هذا العقد بحسب العرض المقدم والدفعات الموضحة وفق الشروط التالية:"
    description_content = Table(
        [[Paragraph(sh_multiline(project_description, 220), styles["body-text"])]],
        colWidths=[230 * mm],
    )
    description_content.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8F9FA")),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.SECONDARY),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(description_content)
    elements.append(Spacer(1, 8 * mm))

    # Contract Terms Section
    contract_terms = getattr(contract, "contract_terms", [])
    if contract_terms:
        terms_header = Table(
            [[Paragraph(reshaper("شروط العقد"), styles["section-header-q"])]],
            colWidths=[230 * mm],
        )
        terms_header.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        elements.append(terms_header)

        # Display each term as a separate row
        terms_rows = [
            [Paragraph(sh_multiline(term, 220), styles["body-text"])]
            for term in contract_terms
        ]
        terms_content = Table(terms_rows, colWidths=[230 * mm])
        terms_content.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8F9FA")),
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ("BOX", (0, 0), (-1, -1), 1, pdf_config.SECONDARY),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        elements.append(terms_content)
        elements.append(Spacer(1, 8 * mm))

    elements.append(Paragraph(reshaper("أولاً"), styles["important-text"]))

    amount_text = f"اتفق الطرفان أن قيمة العقد بالريال الموضحة بالعرض المقدم بلغت {format_currency(contract.contract_value)} شامل القيمة المضافة"
    amount_table = Table(
        [[Paragraph(sh_multiline(amount_text, 220), styles["important-text"])]],
        colWidths=[230 * mm],
    )
    amount_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF9C4")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 2, pdf_config.ACCENT),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    elements.append(amount_table)
    elements.append(Spacer(1, 8 * mm))

    elements.append(Paragraph(reshaper("ثانياً"), styles["important-text"]))
    elements.append(Paragraph(reshaper("طريقة الدفعات:"), styles["important-text"]))

    # Check if contract has installments with payment tracking
    # Only access installments if contract has a primary key (is saved)
    if contract.pk:
        installments = list(contract.installments.all().order_by("order"))
    else:
        installments = []
    has_installments = len(installments) > 0

    if has_installments:
        # Show installments with payment status
        payment_data = [
            [
                Paragraph(reshaper("الحالة"), styles["table-header"]),
                Paragraph(reshaper("المتبقي"), styles["table-header"]),
                Paragraph(reshaper("المدفوع"), styles["table-header"]),
                Paragraph(reshaper("المبلغ"), styles["table-header"]),
                Paragraph(reshaper("النسبة"), styles["table-header"]),
                Paragraph(reshaper("الوصف"), styles["table-header"]),
            ],
        ]
        for inst in installments:
            status_text = (
                "مدفوع"
                if inst.is_closed
                else ("جزئي" if inst.paid_amount > 0 else "غير مدفوع")
            )
            payment_data.append(
                [
                    Paragraph(reshaper(status_text), styles["body-text"]),
                    Paragraph(
                        reshaper(f"{int(inst.remaining_amount):,}"), styles["body-text"]
                    ),
                    Paragraph(
                        reshaper(f"{int(inst.paid_amount):,}"), styles["body-text"]
                    ),
                    Paragraph(reshaper(f"{int(inst.amount):,}"), styles["body-text"]),
                    Paragraph(reshaper(f"{inst.percentage}%"), styles["body-text"]),
                    Paragraph(sh_multiline(inst.description, 60), styles["body-text"]),
                ]
            )
        payment_table = Table(
            payment_data,
            colWidths=[25 * mm, 30 * mm, 30 * mm, 30 * mm, 20 * mm, 40 * mm],
        )
    else:
        # Fallback to payment_strategy JSON
        payment_data = [
            [
                Paragraph(reshaper("النسبة"), styles["table-header"]),
                Paragraph(reshaper("الوصف"), styles["table-header"]),
            ],
        ]
        for payment_strategy in contract.payment_strategy:
            payment_data.append(
                [
                    Paragraph(
                        reshaper(payment_strategy.get("percentage", "")),
                        styles["body-text"],
                    ),
                    Paragraph(
                        sh_multiline(payment_strategy.get("description", ""), 140),
                        styles["body-text"],
                    ),
                ]
            )
        payment_table = Table(payment_data, colWidths=[35 * mm, 140 * mm])

    payment_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), pdf_config.SECONDARY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.SECONDARY),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, pdf_config.LIGHT_BG],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(payment_table)
    elements.append(Spacer(1, 6 * mm))

    # Bank Accounts Section
    elements.append(
        Paragraph(reshaper("أرقام حسابات الشركة في البنوك:"), styles["important-text"])
    )

    bank_data = []
    for account in contract.bank_accounts:
        bank_data.append(
            [
                Paragraph(
                    reshaper(account.get("second_number", "")), styles["body-text"]
                ),
                Paragraph(
                    reshaper(account.get("first_number", "")), styles["body-text"]
                ),
                Paragraph(
                    reshaper(f"{account.get('bank_name')}"), styles["important-text"]
                ),
            ]
        )

    # Add default row if no bank accounts
    if not bank_data:
        bank_data = [
            [
                Paragraph(reshaper(""), styles["body-text"]),
                Paragraph(reshaper(""), styles["body-text"]),
                Paragraph(reshaper("لا توجد حسابات مضافة"), styles["body-text"]),
            ]
        ]

    bank_table = Table(bank_data, colWidths=[100 * mm, 60 * mm, 70 * mm])
    bank_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.SECONDARY),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (-1, -1),
                    [colors.white, pdf_config.LIGHT_BG],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(bank_table)

    return elements


def create_page_3(styles, contract):
    elements = []
    elements.append(Paragraph(reshaper("ثالثاً"), styles["important-text"]))

    # ============================================================
    # COMMENTED OUT: جدولة التركيب والتشغيل (Installation Timeline)
    # ============================================================
    # timeline_header = Table(
    #     [[Paragraph(reshaper("جدولة التركيب والشتغيل"), styles["section-header-q"])]],
    #     colWidths=[230 * mm],
    # )
    # timeline_header.setStyle(
    #     TableStyle(
    #         [
    #             ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
    #             ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    #             ("TOPPADDING", (0, 0), (-1, -1), 8),
    #             ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    #         ]
    #     )
    # )
    # elements.append(timeline_header)
    #
    # phases = []
    # for idx, phase in enumerate(contract.install_comm_schedule, 1):
    #     phases.append(
    #         [
    #             Paragraph(sh_multiline(phase, 120), styles["body-text"]),
    #             Paragraph(reshaper(f"-{idx}"), styles["important-text"]),
    #         ]
    #     )
    #
    # # Add default row if no phases
    # if not phases:
    #     phases = [[
    #         Paragraph(sh_multiline("لا يوجد جدول زمني محدد", 120), styles["body-text"]),
    #         Paragraph(reshaper("-1"), styles["important-text"])
    #     ]]
    #
    # phases_table = Table(phases, colWidths=[180 * mm, 20 * mm])
    # phases_table.setStyle(
    #     TableStyle(
    #         [
    #             ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
    #             ("VALIGN", (0, 0), (-1, -1), "TOP"),
    #             ("BACKGROUND", (1, 0), (1, -1), pdf_config.SECONDARY),
    #             ("TEXTCOLOR", (1, 0), (1, -1), colors.white),
    #             ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
    #             ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
    #             (
    #                 "ROWBACKGROUNDS",
    #                 (0, 0),
    #                 (0, -1),
    #                 [colors.white, pdf_config.LIGHT_BG],
    #             ),
    #             ("TOPPADDING", (0, 0), (-1, -1), 8),
    #             ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    #         ]
    #     )
    # )
    # elements.append(phases_table)
    # elements.append(Spacer(1, 10 * mm))
    # ============================================================

    maintenance_header = Table(
        [[Paragraph(reshaper("الصيانة المجانية"), styles["section-header-q"])]],
        colWidths=[230 * mm],
    )
    maintenance_header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.SUCCESS),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(maintenance_header)
    maintenance = (
        [
            [
                Paragraph(sh_multiline(term, 200), styles["body-text"]),
                Paragraph(reshaper("➤"), styles["important-text"]),
            ]
            for term in contract.free_maintenance
        ]
        if contract.free_maintenance
        else [
            [
                Paragraph(
                    sh_multiline("لا توجد صيانة مجانية محددة", 200), styles["body-text"]
                ),
                Paragraph(reshaper("➤"), styles["important-text"]),
            ]
        ]
    )
    maintenance_table = Table(maintenance, colWidths=[200 * mm, 20 * mm])
    maintenance_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TEXTCOLOR", (1, 0), (1, -1), pdf_config.SUCCESS),
                ("FONTSIZE", (1, 0), (1, -1), 16),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.SUCCESS),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (-1, -1),
                    [colors.white, colors.HexColor("#F1F8F4")],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(maintenance_table)

    return elements


def create_page_4(styles, contract):
    elements = []

    elements.append(Paragraph(reshaper("رابعاً"), styles["important-text"]))

    warranty_header = Table(
        [[Paragraph(reshaper("الضمان"), styles["section-header-q"])]],
        colWidths=[230 * mm],
    )
    warranty_header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(warranty_header)

    warranty = (
        [
            [
                Paragraph(sh_multiline(term, 170), styles["body-text"]),
                Paragraph(reshaper("•"), styles["important-text"]),
            ]
            for term in contract.warranty
        ]
        if contract.warranty
        else [
            [
                Paragraph(sh_multiline("لا يوجد ضمان محدد", 180), styles["body-text"]),
                Paragraph(reshaper("•"), styles["important-text"]),
            ]
        ]
    )
    warranty_table = Table(warranty, colWidths=[190 * mm, 20 * mm])
    warranty_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TEXTCOLOR", (1, 0), (1, -1), pdf_config.ACCENT),
                ("FONTSIZE", (1, 0), (1, -1), 12),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.ACCENT),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (-1, -1),
                    [colors.white, colors.HexColor("#FFF8F5")],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(warranty_table)
    elements.append(Spacer(1, 8 * mm))

    elements.append(Paragraph(reshaper("خامساً"), styles["important-text"]))
    elements.append(Paragraph(reshaper("ملكية المصعد"), styles["important-text"]))

    ownership = contract.elevator_ownership
    ownership_content = Table(
        [
            [
                Paragraph(
                    sh_multiline(ownership, 220),
                    styles["note-text"],
                )
            ]
        ],
        colWidths=[230 * mm],
    )
    ownership_content.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF3E0")),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.ACCENT),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    elements.append(ownership_content)
    elements.append(Spacer(1, 8 * mm))

    # ============================================================
    # COMMENTED OUT: فترة التوريد والتركيب والتشغيل (Supply/Install/Commission Period)
    # ============================================================
    elements.append(Paragraph(reshaper("سادساً"), styles["important-text"]))
    # period_header = Table(
    #     [
    #         [
    #             Paragraph(
    #                 reshaper("فترة التوريد والتركيب والتشغيل"),
    #                 styles["section-header-q"],
    #             )
    #         ]
    #     ],
    #     colWidths=[230 * mm],
    # )
    # period_header.setStyle(
    #     TableStyle(
    #         [
    #             ("BACKGROUND", (0, 0), (-1, -1), pdf_config.PRIMARY),
    #             ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    #             ("TOPPADDING", (0, 0), (-1, -1), 6),
    #             ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    #         ]
    #     )
    # )
    # elements.append(period_header)

    # installation_period = [
    #     [
    #         Paragraph(sh_multiline(period, 190), styles["body-text"]),
    #         Paragraph(reshaper("•"), styles["important-text"]),
    #     ]
    #     for period in contract.supply_install_comm_period
    # ] if contract.supply_install_comm_period else [[
    #     Paragraph(sh_multiline("لا توجد فترة محددة", 190), styles["body-text"]),
    #     Paragraph(reshaper("•"), styles["important-text"])
    # ]]
    # period_table = Table(installation_period, colWidths=[200 * mm, 20 * mm])
    # period_table.setStyle(
    #     TableStyle(
    #         [
    #             ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
    #             ("VALIGN", (0, 0), (-1, -1), "TOP"),
    #             ("TEXTCOLOR", (1, 0), (1, -1), pdf_config.PRIMARY),
    #             ("FONTSIZE", (1, 0), (1, -1), 14),
    #             ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
    #             ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
    #             (
    #                 "ROWBACKGROUNDS",
    #                 (0, 0),
    #                 (-1, -1),
    #                 [colors.white, pdf_config.LIGHT_BG],
    #             ),
    #             ("TOPPADDING", (0, 0), (-1, -1), 6),
    #             ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    #         ]
    #     )
    # )
    # elements.append(period_table)
    elements.append(Spacer(1, 5 * mm))
    # ============================================================

    elements.append(
        Paragraph(
            reshaper("شروط سريان المدة (120) يوم من تاريخ استلام البئر جاهز للعمل:"),
            styles["important-text"],
        )
    )

    conditions = (
        [
            [
                Paragraph(sh_multiline(condition, 170), styles["body-text"]),
                Paragraph(reshaper(f"-{idx}"), styles["important-text"]),
            ]
            for idx, condition in enumerate(contract.validity_period, 1)
        ]
        if contract.validity_period
        else [
            [
                Paragraph(sh_multiline("لا توجد شروط محددة", 170), styles["body-text"]),
                Paragraph(reshaper("-1"), styles["important-text"]),
            ]
        ]
    )
    conditions_table = Table(conditions, colWidths=[180 * mm, 20 * mm])
    conditions_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (1, 0), (1, -1), pdf_config.SUCCESS),
                ("TEXTCOLOR", (1, 0), (1, -1), colors.white),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.SUCCESS),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (0, -1),
                    [colors.white, colors.HexColor("#F1F8F4")],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(conditions_table)

    return elements


def create_page_5(styles, contract):
    elements = []

    elements.append(Paragraph(reshaper("سابعاً"), styles["important-text"]))
    elements.append(Paragraph(reshaper("فسخ العقد"), styles["important-text"]))

    termination_content = Table(
        [
            [
                Paragraph(
                    sh_multiline(contract.contract_termination, 220),
                    styles["note-text"],
                )
            ]
        ],
        colWidths=[230 * mm],
    )
    termination_content.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFEBEE")),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("BOX", (0, 0), (-1, -1), 1, colors.red),
                ("TOPPADDING", (0, 0), (-1, -1), 15),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 15),
            ]
        )
    )
    elements.append(termination_content)

    elements.append(Spacer(1, 10 * mm))

    elements.append(Paragraph(reshaper("تأخر السداد"), styles["important-text"]))
    payment_delay = "في حال عدم التزام الطرف الثاني بسداد الدفعات في الموعد المحدد فإن للطرف الأول الحق في فسخ العقد والمطالبة بالتعويض عن الأضرار الخاصة بالعمالة والمواد والنقل والتركيب والبنود الأخرى..."

    delay_content = Table(
        [
            [
                Paragraph(
                    sh_multiline(payment_delay, 220),
                    styles["note-text"],
                )
            ]
        ],
        colWidths=[230 * mm],
    )
    delay_content.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFEBEE")),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("BOX", (0, 0), (-1, -1), 1, colors.red),
                ("TOPPADDING", (0, 0), (-1, -1), 15),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 15),
            ]
        )
    )
    elements.append(delay_content)
    elements.append(Spacer(1, 40 * mm))

    sig_data = [
        [
            Paragraph(reshaper("الطرف الثاني"), styles["important-text"]),
            Paragraph(reshaper("الطرف الأول"), styles["important-text"]),
        ],
        [
            Paragraph(reshaper(""), styles["body-text"]),
            Paragraph(reshaper("شركة مصاعد جود للمقاولات"), styles["body-text"]),
        ],
        [
            Paragraph(reshaper("________________________"), styles["body-text"]),
            Paragraph(reshaper("________________________"), styles["body-text"]),
        ],
        [
            Paragraph(reshaper("التاريخ: _______________"), styles["body-text"]),
            Paragraph(reshaper("التاريخ: _______________"), styles["body-text"]),
        ],
    ]

    sig_table = Table(
        sig_data,
        colWidths=[115 * mm, 115 * mm],
        rowHeights=[12 * mm, 15 * mm, 20 * mm, 12 * mm],
    )
    sig_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (0, 0), (-1, 1), pdf_config.LIGHT_BG),
                ("BOX", (0, 0), (-1, -1), 1, pdf_config.PRIMARY),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, pdf_config.LIGHT_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(sig_table)

    return elements


def on_every_page(canvas, doc):
    """Called on every page"""
    page_num = canvas.getPageNumber()
    draw_header(canvas, doc, page_num)

    # Add footer on page 5 and beyond
    if page_num >= 5:
        draw_footer(canvas, doc)


def build_contract(contract, output_path: str | None = None):
    # Prepare fonts/styles
    pdfmetrics.registerFont(TTFont(pdf_config.FONT_NAME, pdf_config.FONT_FILE))
    pdfmetrics.registerFont(
        TTFont(pdf_config.BOLD_FONT_NAME, pdf_config.BOLD_FONT_FILE)
    )

    styles = make_styles((pdf_config.FONT_NAME, pdf_config.BOLD_FONT_NAME))

    # Use a buffer so we can return bytes
    buffer = BytesIO()

    # Document setup (use PDFConfig constants or your CUSTOM_PAGE_SIZE)
    w, h = pdf_config.page_size
    top_margin = 40 * mm
    bottom_margin = 20 * mm
    side_margin = 20 * mm

    # Create frames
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

    footer_frame = Frame(
        side_margin,
        bottom_margin + 30 * mm,  # adjust bottom for page 7 if you want extra space
        w - 2 * side_margin,
        h - top_margin - (bottom_margin + 30 * mm),
        leftPadding=5,
        rightPadding=5,
        topPadding=5,
        bottomPadding=5,
        showBoundary=0,
    )

    doc = BaseDocTemplate(
        buffer,
        pagesize=pdf_config.page_size,
        rightMargin=side_margin,
        leftMargin=side_margin,
        topMargin=top_margin,
        bottomMargin=bottom_margin,
        title=f"عقد بيع {contract.contract_number}",
        author="شركة مصاعد جود",
    )

    # attach contract object to the doc so onPage handlers can access it
    doc.contract = contract

    normal_template = PageTemplate(
        id="Normal", frames=[normal_frame], onPage=on_every_page
    )
    footer_template = PageTemplate(
        id="Footer", frames=[footer_frame], onPage=on_every_page
    )
    doc.addPageTemplates([normal_template, footer_template])

    story = []
    # Page 1: Contract title + Both parties info
    story.extend(create_page_1(styles, contract))
    story.append(PageBreak())
    # Page 2: Contract subject + أولاً + ثانياً (complete)
    story.extend(create_page_2(styles, contract))
    story.append(PageBreak())
    # Page 3: ثالثاً - Installation timeline + Maintenance
    story.extend(create_page_3(styles, contract))
    story.append(PageBreak())
    # Page 4: رابعاً خامساً سادساً - Warranty + Ownership + Installation period
    story.extend(create_page_4(styles, contract))
    story.append(PageBreak())
    # Page 5: سابعاً - Termination + Signatures
    story.extend(create_page_5(styles, contract))

    doc.build(story)

    # If the caller provided an output_path, save the PDF to that location
    pdf_bytes = buffer.getvalue()
    if output_path:
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    buffer.close()
    return pdf_bytes
