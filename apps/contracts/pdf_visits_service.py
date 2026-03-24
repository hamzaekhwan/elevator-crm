from django.core.files.base import ContentFile
from django.utils import timezone

from apps.contracts.pdf_visits_exporter import build_maintenance_visit_document


def generate_maintenance_visit_pdf(maintenance_visit):
    pdf_content = build_maintenance_visit_document(maintenance_visit)
    filename = f"maintenance_visit_{timezone.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    maintenance_visit.pdf_file.save(filename, ContentFile(pdf_content), save=False)
