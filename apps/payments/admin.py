from django.contrib import admin

from apps.payments.models import Installment, Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["id", "amount", "amount_words", "client", "contract", "installment"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "client", "contract", "installment"
        )


@admin.register(Installment)
class InstallmentAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "contract",
        "description",
        "percentage",
        "paid_amount",
        "is_closed",
        "order",
    ]
    list_filter = ["is_closed", "contract"]
    search_fields = ["contract__contract_number", "description"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("contract")
