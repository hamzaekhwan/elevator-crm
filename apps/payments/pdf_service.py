from django.core.files.base import ContentFile
from django.utils import timezone

from apps.payments.pdf_exporter import build_receipt


def generate_payment_pdf(payment):
    pdf_content = build_receipt(payment)
    filename = f"payment_{payment.id}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    payment.pdf_file.save(filename, ContentFile(pdf_content), save=True)
