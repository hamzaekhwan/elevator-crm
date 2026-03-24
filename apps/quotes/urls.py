from django.urls import path
from rest_framework import routers

from apps.quotes import views


router = routers.DefaultRouter()
router.register(r"quotes", views.QuoteViewSet, basename="quote")
router.register(
    r"clients/(?P<client_pk>\d+)/quotes",
    views.ClientQuoteViewSet,
    basename="client-quote",
)


urlpatterns = [
    *router.urls,
    path("quotes/<int:pk>/download-pdf/", views.download_pdf, name="download_pdf"),
    path(
        "reports/quotes/",
        views.QuoteExportView.as_view(),
        name="quotes-export",
    ),
]
