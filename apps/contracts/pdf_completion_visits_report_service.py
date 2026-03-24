from apps.contracts.models import MaintenanceContract, MaintenanceVisit
from apps.contracts.pdf_completion_visits_report_exporter import (
    build_completion_visits_report,
)


def generate_completion_visits_report(maintenance_contract_id, visit_ids):
    """
    Generate a PDF report for selected completed visits of a maintenance contract.

    Args:
        maintenance_contract_id: ID of the maintenance contract
        visit_ids: List of MaintenanceVisit IDs to include

    Returns:
        bytes: PDF file content
    """
    maintenance_contract = MaintenanceContract.objects.select_related(
        "subscription",
    ).get(pk=maintenance_contract_id)

    visits = (
        MaintenanceVisit.objects.filter(
            id__in=visit_ids,
            maintenance_contract_id=maintenance_contract_id,
        )
        .select_related("maintenance", "schedule_visit")
        .order_by("-visit_date")
    )

    return build_completion_visits_report(maintenance_contract, visits)
