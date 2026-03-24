from django.urls import path
from rest_framework import routers

from apps.elevators import views


router = routers.DefaultRouter()
router.register(r"elevators", views.ElevatorViewSet)

urlpatterns = [
    *router.urls,
    path(
        r"contracts/<int:contract_id>/elevators/",
        views.ContractElevatorView.as_view(),
        name="contract-elevator",
    ),
]
