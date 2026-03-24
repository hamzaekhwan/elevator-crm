from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.db import models
from django.db.models import Case, Count, DateField, F, Max, Min, QuerySet, Sum, When
from django.db.models.functions import TruncDay, TruncMonth, TruncWeek, TruncYear
from django_filters import FilterSet

from apps.clients.models import Client
from apps.contracts.models import (
    Contract,
    ContractStatus,
    MaintenanceVisit,
    MaintenanceVisitType,
)
from apps.inventory.models import Product, StockBalance, Transaction, TransactionItem
from apps.payments.models import Payment
from apps.quotes.models import Quote


TRUNC_FUNCTIONS = {
    "daily": TruncDay,
    "weekly": TruncWeek,
    "monthly": TruncMonth,
    "yearly": TruncYear,
}

LABEL_FORMAT = {
    "daily": lambda d: d.strftime("%Y-%m-%d"),
    "weekly": lambda d: f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}",
    "monthly": lambda d: d.strftime("%Y-%m"),
    "yearly": lambda d: str(d.year),
}


def _get_period_range(start: date, end: date, group_by: str) -> list[date]:
    """Generate a list of period dates between start and end based on grouping."""
    if group_by == "yearly":
        return [date(y, 1, 1) for y in range(start.year, end.year + 1)]

    if group_by == "monthly":
        result, cur = [], start.replace(day=1)
        while cur <= end:
            result.append(cur)
            cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        return result

    if group_by == "weekly":
        result, cur = [], start - timedelta(days=start.weekday())
        while cur <= end:
            result.append(cur)
            cur += timedelta(weeks=1)
        return result

    # Daily
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def client_list(
    *, filterset_class: type[FilterSet], **filter_params
) -> QuerySet[Client]:
    """Get filtered list of clients."""
    queryset = Client.objects.all()
    return filterset_class(filter_params, queryset).qs


def client_count(*, filterset_class: type[FilterSet], **filter_params) -> int:
    """Get count of clients."""
    return client_list(filterset_class=filterset_class, **filter_params).count()


def quote_list(*, filterset_class: type[FilterSet], **filter_params) -> QuerySet[Quote]:
    """Get filtered list of quotes."""
    queryset = Quote.objects.all()
    return filterset_class(filter_params, queryset).qs


def quote_count(*, filterset_class: type[FilterSet], **filter_params) -> int:
    """Get count of quotes."""
    return quote_list(filterset_class=filterset_class, **filter_params).count()


def contract_active_list(
    *, filterset_class: type[FilterSet], **filter_params
) -> QuerySet[Contract]:
    """Get filtered list of active contracts (excluding cleared, maintenance, pending)."""
    queryset = Contract.objects.exclude(
        status__in=[
            ContractStatus.CLEARED,
            ContractStatus.MAINTENANCE,
            ContractStatus.PENDING,
        ]
    ).all()
    return filterset_class(filter_params, queryset).qs


def contract_active_count(*, filterset_class: type[FilterSet], **filter_params) -> int:
    """Get count of active contracts."""
    return contract_active_list(
        filterset_class=filterset_class, **filter_params
    ).count()


def payment_list(
    *, filterset_class: type[FilterSet], **filter_params
) -> QuerySet[Payment]:
    """Get filtered list of payments."""
    queryset = Payment.objects.all()
    return filterset_class(filter_params, queryset).qs


def payment_total_amount(*, filterset_class: type[FilterSet], **filter_params) -> float:
    """Get total sum of payment amounts."""
    queryset = payment_list(filterset_class=filterset_class, **filter_params)
    amounts = queryset.values_list("amount", flat=True)
    return round(float(sum(amounts)), 2)


def client_city_distribution(
    *, filterset_class: type[FilterSet], **filter_params
) -> list[dict[str, Any]]:
    """Get distribution of clients by city."""
    all_cities = set(Client.objects.values_list("city", flat=True).distinct())
    queryset = client_list(filterset_class=filterset_class, **filter_params)
    city_counts = dict(
        queryset.values_list("city")
        .annotate(count=Count("id"))
        .values_list("city", "count")
    )
    return sorted(
        [{"city": city, "count": city_counts.get(city, 0)} for city in all_cities],
        key=lambda x: x["count"],
        reverse=True,
    )


def _get_date_range(
    *, from_date: date | None, to_date: date | None, model_queryset: QuerySet
) -> tuple[date, date]:
    """Get date range, using model min/max dates if not provided."""
    if from_date and to_date:
        return from_date, to_date

    # Determine date field based on model
    date_field = "created_at" if model_queryset.model == Contract else "payment_date"
    agg = model_queryset.aggregate(min_date=Min(date_field), max_date=Max(date_field))

    default_from = agg["min_date"].date() if agg["min_date"] else date.today()
    default_to = agg["max_date"].date() if agg["max_date"] else date.today()

    return from_date or default_from, to_date or default_to


def contract_list(
    *, filterset_class: type[FilterSet], **filter_params
) -> QuerySet[Contract]:
    """Get filtered list of contracts."""
    queryset = Contract.objects.all()
    return filterset_class(filter_params, queryset).qs


def contract_over_time(
    *, filterset_class: type[FilterSet], group_by: str = "monthly", **filter_params
) -> dict[str, list[Any]]:
    """Get contracts count over time grouped by specified period."""
    queryset = contract_list(filterset_class=filterset_class, **filter_params)

    trunc_fn = TRUNC_FUNCTIONS[group_by]
    count_map = dict(
        queryset.annotate(period=trunc_fn("created_at", output_field=DateField()))
        .values("period")
        .annotate(count=Count("id"))
        .values_list("period", "count")
    )

    from_date = filter_params.get("from_date")
    to_date = filter_params.get("to_date")
    from_date, to_date = _get_date_range(
        from_date=from_date, to_date=to_date, model_queryset=Contract.objects.all()
    )

    fmt = LABEL_FORMAT[group_by]
    periods = _get_period_range(from_date, to_date, group_by)
    return {
        "labels": [fmt(p) for p in periods],
        "values": [count_map.get(p, 0) for p in periods],
    }


def contract_by_status(
    *, filterset_class: type[FilterSet], **filter_params
) -> dict[str, list[Any]]:
    """Get contracts distribution by status."""
    queryset = contract_list(filterset_class=filterset_class, **filter_params)
    status_counts = dict(
        queryset.values("status")
        .annotate(count=Count("id"))
        .values_list("status", "count")
    )
    labels, values = [], []
    for value, label in ContractStatus.choices:
        labels.append(str(label))
        values.append(status_counts.get(value, 0))
    return {"labels": labels, "values": values}


def payment_amount_over_time(
    *, filterset_class: type[FilterSet], group_by: str = "monthly", **filter_params
) -> dict[str, list[Any]]:
    """Get payment amounts over time grouped by specified period."""
    queryset = payment_list(filterset_class=filterset_class, **filter_params)

    trunc_fn = TRUNC_FUNCTIONS[group_by]
    amount_map = dict(
        queryset.annotate(period=trunc_fn("payment_date", output_field=DateField()))
        .values("period")
        .annotate(total_amount=Sum("amount"))
        .values_list("period", "total_amount")
    )

    from_date = filter_params.get("from_date")
    to_date = filter_params.get("to_date")
    from_date, to_date = _get_date_range(
        from_date=from_date, to_date=to_date, model_queryset=Payment.objects.all()
    )

    fmt = LABEL_FORMAT[group_by]
    periods = _get_period_range(from_date, to_date, group_by)
    return {
        "labels": [fmt(p) for p in periods],
        "values": [float(amount_map.get(p, 0)) for p in periods],
    }


def transaction_list(
    *, filterset_class: type[FilterSet], **filter_params
) -> QuerySet[Transaction]:
    """Get filtered list of transactions."""
    queryset = Transaction.objects.all()
    return filterset_class(filter_params, queryset).qs


def product_exchange_count_top5(
    *, filterset_class, sort: str = "top", **filter_params
) -> list[dict]:
    all_products = Product.objects.all().values("id", "name")

    # 1. فلتر المعاملات أولاً (لأن الفلتر يفهم حقول Transaction)
    filtered_transactions = filterset_class(
        filter_params,
        Transaction.objects.filter(
            transaction_type=Transaction.TransactionType.EXCHANGE
        ),
    ).qs

    # 2. جيب العناصر المرتبطة بالمعاملات المفلترة فقط
    exchange_items = TransactionItem.objects.filter(
        transaction__in=filtered_transactions
    )

    # باقي الكود يفضل كما هو
    product_counts = dict(
        exchange_items.values("product")
        .annotate(count=Count("product"))
        .values_list("product", "count")
    )

    result = []
    for product in all_products:
        count = product_counts.get(product["id"], 0)
        result.append({"name": product["name"], "total_used_times": count})

    reverse = sort == "top"
    return sorted(result, key=lambda x: x["total_used_times"], reverse=reverse)[:5]


def product_quantity_status(
    *, filterset_class: type[FilterSet], status: str | None = None, **filter_params
) -> list[dict[str, Any]]:
    """Get product quantity status with gap-filling and optional status filter."""
    # Get all products for gap-filling
    all_products = Product.objects.all().values(
        "id", "name", "min_quantity", "max_quantity"
    )

    # Calculate total quantity for each product from StockBalance
    # If eu_quantity_at_insert is not null: quantity * eu_quantity_at_insert, else: quantity
    stock_balances = StockBalance.objects.all()

    # Apply filterset if provided
    stock_balances = filterset_class(filter_params, stock_balances).qs

    product_quantities = (
        stock_balances.annotate(
            calculated_quantity=Case(
                When(
                    eu_quantity_at_insert__isnull=False,
                    then=F("quantity") * F("eu_quantity_at_insert"),
                ),
                default=F("quantity"),
                output_field=models.DecimalField(max_digits=20, decimal_places=2),
            )
        )
        .values("product")
        .annotate(total_quantity=Sum("calculated_quantity"))
        .values_list("product", "total_quantity")
    )

    # Convert to dict for easy lookup
    quantity_map = dict(product_quantities)

    # Build result with gap-filling
    result = []
    for product in all_products:
        total_qty = quantity_map.get(product["id"], Decimal("0"))
        min_qty = product["min_quantity"]
        max_qty = product["max_quantity"]

        # Determine status
        if total_qty == 0:
            product_status = "out_of_stock"
        elif total_qty < min_qty:
            product_status = "low_stock"
        elif total_qty > max_qty:
            product_status = "high_stock"
        else:
            product_status = "normal"

        # Apply status filter if provided
        if status and product_status != status:
            continue

        result.append(
            {
                "id": product["id"],
                "product_name": product["name"],
                "status": product_status,
                "total_quantity": total_qty,
                "min_quantity": min_qty,
                "max_quantity": max_qty,
            }
        )

    # Sort by total_quantity descending and return top 5
    return sorted(result, key=lambda x: x["total_quantity"], reverse=True)[:5]


def maintenance_visits_over_time(
    *, filterset_class: type[FilterSet], group_by: str = "monthly", **filter_params
) -> dict[str, dict[str, list[Any]]]:
    """Get maintenance visits count by visit type over time grouped by specified period."""
    queryset = MaintenanceVisit.objects.all()
    queryset = filterset_class(filter_params, queryset).qs

    trunc_fn = TRUNC_FUNCTIONS[group_by]

    # Get counts by visit type and period
    visit_counts = (
        queryset.annotate(period=trunc_fn("visit_date", output_field=DateField()))
        .values("period", "visit_type")
        .annotate(count=Count("id"))
        .values_list("period", "visit_type", "count")
    )

    # Get date range for gap-filling
    from_date = filter_params.get("from_date")
    to_date = filter_params.get("to_date")

    if not from_date or not to_date:
        date_range = queryset.aggregate(
            min_date=Min("visit_date"), max_date=Max("visit_date")
        )
        from_date = from_date or date_range["min_date"] or date.today()
        to_date = to_date or date_range["max_date"] or date.today()

    fmt = LABEL_FORMAT[group_by]
    periods = _get_period_range(from_date, to_date, group_by)

    # Build result structure for each visit type
    result = {}
    visit_types = [choice[0] for choice in MaintenanceVisitType.choices]

    for visit_type in visit_types:
        # Create a map of period -> count for this visit type
        type_counts = {}
        for period, vt, count in visit_counts:
            if vt == visit_type:
                type_counts[period] = count

        # Fill gaps with zero counts
        result[visit_type] = {
            "labels": [fmt(p) for p in periods],
            "values": [type_counts.get(p, 0) for p in periods],
        }

    return result
