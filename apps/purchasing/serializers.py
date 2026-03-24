from rest_framework import serializers

from apps.purchasing.models import Supplier


class SimpleSupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ["id", "name"]


class BaseSupplierSerializer(SimpleSupplierSerializer):
    class Meta(SimpleSupplierSerializer.Meta):
        fields = [*SimpleSupplierSerializer.Meta.fields, "phone_number"]


class SupplierListSerializer(BaseSupplierSerializer):
    phone_number = serializers.SerializerMethodField()

    class Meta(BaseSupplierSerializer.Meta):
        fields = [*BaseSupplierSerializer.Meta.fields, "is_active"]

    def get_phone_number(self, supplier):
        return supplier.phone_number or ""


class SupplierCreateSerializer(BaseSupplierSerializer):
    class Meta(BaseSupplierSerializer.Meta):
        pass


class SupplierUpdateSerializer(BaseSupplierSerializer):
    class Meta(BaseSupplierSerializer.Meta):
        fields = [*BaseSupplierSerializer.Meta.fields, "is_active"]


class SupplierRetrieveSerializer(SupplierListSerializer):
    class Meta(SupplierListSerializer.Meta):
        fields = [*SupplierListSerializer.Meta.fields, "created_at", "updated_at"]
