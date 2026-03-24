from django.contrib import admin

from apps.teams.models import Team, TeamMember


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "branch", "coordinator", "is_active"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("branch", "coordinator")


@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = ["id", "team", "sales_rep"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("team", "sales_rep")
