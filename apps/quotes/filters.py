from django.utils.translation import gettext_lazy as _
from django_filters import rest_framework as filters

from apps.quotes.models import Quote


class QuoteFilter(filters.FilterSet):
    sales_rep = filters.NumberFilter(method="filter_by_sales_rep")
    creating_date = filters.DateFromToRangeFilter()
    address = filters.CharFilter(lookup_expr="icontains")
    branch = filters.NumberFilter(label=_("branch"), method="filter_by_branch")

    class Meta:
        model = Quote
        fields = ["sales_rep", "creating_date", "address"]

    def filter_by_branch(self, queryset, name, value):
        return queryset.filter(client__sales_rep__branch=value)

    def filter_by_sales_rep(self, queryset, name, value):
        return queryset.filter(client__sales_rep__id=value)
