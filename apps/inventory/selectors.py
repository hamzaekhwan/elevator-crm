from decimal import Decimal

from django.db.models import Avg, Case, DecimalField, F, Sum, When
from django.db.models.functions import Coalesce

from apps.inventory.models import BorrowStock, Product, StockBalance, Warehouse


def get_product_by_id(*, product_id: int) -> Product | None:
    return Product.objects.filter(id=product_id).first()


def get_warehouse_by_id(*, warehouse_id: int) -> Warehouse | None:
    return Warehouse.objects.filter(id=warehouse_id).first()


def get_stock_balance_list_by_warehouse_and_product(
    *, warehouse_id: int, product_id: int
):
    return StockBalance.objects.filter(warehouse_id=warehouse_id, product_id=product_id)


def get_total_quantity_of_product_in_stock(
    *, warehouse_id: int, product_id: int
) -> int:
    qs = StockBalance.objects.filter(warehouse_id=warehouse_id, product_id=product_id)
    qs = qs.aggregate(
        total_quantity=Coalesce(
            Sum(
                Case(
                    When(eu_quantity_at_insert__isnull=True, then=F("quantity")),
                    default=F("quantity") * F("eu_quantity_at_insert"),
                    output_field=DecimalField(max_digits=15, decimal_places=2),
                )
            ),
            Decimal("0"),
        )
    )
    return qs["total_quantity"]


def get_available_quantity_of_product_in_stock(*, warehouse_id: int, product_id: int):
    qs = StockBalance.objects.filter(warehouse_id=warehouse_id, product_id=product_id)
    return qs.annotate(
        available_quantity=Coalesce(
            Case(
                When(eu_quantity_at_insert__isnull=True, then=F("quantity")),
                default=F("quantity") * F("eu_quantity_at_insert"),
                output_field=DecimalField(max_digits=15, decimal_places=2),
            ),
            Decimal("0"),
        ),
    )


def get_available_quantity_of_product_in_borrow_stock(*, warehouse_id: int, product_id):
    qs = BorrowStock.objects.filter(warehouse_id=warehouse_id, product_id=product_id)
    return qs.annotate(
        available_quantity=Coalesce(
            Case(
                When(eu_quantity_at_borrow=0, then=F("borrow_quantity")),
                default=F("borrow_quantity") * F("eu_quantity_at_borrow"),
                output_field=DecimalField(max_digits=15, decimal_places=2),
            ),
            Decimal("0"),
        ),
    )


def get_avg_price_for_each_product(*, product_ids: set[int]):
    # Exclude zero prices from average calculation (FIFO pricing)
    qs = StockBalance.objects.filter(
        product_id__in=product_ids, avg_price__gt=0
    ).values("product_id")
    return qs.annotate(avg_price=Avg("avg_price"))
