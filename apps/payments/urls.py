from django.urls import path
from rest_framework import routers

from apps.payments import views


router = routers.DefaultRouter()
router.register(r"payments", views.PaymentViewSet, basename="payment")
router.register(r"installments", views.InstallmentViewSet, basename="installment")

urlpatterns = [
    *router.urls,
    path(
        r"payments/<int:pk>/download-pdf/",
        views.download_pdf,
        name="download-payment-pdf",
    ),
]
