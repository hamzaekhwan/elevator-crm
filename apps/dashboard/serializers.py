from datetime import date

from rest_framework import serializers


class GeneralQueryParamsSerializer(serializers.Serializer):
    from_date = serializers.DateField(required=False)
    to_date = serializers.DateField(required=False)


class CityDistributionItemSerializer(serializers.Serializer):
    city = serializers.CharField()
    count = serializers.IntegerField()


class OverviewOutputSerializer(serializers.Serializer):
    total_clients_count = serializers.IntegerField()
    total_quotes_count = serializers.IntegerField()
    total_active_contracts_count = serializers.IntegerField()
    total_payments_amount = serializers.FloatField()
    city_distribution = CityDistributionItemSerializer(many=True)


class MetricsQueryParamsSerializer(serializers.Serializer):
    from_date = serializers.DateField(default=date.today)
    to_date = serializers.DateField(required=False)
    group_by = serializers.ChoiceField(
        choices=["daily", "weekly", "monthly", "yearly"],
        default="monthly",
    )


class TimeSeriesSerializer(serializers.Serializer):
    labels = serializers.ListField(child=serializers.CharField())
    values = serializers.ListField(child=serializers.FloatField())


class MaintenanceVisitTypeDataSerializer(serializers.Serializer):
    labels = serializers.ListField(child=serializers.CharField())
    values = serializers.ListField(child=serializers.IntegerField())


class MetricsOutputSerializer(serializers.Serializer):
    contracts_over_time = TimeSeriesSerializer()
    contracts_by_status = TimeSeriesSerializer()
    payment_amount_over_time = TimeSeriesSerializer()
    maintenance_visits_over_time = serializers.DictField(
        child=MaintenanceVisitTypeDataSerializer()
    )


class TopFiveQueryParamsSerializer(serializers.Serializer):
    from_date = serializers.DateField(required=False)
    to_date = serializers.DateField(required=False)
    status = serializers.ChoiceField(
        choices=["out_of_stock", "low_stock", "high_stock", "normal"],
        required=False,
    )
    sort = serializers.ChoiceField(  # أضف هاد
        choices=["top", "bottom"],
        default="top",
        required=False,
    )


class ProductExchangeCountItemSerializer(serializers.Serializer):
    name = serializers.CharField()
    total_used_times = serializers.IntegerField()


class ProductQuantityStatusItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    product_name = serializers.CharField()
    status = serializers.CharField()
    total_quantity = serializers.DecimalField(max_digits=20, decimal_places=2)
    min_quantity = serializers.DecimalField(max_digits=20, decimal_places=2)
    max_quantity = serializers.DecimalField(max_digits=20, decimal_places=2)


class TopFiveOutputSerializer(serializers.Serializer):
    top_exchange_products = ProductExchangeCountItemSerializer(many=True)
    product_quantity_status = ProductQuantityStatusItemSerializer(many=True)
