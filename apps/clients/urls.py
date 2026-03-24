from django.urls import path
from rest_framework import routers

from apps.clients import views


router = routers.DefaultRouter()
router.register(r"clients", views.ClientViewSet, basename="client")
router.register(
    r"clients/(?P<client_pk>\d+)/activities",
    views.ClientActivityViewSet,
    basename="client-activity",
)
router.register(
    r"clients/(?P<client_pk>\d+)/reminders", views.ReminderViewSet, basename="reminder"
)


urlpatterns = [
    *router.urls,
    path(
        "reports/clients/",
        views.ClientExportView.as_view(),
        name="clients-export",
    ),
]
