from django.contrib import admin

from apps.clients.views import MaintenanceVisit
from apps.contracts.models import (
    District,
    Contract,
    ContractPhase,
    MaintenanceContract,
    ElevatorMaintenanceTransferAttachment,
    ElevatorMaintenanceTransferRequest,
    ScheduleVisit,
)


@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "contract_number",
        "signed",
        "client",
        "contract_value",
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("client")


@admin.register(MaintenanceContract)
class MaintenanceContractAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "contract",
        "maintenance_type",
        "value",
        "no_of_visits_per_year",
        "start_date",
        "end_date",
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("contract")


@admin.register(MaintenanceVisit)
class MaintenanceVisitAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "maintenance_contract",
        "client",
        "visit_type",
        "maintenance",
        "visit_date",
        "created_at",
        "pdf_file",
    ]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("maintenance_contract", "client", "maintenance")
        )


@admin.register(ScheduleVisit)
class ScheduleVisitAdmin(admin.ModelAdmin):
    list_display = [
        "id",
    ]

    def get_queryset(self, request):
        return super().get_queryset(request)


@admin.register(ElevatorMaintenanceTransferAttachment)
class ElevatorMaintenanceTransferAttachmentAdmin(admin.ModelAdmin):
    list_display = [
        "id",
    ]


@admin.register(ElevatorMaintenanceTransferRequest)
class ElevatorMaintenanceTransferRequestAdmin(admin.ModelAdmin):
    list_display = [
        "id",
    ]

    def get_queryset(self, request):
        return super().get_queryset(request)


@admin.register(ContractPhase)
class ContractPhaseAdmin(admin.ModelAdmin):
    list_display = ["id", "contract", "phase", "start_date", "end_date"]
    list_filter = ["phase"]
    search_fields = ["contract__contract_number"]
    raw_id_fields = ["contract"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("contract")


@admin.register(District)
class DistrictAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "region"]
    list_filter = ["region"]
    search_fields = ["name"]
    ordering = ["region", "name"]
