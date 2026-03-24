from datetime import datetime

from django.http import HttpResponse
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.teams.models import Team, TeamMember
from apps.teams.report_services import ExcelTeamExportGenerator, TeamExportService
from apps.teams.serializers import (
    TeamCreateSerializer,
    TeamDetailSerializer,
    TeamListSerializer,
    TeamMemberCreateSerializer,
    TeamMemberSerializer,
    TeamUpdateSerializer,
)


class TeamViewSet(viewsets.ModelViewSet):
    queryset = Team.objects.select_related("branch", "coordinator").all()
    filterset_fields = ["is_active"]
    search_fields = ["name", "coordinator__full_name"]

    def get_queryset(self):
        qs = Team.objects.select_related("branch", "coordinator")
        user = self.request.user

        # 🔒 فلترة حسب دور المستخدم
        if user.is_sales_coord:
            # منسق المبيعات يرى فقط فريقه
            qs = qs.filter(coordinator=user)
        elif user.is_sales_rep:
            # مندوب المبيعات يرى فقط الفريق المنتمي إليه
            qs = qs.filter(members__sales_rep=user)
        # الأدمن يرى كل الفرق (لا حاجة لفلتر)

        # Add contract value annotation for list and retrieve
        if self.action in ["list", "retrieve"]:
            qs = qs.with_contract_values()

        if self.action == "retrieve":
            qs = qs.prefetch_related(
                "members__sales_rep",
                "members__sales_rep__clients",
                "members__sales_rep__clients__contracts__phases",
            )

        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return TeamListSerializer
        if self.action == "retrieve":
            return TeamDetailSerializer
        if self.action == "create":
            return TeamCreateSerializer
        return TeamUpdateSerializer


class TeamMemberViewSet(
    mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    pagination_class = None

    def get_queryset(self):
        return TeamMember.objects.select_related("sales_rep").filter(
            team_id=self.kwargs["team_pk"]
        )

    def get_serializer_class(self):
        if self.action == "list":
            return TeamMemberSerializer
        return TeamMemberCreateSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["team_id"] = self.kwargs["team_pk"]
        return context

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {"message": _("Team members added successfully.")}, status.HTTP_201_CREATED
        )


class TeamExportView(APIView):
    """
    Excel export endpoint for teams.
    Exports team data with coordinator and branch information.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Teams Export",
        description="Generate Excel export of teams. Send team IDs in request body. Empty array exports all teams.",
        tags=["Reports - Teams"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Array of team IDs to export. Empty array = export all teams",
                        "example": [1, 2, 3],
                    }
                },
                "required": ["ids"],
            }
        },
        responses={
            200: {
                "description": "Excel file with teams data",
                "content": {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def post(self, request: Request, *args, **kwargs) -> HttpResponse:
        """Export teams to Excel based on provided IDs"""
        try:
            ids = request.data.get("ids", [])

            if not isinstance(ids, list):
                return HttpResponse(
                    "Invalid request: 'ids' must be an array",
                    status=400,
                    content_type="text/plain",
                )

            queryset = Team.objects.all()

            if ids:
                queryset = queryset.filter(id__in=ids)

            report_data = TeamExportService.get_teams_export(queryset)
            generator = ExcelTeamExportGenerator(report_data)
            excel_bytes = generator.generate()

            timestamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
            filename = f"teams_export_{timestamp}.xlsx"

            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            return HttpResponse(
                f"Error generating report: {e!s}",
                status=500,
                content_type="text/plain",
            )
