from django.urls import path
from rest_framework import routers
from rest_framework_simplejwt import views as jwt_views

from apps.authentication import views


router = routers.DefaultRouter()
router.register(r"users", views.UserViewSet)
router.register(r"branches", views.BranchViewSet)
router.register(r"sales-coords", views.SalesCoordViewSet, basename="sales-coord")
router.register(r"sales-reps", views.SalesRepViewSet, basename="sales-rep")
router.register(r"maintenance", views.MaintenanceViewSet, basename="maintenance")
router.register(r"technicians", views.TechnicianViewSet, basename="technician")
router.register(
    r"sub-warehouse-managers",
    views.SubWarehouseManagerViewSet,
    basename="sub-warehouse-manager",
)

urlpatterns = [
    path(r"login/", jwt_views.TokenObtainPairView.as_view(), name="login"),
    path(r"login/refresh/", jwt_views.TokenRefreshView.as_view(), name="refresh_token"),
    path(r"logout/", jwt_views.TokenBlacklistView.as_view(), name="logout"),
    *router.urls,
    path(
        "reports/users/",
        views.UserExportView.as_view(),
        name="users-export",
    ),
]
