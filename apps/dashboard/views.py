from rest_framework import views
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.dashboard import filters, selectors
from apps.dashboard.serializers import (
    GeneralQueryParamsSerializer,
    MetricsOutputSerializer,
    MetricsQueryParamsSerializer,
    OverviewOutputSerializer,
    TopFiveOutputSerializer,
    TopFiveQueryParamsSerializer,
)


class OverviewApi(views.APIView):
    # permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        query_params = GeneralQueryParamsSerializer(data=request.query_params)
        query_params.is_valid(raise_exception=True)
        overview_data = {
            "total_clients_count": selectors.client_count(
                filterset_class=filters.ClientFilterSet, **query_params.validated_data
            ),
            "total_quotes_count": selectors.quote_count(
                filterset_class=filters.QuoteFilterSet, **query_params.validated_data
            ),
            "total_active_contracts_count": selectors.contract_active_count(
                filterset_class=filters.ContractFilterSet, **query_params.validated_data
            ),
            "total_payments_amount": selectors.payment_total_amount(
                filterset_class=filters.PaymentFilterSet, **query_params.validated_data
            ),
            "city_distribution": selectors.client_city_distribution(
                filterset_class=filters.ClientFilterSet, **query_params.validated_data
            ),
        }
        serializer = OverviewOutputSerializer(overview_data)
        return Response(serializer.data)


class MetricsApi(views.APIView):
    # permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        query_params = MetricsQueryParamsSerializer(data=request.query_params)
        query_params.is_valid(raise_exception=True)
        validated = query_params.validated_data
        group_by = validated.pop("group_by")
        metrics_data = {
            "contracts_over_time": selectors.contract_over_time(
                filterset_class=filters.ContractFilterSet,
                group_by=group_by,
                **validated,
            ),
            "contracts_by_status": selectors.contract_by_status(
                filterset_class=filters.ContractFilterSet, **validated
            ),
            "payment_amount_over_time": selectors.payment_amount_over_time(
                filterset_class=filters.PaymentFilterSet,
                group_by=group_by,
                **validated,
            ),
            "maintenance_visits_over_time": selectors.maintenance_visits_over_time(
                filterset_class=filters.MaintenanceVisitFilterSet,
                group_by=group_by,
                **validated,
            ),
        }
        serializer = MetricsOutputSerializer(metrics_data)
        return Response(serializer.data)


class TopFiveApi(views.APIView):
    # permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        query_params = TopFiveQueryParamsSerializer(data=request.query_params)
        query_params.is_valid(raise_exception=True)
        validated = query_params.validated_data

        sort = validated.pop("sort", "top")

        top_five_data = {
            "top_exchange_products": selectors.product_exchange_count_top5(
                filterset_class=filters.TransactionFilterSet,
                sort=sort,
                **validated,
            ),
            "product_quantity_status": selectors.product_quantity_status(
                filterset_class=filters.StockBalanceFilterSet, **validated
            ),
        }

        serializer = TopFiveOutputSerializer(top_five_data)
        return Response(serializer.data)
