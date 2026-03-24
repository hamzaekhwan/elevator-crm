from django.contrib import admin

from apps.clients.models import Attachment, Client, ClientActivity, Reminder


@admin.register(Attachment)
class AttachmentAdmin(admin.ModelAdmin):
    list_display = ["id", "activity", "file"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("activity")


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ["id", "full_name_ar", "sales_rep", "source", "type"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("sales_rep")


@admin.register(ClientActivity)
class ClientActivityAdmin(admin.ModelAdmin):
    list_display = ["id", "client", "action", "created_at"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("client")


@admin.register(Reminder)
class ReminderAdmin(admin.ModelAdmin):
    list_display = ["id", "client", "date"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("client")
