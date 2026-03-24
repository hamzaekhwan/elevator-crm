from apps.contracts.models import MaintenanceContract, ScheduleVisit
from apps.contracts.pdf_schedule_visits_report_exporter import (
    build_schedule_visits_report,
)


def generate_schedule_visits_report(maintenance_contract_id, schedule_visit_ids):
    """
    Generate a PDF report for selected schedule visits of a maintenance contract.

    Args:
        maintenance_contract_id: ID of the maintenance contract
        schedule_visit_ids: List of ScheduleVisit IDs to include

    Returns:
        bytes: PDF file content
    """
    maintenance_contract = MaintenanceContract.objects.select_related(
        "subscription",
    ).get(pk=maintenance_contract_id)

    schedule_visits = (
        ScheduleVisit.objects.filter(
            id__in=schedule_visit_ids,
            maintenance_contract_id=maintenance_contract_id,
        )
        .select_related("maintenance", "completed_visit__maintenance")
        .order_by("-visit_number")
    )

    return build_schedule_visits_report(maintenance_contract, schedule_visits)
