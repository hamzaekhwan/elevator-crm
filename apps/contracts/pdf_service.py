from django.core.files.base import ContentFile
from django.utils import timezone

from apps.contracts.pdf_exporter import build_contract


def generate_contract_pdf(contract):
    pdf_content = build_contract(contract)
    filename = f"contract_{contract.contract_number}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    contract.pdf_file.save(filename, ContentFile(pdf_content), save=False)
