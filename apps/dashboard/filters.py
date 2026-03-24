import django_filters as filters

from apps.clients.models import Client
from apps.contracts.models import Contract, MaintenanceVisit
from apps.inventory.models import StockBalance, Transaction
from apps.payments.models import Payment
from apps.quotes.models import Quote


class ClientFilterSet(filters.FilterSet):
    from_date = filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    to_date = filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = Client
        fields = ["from_date", "to_date"]


class QuoteFilterSet(filters.FilterSet):
    from_date = filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    to_date = filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = Quote
        fields = ["from_date", "to_date"]


class ContractFilterSet(filters.FilterSet):
    from_date = filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    to_date = filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = Contract
        fields = ["from_date", "to_date"]


class TransactionFilterSet(filters.FilterSet):
    from_date = filters.DateFilter(field_name="date", lookup_expr="gte")
    to_date = filters.DateFilter(field_name="date", lookup_expr="lte")

    class Meta:
        model = Transaction
        fields = ["from_date", "to_date"]


class PaymentFilterSet(filters.FilterSet):
    from_date = filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    to_date = filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = Payment
        fields = ["from_date", "to_date"]


class StockBalanceFilterSet(filters.FilterSet):
    from_date = filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    to_date = filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = StockBalance
        fields = ["from_date", "to_date"]


class MaintenanceVisitFilterSet(filters.FilterSet):
    from_date = filters.DateFilter(field_name="visit_date", lookup_expr="gte")
    to_date = filters.DateFilter(field_name="visit_date", lookup_expr="lte")

    class Meta:
        model = MaintenanceVisit
        fields = ["from_date", "to_date"]
