from django.contrib import admin

from apps.quotes.models import Quote


@admin.register(Quote)
class QuoteAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "client",
        "quote_number",
        "address",
        "project_type",
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("client")
