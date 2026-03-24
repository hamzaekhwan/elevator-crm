from decimal import Decimal

from django.db.models import Case, DecimalField, F, Q, Sum, When
from django.db.models.functions import Coalesce


TotalQuantityForProduct = Coalesce(
    Sum(
        Case(
            When(
                Q(stock_balances__eu_quantity_at_insert__isnull=True)
                | Q(stock_balances__eu_quantity_at_insert=0),
                then=F("stock_balances__quantity"),
            ),
            default=F("stock_balances__quantity")
            * F("stock_balances__eu_quantity_at_insert"),
            output_field=DecimalField(max_digits=15, decimal_places=2),
        )
    ),
    Decimal("0"),
)
