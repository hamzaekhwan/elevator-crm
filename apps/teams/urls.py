from django.urls import path
from rest_framework import routers

from apps.teams import views


router = routers.DefaultRouter()
router.register(r"teams", views.TeamViewSet)
router.register(
    r"teams/(?P<team_pk>\d+)/members",
    views.TeamMemberViewSet,
    basename="team-member",
)


urlpatterns = [
    *router.urls,
    path(
        "reports/teams/",
        views.TeamExportView.as_view(),
        name="teams-export",
    ),
]
