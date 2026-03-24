from django.utils.translation import gettext_lazy as _
from django_filters import rest_framework as filters

from apps.clients.models import Client


class ClientFilter(filters.FilterSet):
    city = filters.CharFilter(field_name="city", lookup_expr="iexact")
    branch = filters.NumberFilter(
        field_name="branch",
        lookup_expr="exact",
        method="filter_by_branch",
        label=_("branch"),
    )

    class Meta:
        model = Client
        fields = ["source", "sales_rep", "city", "branch"]

    def filter_by_branch(self, queryset, name, value):
        return queryset.filter(sales_rep__branch=value)
