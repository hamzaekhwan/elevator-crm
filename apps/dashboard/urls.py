from django.urls import path

from apps.dashboard import documented


urlpatterns = [
    path(
        r"dashboard/overview/",
        documented.DocumentedOverviewApi.as_view(),
        name="dashboard-overview",
    ),
    path(
        r"dashboard/metrics/",
        documented.DocumentedMetricsApi.as_view(),
        name="dashboard-metrics",
    ),
    path(
        r"dashboard/top-five/",
        documented.DocumentedTopFiveApi.as_view(),
        name="dashboard-top-five",
    ),
]
