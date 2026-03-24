from django.contrib import admin

from apps.elevators.models import Elevator


@admin.register(Elevator)
class ElevatorAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "elevator_no",
        "created_at",
        "updated_at",
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("contract")
