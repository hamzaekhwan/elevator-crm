#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
مولد PDF لسند القبض - تصميم مشابه لنموذج مصاعد جود
Receipt PDF Generator - Jood Elevators Style

Requirements:
    pip install reportlab arabic-reshaper python-bidi hijri-converter
"""

import os
from datetime import date
from io import BytesIO

import arabic_reshaper
from bidi.algorithm import get_display
from hijri_converter import Gregorian
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Spacer

from apps.core.pdf_config import pdf_config


# ================== إعدادات التكوين / Configuration ==================

OUTPUT_PDF = "receipt.pdf"
FONT_FILE = pdf_config.FONT_FILE
FONT_NAME = pdf_config.FONT_NAME
BOLD_FONT_FILE = pdf_config.BOLD_FONT_FILE
BOLD_FONT_NAME = pdf_config.BOLD_FONT_NAME
LOGO_PATH = pdf_config.LOGO_PATH

# حجم مخصص: نفس العرض A4 ولكن طول أقصر (75% من الطول الأصلي)
PAGE_WIDTH = A4[0]  # 210mm
PAGE_HEIGHT = A4[1] * 0.75  # حوالي 222mm بدلاً من 297mm
PAGE_SIZE = (PAGE_WIDTH, PAGE_HEIGHT)

# الألوان / Colors
PRIMARY = colors.HexColor("#0A5AAE")
SECONDARY = colors.HexColor("#1E88E5")
LIGHT_GREY = colors.HexColor("#E0E0E0")
LIGHT_BG = colors.HexColor("#F5F7FA")
TEXT_DARK = colors.HexColor("#2C3E50")
TITLE_DARK = colors.HexColor("#1A237E")
WHITE = colors.white


# بيانات الفروع المحدثة
BRANCH_DATA = {
    "ar": [
        "فرع الياسمين : 0870 187 54 966+",
        "فرع النرجس : 6661 603 55 966+",
        "فرع الدمام : 4499 611 53 966+",
        "فرع القصيم : 9696 427 54 966+",
    ],
    "en": [
        "Al-Yasmin Branch:+966 54 187 0870",
        "Narjis Branch: +966 55 603 6661",
        "Dammam Branch: +966 53 611 4499",
        "Qassim Branch: +966 54 427 9696",
    ],
}


# ================== بيانات العينة / Sample Data ==================

SAMPLE_RECEIPT_DATA = {
    "receipt_number": "00125",
    "payment_date": date(2025, 1, 10),
    "amount": 5500,
    "amount_words": "خمسة آلاف وخمسمائة ريال سعودي فقط لا غير",
    "payment_method": "نقداً",
    "client_name": "شركة البناء الحديث للمقاولات",
    "note": "دفعة أولى من قيمة عقد توريد وتركيب مصعد كهربائي",
}


# ================== دوال المساعدة / Helper Functions ==================


def ensure_font():
    """تسجيل الخطوط العربية مع البديل"""
    regular_font = "Helvetica"
    bold_font = "Helvetica-Bold"

    try:
        if os.path.exists(FONT_FILE):
            pdfmetrics.registerFont(TTFont(FONT_NAME, FONT_FILE))
            regular_font = FONT_NAME

        if os.path.exists(BOLD_FONT_FILE):
            pdfmetrics.registerFont(TTFont(BOLD_FONT_NAME, BOLD_FONT_FILE))
            bold_font = BOLD_FONT_NAME
    except Exception as e:
        print(f"خطأ في تسجيل الخط: {e}")

    return regular_font, bold_font


def sh(txt: str) -> str:
    """تشكيل النص العربي للكتابة من اليمين لليسار"""
    if txt is None:
        return ""
    try:
        reshaped = arabic_reshaper.reshape(str(txt))
        return get_display(reshaped)
    except Exception:
        return str(txt)


def get_hijri_date(gregorian_date) -> str:
    """تحويل التاريخ الميلادي إلى هجري"""
    hijri = Gregorian(
        gregorian_date.year,
        gregorian_date.month,
        gregorian_date.day,
    ).to_hijri()
    return f"{hijri.year}/{hijri.month:02d}/{hijri.day:02d}"


def get_gregorian_date(date_obj) -> str:
    """تنسيق التاريخ الميلادي"""
    return f"{date_obj.year}/{date_obj.month:02d}/{date_obj.day:02d}"


# ================== كلاس الدفعة للاختبار / Payment Class for Testing ==================


class PaymentData:
    """كلاس لتمثيل بيانات الدفعة"""

    def __init__(
        self,
        receipt_number: str,
        payment_date: date,
        amount: float,
        amount_words: str = "",
        payment_method: str = "نقداً",
        client_name: str = "",
        note: str = "",
    ):
        self.receipt_number = receipt_number
        self.payment_date = payment_date
        self.amount = amount
        self.amount_words = amount_words
        self.payment_method = payment_method
        self.note = note

        # محاكاة الكلاينت
        self.client = type(
            "Client", (), {"full_name_ar": client_name, "full_name": client_name}
        )()

    def get_payment_method_display(self):
        """إرجاع طريقة الدفع للعرض"""
        return self.payment_method


# ================== دوال الرسم / Drawing Functions ==================


def draw_page_content(canvas: Canvas, doc, payment):
    """رسم كامل محتوى الصفحة"""
    w, h = PAGE_SIZE
    margin = 25

    canvas.saveState()

    font_name = (
        FONT_NAME if FONT_NAME in pdfmetrics.getRegisteredFontNames() else "Helvetica"
    )
    bold_font = (
        BOLD_FONT_NAME
        if BOLD_FONT_NAME in pdfmetrics.getRegisteredFontNames()
        else "Helvetica-Bold"
    )

    # ===== الإطار الخارجي المزدوج =====
    canvas.setStrokeColor(PRIMARY)
    canvas.setLineWidth(2)
    canvas.rect(margin, margin, w - 2 * margin, h - 2 * margin, stroke=1, fill=0)
    canvas.setLineWidth(0.5)
    canvas.rect(
        margin + 4, margin + 4, w - 2 * margin - 8, h - 2 * margin - 8, stroke=1, fill=0
    )

    # ===== الخلفية الزرقاء خلف الهيدر =====
    header_bg_height = 105
    header_bg_y = h - margin - header_bg_height
    canvas.setFillColor(PRIMARY)
    canvas.setStrokeColor(PRIMARY)
    canvas.rect(
        margin + 4, header_bg_y, w - 2 * margin - 8, header_bg_height, stroke=0, fill=1
    )

    # ===== الهيدر - اللوغو في المنتصف =====
    if os.path.exists(LOGO_PATH):
        try:
            logo_width = 240
            logo_height = 78
            logo_x = (w - logo_width) / 2
            logo_y = h - margin - 85
            canvas.drawImage(
                LOGO_PATH,
                logo_x,
                logo_y,
                logo_width,
                logo_height,
                preserveAspectRatio=True,
                mask="auto",
            )
        except Exception:
            # رسم نص بديل للوغو
            canvas.setFont(bold_font, 20)
            canvas.setFillColor(WHITE)
            canvas.drawCentredString(w / 2, h - margin - 50, sh("مصاعد جود"))
            canvas.setFont(font_name, 12)
            canvas.drawCentredString(w / 2, h - margin - 70, "Jood Elevators")
    else:
        # رسم نص بديل للوغو
        canvas.setFont(bold_font, 20)
        canvas.setFillColor(WHITE)
        canvas.drawCentredString(w / 2, h - margin - 50, sh("مصاعد جود"))
        canvas.setFont(font_name, 12)
        canvas.drawCentredString(w / 2, h - margin - 70, "Jood Elevators")

    # ===== خط فاصل تحت الهيدر =====
    header_line_y = h - margin - 110
    canvas.setStrokeColor(PRIMARY)
    canvas.setLineWidth(1)
    canvas.line(margin + 10, header_line_y, w - margin - 10, header_line_y)

    # ===== سطر التاريخ مع البيانات =====
    date_y = header_line_y - 25

    # التاريخ الهجري (يمين)
    hijri_date = get_hijri_date(payment.payment_date)
    canvas.setFont(bold_font, 10)
    canvas.setFillColor(PRIMARY)
    canvas.drawRightString(w - margin - 20, date_y, sh("التاريــــــخ:"))
    canvas.setFont(font_name, 10)
    canvas.setFillColor(TEXT_DARK)
    canvas.drawRightString(w - margin - 70, date_y, sh(payment.payment_date))

    # التاريخ الميلادي (يسار)
    gregorian_date = get_gregorian_date(payment.payment_date)
    canvas.setFont(bold_font, 10)
    canvas.setFillColor(PRIMARY)
    canvas.drawString(margin + 20, date_y, "Date:")
    canvas.setFont(font_name, 10)
    canvas.setFillColor(TEXT_DARK)
    canvas.drawString(margin + 55, date_y, gregorian_date)

    # ===== مربع عنوان سند القبض =====
    title_box_width = 150
    title_box_height = 45
    title_box_x = (w - title_box_width) / 2
    title_box_y = date_y - 60

    canvas.setStrokeColor(PRIMARY)
    canvas.setFillColor(LIGHT_BG)
    canvas.setLineWidth(1.5)
    canvas.rect(
        title_box_x, title_box_y, title_box_width, title_box_height, stroke=1, fill=1
    )

    canvas.setFillColor(PRIMARY)
    canvas.setFont(bold_font, 16)
    canvas.drawCentredString(w / 2, title_box_y + 28, sh("سنـد قبـض"))
    canvas.setFont(bold_font, 11)
    canvas.drawCentredString(w / 2, title_box_y + 10, "Receipt Voucher")

    # ===== مربعات المبلغ (يمين) مع البيانات =====
    amount_box_x = w - margin - 140
    amount_box_y = title_box_y

    # مربع الريال
    canvas.setFont(bold_font, 9)
    canvas.setFillColor(PRIMARY)
    canvas.drawString(amount_box_x + 90, amount_box_y + 35, "S.R")
    canvas.drawRightString(amount_box_x + 130, amount_box_y + 35, sh("ريال"))

    canvas.setStrokeColor(PRIMARY)
    canvas.setFillColor(WHITE)
    canvas.rect(amount_box_x + 70, amount_box_y + 5, 60, 25, stroke=1, fill=1)

    amount_sar = f"{int(payment.amount):,}"
    canvas.setFillColor(TEXT_DARK)
    canvas.setFont(font_name, 11)
    canvas.drawCentredString(amount_box_x + 100, amount_box_y + 14, amount_sar)

    # مربع الهللة
    canvas.setFillColor(PRIMARY)
    canvas.setFont(bold_font, 9)
    canvas.drawString(amount_box_x + 20, amount_box_y + 35, "H.")
    canvas.drawRightString(amount_box_x + 55, amount_box_y + 35, sh("هـ"))

    canvas.setStrokeColor(PRIMARY)
    canvas.setFillColor(WHITE)
    canvas.rect(amount_box_x, amount_box_y + 5, 60, 25, stroke=1, fill=1)

    # الهللة
    halalah = hijri_date
    canvas.setFillColor(TEXT_DARK)
    canvas.setFont(font_name, 11)
    canvas.drawCentredString(amount_box_x + 30, amount_box_y + 14, halalah)

    # ===== رقم السند (يسار) =====
    canvas.setFillColor(PRIMARY)
    canvas.setFont(bold_font, 10)
    canvas.drawString(margin + 20, title_box_y + 20, "No.")
    canvas.setFillColor(TEXT_DARK)
    canvas.setFont(font_name, 10)
    canvas.drawString(margin + 50, title_box_y + 20, payment.receipt_number)

    # ===== حقل استلمنا من السيد =====
    field_y = title_box_y - 40

    # اسم العميل
    client_name = payment.receiving_party

    canvas.setFont(bold_font, 11)
    canvas.setFillColor(PRIMARY)
    canvas.drawRightString(w - margin - 20, field_y, sh("استلمنا من السيد / السادة"))
    canvas.setFont(font_name, 10)
    canvas.drawString(margin + 20, field_y, "Received from")

    canvas.setStrokeColor(PRIMARY)
    canvas.setLineWidth(0.5)
    line_start = margin + 120
    line_end = w - margin - 170
    canvas.line(line_start, field_y - 3, line_end, field_y - 3)

    canvas.setFillColor(TEXT_DARK)
    canvas.setFont(font_name, 10)
    canvas.drawCentredString((line_start + line_end) / 2, field_y, sh(client_name))

    # ===== حقل مبلغ وقدره =====
    field_y -= 35

    amount_words = (
        payment.amount_words if payment.amount_words else f"{int(payment.amount):,}"
    )

    canvas.setFont(bold_font, 11)
    canvas.setFillColor(PRIMARY)
    canvas.drawRightString(w - margin - 20, field_y, sh("مبلغ وقدره"))
    canvas.setFont(font_name, 10)
    canvas.drawString(margin + 20, field_y, "The Sum No.")

    canvas.setStrokeColor(PRIMARY)
    canvas.line(line_start, field_y - 3, line_end + 50, field_y - 3)

    canvas.setFillColor(TEXT_DARK)
    canvas.setFont(font_name, 9)
    canvas.drawCentredString(
        (line_start + line_end + 50) / 2, field_y, sh(amount_words)
    )

    # ===== حقل طريقة الدفع =====
    field_y -= 35

    payment_method_display = (
        payment.get_payment_method_display()
        if hasattr(payment, "get_payment_method_display")
        else str(payment.payment_method)
    )

    canvas.setFont(bold_font, 11)
    canvas.setFillColor(PRIMARY)
    canvas.drawRightString(w - margin - 20, field_y, sh("طريقة الدفع"))
    canvas.setFont(font_name, 10)
    canvas.drawString(margin + 20, field_y, "Payment Method")

    payment_line_start = margin + 120
    payment_line_end = w - margin - 100
    canvas.setStrokeColor(PRIMARY)
    canvas.line(payment_line_start, field_y - 3, payment_line_end, field_y - 3)

    canvas.setFillColor(TEXT_DARK)
    canvas.setFont(font_name, 10)
    canvas.drawCentredString(
        (payment_line_start + payment_line_end) / 2,
        field_y,
        sh(payment_method_display),
    )

    # ===== حقل وذلك مقابل =====
    field_y -= 35

    note = payment.note.strip() if payment.note else ""

    canvas.setFont(bold_font, 11)
    canvas.setFillColor(PRIMARY)
    canvas.drawRightString(w - margin - 20, field_y, sh("وذلك مقابل"))
    canvas.setFont(font_name, 10)
    canvas.drawString(margin + 20, field_y, "For")

    canvas.setStrokeColor(PRIMARY)
    canvas.line(margin + 50, field_y - 3, w - margin - 100, field_y - 3)

    canvas.setFillColor(TEXT_DARK)
    canvas.setFont(font_name, 9)
    canvas.drawCentredString((margin + 50 + w - margin - 100) / 2, field_y, sh(note))

    field_y -= 30
    canvas.setStrokeColor(PRIMARY)
    canvas.line(margin + 20, field_y - 3, w - margin - 20, field_y - 3)

    # ===== قسم التوقيعات =====
    sig_y = field_y - 40
    sig_width = (w - 2 * margin) / 3

    # المستلم (يمين)
    sig_x = w - margin - sig_width / 2 - 20
    canvas.setFont(bold_font, 10)
    canvas.setFillColor(PRIMARY)
    canvas.drawCentredString(sig_x, sig_y + 20, sh("المستلم"))
    canvas.setFont(font_name, 9)
    canvas.drawCentredString(sig_x, sig_y + 8, "Receiver")
    canvas.setFont(font_name, 10)
    canvas.drawCentredString(
        sig_x, sig_y - 25, "............................................"
    )

    # المحاسب (وسط)
    sig_x = w / 2
    canvas.setFont(bold_font, 10)
    canvas.drawCentredString(sig_x, sig_y + 20, sh("المحاسب"))
    canvas.setFont(font_name, 9)
    canvas.drawCentredString(sig_x, sig_y + 8, "Accountant")
    canvas.drawCentredString(
        sig_x, sig_y - 25, "............................................"
    )

    # الإدارة (يسار)
    sig_x = margin + sig_width / 2 + 20
    canvas.setFont(bold_font, 10)
    canvas.drawCentredString(sig_x, sig_y + 20, sh("الإدارة"))
    canvas.setFont(font_name, 9)
    canvas.drawCentredString(sig_x, sig_y + 8, "Manager")
    canvas.drawCentredString(
        sig_x, sig_y - 25, "............................................"
    )

    # ===== الفوتر =====
    footer_line_y = margin + 65
    canvas.setStrokeColor(PRIMARY)
    canvas.setLineWidth(1)
    canvas.line(margin + 10, footer_line_y, w - margin - 10, footer_line_y)

    # معلومات الفوتر - الجانب الأيمن (عربي)
    footer_right_x = w - margin - 15
    footer_y = footer_line_y - 12

    canvas.setFont(bold_font, 8)
    canvas.setFillColor(PRIMARY)
    canvas.drawRightString(footer_right_x, footer_y, sh("السعودية | الرياض"))

    canvas.setFont(font_name, 6)
    y_offset = footer_y - 10
    for text in BRANCH_DATA["ar"]:
        canvas.drawRightString(footer_right_x, y_offset, sh(text))
        y_offset -= 9

    # معلومات الفوتر - الجانب الأيسر (إنجليزي)
    footer_left_x = margin + 15

    canvas.setFont(bold_font, 8)
    canvas.drawString(footer_left_x, footer_y, "KSA | Riyadh")

    canvas.setFont(font_name, 6)
    y_offset = footer_y - 10
    for text in BRANCH_DATA["en"]:
        canvas.drawString(footer_left_x, y_offset, text)
        y_offset -= 9

    # المعلومات الوسطى
    center_x = w / 2
    canvas.setFont(font_name, 6)

    canvas.drawCentredString(
        center_x,
        footer_y - 5,
        f"P.O Box XXXXX - C.R XXXXXXXXXX {sh('ت.س')} -XXXXX {sh('ص.ب')}",
    )
    canvas.drawCentredString(
        center_x, footer_y - 15, f"VAT : XXXXXXXXXXXXXXX : {sh('الرقم الضريبي')}"
    )
    canvas.drawCentredString(
        center_x, footer_y - 25, f"Unified No.: XXXXXXXXX :{sh('الرقم الموحد')}"
    )
    canvas.drawCentredString(center_x, footer_y - 35, "www.example.com")

    canvas.restoreState()


# ================== الدالة الرئيسية / Main Function ==================


def build_receipt(payment=None, output_path: str | None = None):
    """
    بناء مستند PDF الكامل لسند القبض

    Args:
        payment: كائن الدفعة (اختياري - إذا لم يتم توفيره يتم استخدام بيانات العينة)
        output_path: مسار حفظ الملف (اختياري)

    Returns:
        bytes: محتوى ملف PDF
    """
    # استخدام بيانات العينة إذا لم يتم توفير payment
    if payment is None:
        payment = PaymentData(
            receipt_number=SAMPLE_RECEIPT_DATA["receipt_number"],
            payment_date=SAMPLE_RECEIPT_DATA["payment_date"],
            amount=SAMPLE_RECEIPT_DATA["amount"],
            amount_words=SAMPLE_RECEIPT_DATA["amount_words"],
            payment_method=SAMPLE_RECEIPT_DATA["payment_method"],
            client_name=SAMPLE_RECEIPT_DATA["client_name"],
            note=SAMPLE_RECEIPT_DATA["note"],
        )

    # تسجيل الخطوط
    ensure_font()

    w, h = PAGE_SIZE

    buffer = BytesIO()

    doc = BaseDocTemplate(
        buffer,
        pagesize=PAGE_SIZE,
        title="سند قبض",
        author="شركة مصاعد جود",
        subject="Receipt Voucher",
    )

    empty_frame = Frame(
        0, 0, w, h, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0
    )

    def on_page(canvas, doc):
        draw_page_content(canvas, doc, payment)

    template = PageTemplate(id="receipt", frames=[empty_frame], onPage=on_page)
    doc.addPageTemplates([template])

    doc.build([Spacer(1, 1)])

    pdf_bytes = buffer.getvalue()
    buffer.close()

    # حفظ الملف إذا تم تحديد مسار
    if output_path:
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    return pdf_bytes


# ================== نقطة البداية / Entry Point ==================

if __name__ == "__main__":
    try:
        print("=" * 50)
        print("مولد PDF لسند القبض - Jood Elevators Style")
        print("=" * 50)

        # إنشاء سند القبض باستخدام بيانات العينة
        pdf_bytes = build_receipt(output_path=OUTPUT_PDF)

        print(f"✓ تم إنشاء الملف بنجاح: {OUTPUT_PDF}")
        print(f"✓ حجم الملف: {len(pdf_bytes):,} bytes")
        print("=" * 50)

        # مثال على استخدام بيانات مخصصة
        print("\nمثال على استخدام بيانات مخصصة:")
        print("-" * 50)

        custom_payment = PaymentData(
            receipt_number="00200",
            payment_date=date(2025, 1, 18),
            amount=10000,
            amount_words="عشرة آلاف ريال سعودي فقط لا غير",
            payment_method="تحويل بنكي",
            client_name="مؤسسة النور للتجارة",
            note="دفعة ثانية من قيمة العقد",
        )

        custom_pdf = build_receipt(
            payment=custom_payment, output_path="receipt_custom.pdf"
        )
        print(f"✓ تم إنشاء الملف المخصص: receipt_custom.pdf")
        print(f"✓ حجم الملف: {len(custom_pdf):,} bytes")
        print("=" * 50)

    except Exception as e:
        print("=" * 50)
        print("حدث خطأ أثناء إنشاء المستند:")
        print(f"تفاصيل الخطأ: {str(e)}")
        print("=" * 50)
        import traceback

        traceback.print_exc()
