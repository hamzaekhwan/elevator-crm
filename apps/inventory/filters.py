from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django_filters import rest_framework as filters
from django_filters import BaseInFilter, NumberFilter, CharFilter

from apps.inventory.models import Product, Transaction, Warehouse


# ==================== Custom Filters ====================


class NumberInFilter(BaseInFilter, NumberFilter):
    pass


class CharInFilter(BaseInFilter, CharFilter):
    pass


# ==================== Filter Sets ====================


class WarehouseFilter(filters.FilterSet):
    created_at = filters.DateFromToRangeFilter(label=_("created at"))

    class Meta:
        model = Warehouse
        fields = ["warehouse_type", "is_active", "created_at"]


class ProductFilter(filters.FilterSet):
    created_at = filters.DateFromToRangeFilter(label=_("created at"))
    min_quantity = filters.RangeFilter()
    max_quantity = filters.RangeFilter()

    # فلترة على أكثر من category
    category = NumberInFilter(field_name="category", lookup_expr="in")

    stock_status = filters.ChoiceFilter(
        label=_("stock status"),
        choices=[
            ("out_of_stock", _("Out of Stock (Zero)")),
            ("below_min", _("Below Minimum")),
            ("above_max", _("Above Maximum")),
            ("normal", _("Normal Range")),
        ],
        method="filter_by_stock_status",
    )

    class Meta:
        model = Product
        fields = [
            "product_type",
            "is_active",
            "category",
            "created_at",
            "min_quantity",
            "max_quantity",
            "stock_status",
        ]

    def filter_by_stock_status(self, queryset, name, value):
        """
        Filter products by stock status based on quantity_status annotation
        - out_of_stock: quantity_status = 0 (الكمية صفر)
        - below_min: quantity_status = 1 (تحت الحد الأدنى)
        - above_max: quantity_status = 2 (فوق الحد الأعلى)
        - normal: quantity_status = 3 (ضمن المجال الطبيعي)
        """
        if value == "out_of_stock":
            return queryset.filter(quantity_status=0)
        elif value == "below_min":
            return queryset.filter(quantity_status=1)
        elif value == "above_max":
            return queryset.filter(quantity_status=2)
        elif value == "normal":
            return queryset.filter(quantity_status=3)
        return queryset


class WarehouseProductFilter(filters.FilterSet):
    class Meta:
        model = Product
        fields = ["category", "product_type"]


class TransactionFilter(filters.FilterSet):
    date = filters.DateFromToRangeFilter()

    # فلترة على أكثر من نوع حركة
    transaction_type = CharInFilter(
        field_name="transaction_type",
        lookup_expr="in",
        label=_("transaction type"),
    )

    technician = filters.NumberFilter()

    # فلترة على أكثر من مستودع
    warehouse = NumberInFilter(
        label=_("warehouse"),
        method="filter_by_warehouse",
    )

    class Meta:
        model = Transaction
        fields = ["date", "transaction_type", "technician", "warehouse"]

    def filter_by_warehouse(self, queryset, name, value):
        """
        Filter by warehouse - matches either source or target warehouse
        value: list of warehouse IDs like [1, 2, 3]
        """
        if value:
            return queryset.filter(
                Q(source_warehouse__in=value) | Q(target_warehouse__in=value)
            )
        return queryset
