from django.core.files.base import ContentFile
from django.utils import timezone

from apps.quotes.pdf_exporter import build_document


def generate_quote_pdf(quote):
    pdf_content = build_document(quote)
    filename = (
        f"quote_{quote.quote_number}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    )
    quote.pdf_file.save(filename, ContentFile(pdf_content), save=True)
