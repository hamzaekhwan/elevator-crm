from django.contrib import admin

from .models import (
    BorrowStock,
    Category,
    CombinedProduct,
    ExtraUnit,
    GeneralProduct,
    Product,
    StockBalance,
    Transaction,
    TransactionItem,
    Unit,
    Warehouse,
    WarehouseProduct,
)


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "updated_at",
        "is_active",
        "is_deleted",
        "deleted_at",
        "name",
        "address",
        "warehouse_type",
        "branch",
    )
    list_filter = (
        "created_at",
        "updated_at",
        "is_active",
        "is_deleted",
        "deleted_at",
        "branch",
    )
    raw_id_fields = ("products",)
    search_fields = ("name",)
    date_hierarchy = "created_at"


@admin.register(WarehouseProduct)
class WarehouseProductAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "updated_at", "warehouse", "product")
    list_filter = ("created_at", "updated_at", "warehouse", "product")
    date_hierarchy = "created_at"


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "updated_at", "name")
    list_filter = ("created_at", "updated_at")
    search_fields = ("name",)
    date_hierarchy = "created_at"


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "updated_at",
        "is_active",
        "name",
        "code",
        "product_type",
        "description",
        "min_quantity",
        "max_quantity",
        "category",
        "unit",
    )
    list_filter = (
        "created_at",
        "updated_at",
        "is_active",
        "category",
        "unit",
    )
    search_fields = ("name",)
    date_hierarchy = "created_at"


@admin.register(GeneralProduct)
class GeneralProductAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "updated_at",
        "is_active",
        "name",
        "code",
        "product_type",
        "description",
        "min_quantity",
        "max_quantity",
        "category",
        "unit",
    )
    list_filter = (
        "created_at",
        "updated_at",
        "is_active",
        "category",
        "unit",
    )
    search_fields = ("name",)
    date_hierarchy = "created_at"


@admin.register(CombinedProduct)
class CombinedProductAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "updated_at",
        "combined",
        "component",
        "quantity",
    )
    list_filter = ("created_at", "updated_at", "combined", "component")
    date_hierarchy = "created_at"


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "updated_at", "name")
    list_filter = ("created_at", "updated_at")
    search_fields = ("name",)
    date_hierarchy = "created_at"


@admin.register(ExtraUnit)
class ExtraUnitAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "updated_at",
        "product",
        "name",
        "quantity",
    )
    list_filter = ("created_at", "updated_at", "product")
    search_fields = ("name",)
    date_hierarchy = "created_at"


@admin.register(StockBalance)
class StockBalanceAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "updated_at",
        "quantity",
        "avg_price",
        "eu_quantity_at_insert",
        "invoice_number",
        "product",
        "warehouse",
        "extra_unit",
        "supplier",
    )
    list_filter = (
        "created_at",
        "updated_at",
        "product",
        "warehouse",
        "extra_unit",
        "supplier",
    )
    date_hierarchy = "created_at"


@admin.register(BorrowStock)
class BorrowStockAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "updated_at",
        "borrow_quantity",
        "eu_quantity_at_borrow",
        "avg_price",
        "product",
        "warehouse",
        "extra_unit",
        "technician",
        "transaction",
        "supplier",
    )
    list_filter = (
        "created_at",
        "updated_at",
        "product",
        "warehouse",
        "extra_unit",
        "technician",
        "transaction",
        "supplier",
    )
    date_hierarchy = "created_at"


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "updated_at",
        "transaction_type",
        "adjustment_type",
        "reference_number",
        "date",
        "note",
        "invoice_number",
        "technician",
        "created_by",
        "source_warehouse",
        "target_warehouse",
        "linked_transaction",
        "supplier",
        "client",
        "contract",
    )
    list_filter = (
        "created_at",
        "updated_at",
        "date",
        "technician",
        "created_by",
        "source_warehouse",
        "target_warehouse",
        "linked_transaction",
        "supplier",
        "client",
        "contract",
    )
    raw_id_fields = ("elevators",)
    date_hierarchy = "created_at"


@admin.register(TransactionItem)
class TransactionItemAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "created_at",
        "updated_at",
        "quantity",
        "eu_quantity_at_insert",
        "transaction",
        "product",
        "extra_unit",
    )
    list_filter = (
        "created_at",
        "updated_at",
        "transaction",
        "product",
        "extra_unit",
    )
    date_hierarchy = "created_at"
