from django.urls import path
from rest_framework import routers

from apps.contracts import views
from apps.payments.views import ContractInstallmentViewSet


router = routers.DefaultRouter()
router.register(r"contracts", views.ContractViewSet, basename="contract")
router.register(
    r"pre-maintenance-contracts",
    views.PreMaintenanceContractViewSet,
    basename="pre-maintenance-contract",
)
router.register(
    r"maintenance-contracts",
    views.MaintenanceContractViewSet,
    basename="maintenance-contract",
)
router.register(
    r"manufacturing-requests",
    views.ManufacturingRequestViewSet,
    basename="manufacturing-request",
)
router.register(
    r"stage-transitions",
    views.AllStageTransitionsViewSet,
    basename="all-stage-transitions",
)
router.register(
    r"stage-contracts",
    views.StageContractViewSet,
    basename="stage-contract",
)

router.register(
    r"maintenance-contracts-new",
    views.NewMaintenanceContractViewSet,
    basename="maintenance-contract-new",
)
router.register(
    r"maintenance-contracts-overdue",
    views.OverdueMaintenanceContractViewSet,
    basename="maintenance-contract-overdue",
)
router.register(
    r"maintenance-contracts-external",
    views.ExternalMaintenanceContractViewSet,
    basename="maintenance-contract-external",
)
router.register(
    r"maintenance-user-contracts",
    views.MaintenanceUserContractViewSet,
    basename="maintenance-user-contract",
)
router.register(r"visits", views.MaintenanceVisitViewSet, basename="maintenance-visit")
router.register(
    r"contracts-by-client/(?P<client_pk>\d+)",
    views.ContractByClientViewSet,
    basename="contract-by-client",
)
router.register(
    r"contracts/(?P<contract_pk>\d+)/maintenance",
    views.MaintenanceContractCreateViewSet,
    basename="maintenance-contract-create",
)
router.register(
    r"contracts/(?P<contract_pk>\d+)/notes",
    views.ContractNoteViewSet,
    basename="contract-note",
)
router.register(
    r"contracts/(?P<contract_pk>\d+)/stage-transitions",
    views.StageTransitionRequestViewSet,
    basename="stage-transition",
)
router.register(
    r"contracts/(?P<contract_pk>\d+)/reminders",
    views.ContractReminderViewSet,
    basename="contract-reminders",
)
router.register(
    r"maintenance-contracts/(?P<maintenance_contract_pk>\d+)/visits",
    views.MaintenanceVisitCreateViewSet,
    basename="maintenance-visit-create",
)
router.register(
    r"maintenance-contracts/(?P<maintenance_contract_pk>\d+)/schedule-visits",
    views.ScheduleVisitViewSet,
    basename="maintenance-schedule-visit",
)
router.register(
    r"maintenance-contracts/(?P<maintenance_contract_pk>\d+)/notes",
    views.MaintenanceContractNoteViewSet,
    basename="maintenance-contract-note",
)
router.register(r"cost-center", views.CostCenterViewSet, basename="cost-center")
router.register(
    r"cleared-contracts",
    views.ClearedContractViewSet,
    basename="cleared-contract",
)
router.register(
    r"contracts/(?P<contract_pk>\d+)/exchange-transactions",
    views.ContractExchangeTransactionViewSet,
    basename="contract-exchange-transaction",
)
router.register(
    r"contracts/(?P<contract_pk>\d+)/installments",
    ContractInstallmentViewSet,
    basename="contract-installment",
)

router.register(
    r"contracts/(?P<contract_pk>\d+)/transfer-requests",
    views.ElevatorMaintenanceTransferRequestViewSet,
    basename="elevator-transfer-request",
)

router.register(
    r"maintenance-transfer-requests",
    views.AllTransferRequestsViewSet,
    basename="all-transfer-requests",
)


urlpatterns = [
    # ✅ المدن والمناطق والأحياء — قبل الراوتر
    path(
        "maintenance-contracts/cities-regions-districts/",
        views.cities_regions_districts,
        name="cities-regions-districts",
    ),
    path(
        "maintenance-contracts/regions/<str:region_name>/districts/",
        views.region_districts,
        name="maintenance-region-districts",
    ),
    # ✅ الراوتر
    *router.urls,
    # ✅ زيارات الفني
    path(
        "technician/visits/",
        views.TechnicianVisitListView.as_view(),
        name="technician-visits",
    ),
    # ✅ باقي الـ paths
    path(
        "contracts/<int:pk>/download-pdf/",
        views.download_pdf,
        name="download_pdf_contract",
    ),
    path(
        "reports/cost-center/",
        views.CostCenterReportView.as_view(),
        name="cost-center-report",
    ),
    path(
        "reports/maintenance-contracts/",
        views.MaintenanceContractExportView.as_view(),
        name="maintenance-contracts-export",
    ),
    path(
        "reports/overdue-maintenance-contracts/",
        views.OverdueMaintenanceContractExportView.as_view(),
        name="overdue-maintenance-contracts-export",
    ),
    path(
        "reports/schedule-visits/",
        views.ScheduleVisitsReportView.as_view(),
        name="schedule-visits-report",
    ),
    path(
        "reports/completion-visits/",
        views.CompletionVisitsReportView.as_view(),
        name="completion-visits-report",
    ),
    path(
        "reports/contracts/",
        views.ContractExportView.as_view(),
        name="contracts-export",
    ),
    path(
        "sales-rep/unread-counts/",
        views.UnreadAndPendingCountsView.as_view(),
        name="sales-rep-unread-counts",
    ),
    path(
        "contracts/<int:contract_id>/available-elevators-for-maintenance/",
        views.AvailableElevatorsForMaintenanceView.as_view(),
        name="available-elevators-for-maintenance",
    ),
]
