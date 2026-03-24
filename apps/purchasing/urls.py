from django.urls import path
from rest_framework import routers

from apps.purchasing import views


router = routers.DefaultRouter()
router.register(r"suppliers", views.SupplierViewSet, basename="supplier")

urlpatterns = [
    *router.urls,
    path(r"suppliers-list/", views.SupplierView.as_view(), name="supplier-list"),
    path(
        r"suppliers/<int:supplier_id>/report/",
        views.SupplierReportView.as_view(),
        name="supplier-report",
    ),
    path(
        r"reports/suppliers/",
        views.SupplierExportView.as_view(),
        name="suppliers-export",
    ),
]
