from typing import Any

from django.apps import apps
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.core.serializers import BranchSerializer, EmployeeSerializer
from apps.core.utils import as_key_value
from apps.inventory.models import (
    Category,
    CombinedProduct,
    ExtraUnit,
    Product,
    ProductType,
    StockBalance,
    Transaction,
    Unit,
    Warehouse,
    WarehouseProduct,
    WarehouseType,
)


class SimpleWarehouseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Warehouse
        fields = ["id", "name"]


class TransactionListSerializer(serializers.ModelSerializer):
    source_warehouse = SimpleWarehouseSerializer(read_only=True)
    target_warehouse = SimpleWarehouseSerializer(read_only=True)
    transaction_type = serializers.SerializerMethodField()
    technician = EmployeeSerializer(read_only=True)

    class Meta:
        model = Transaction
        fields = [
            "id",
            "reference_number",
            "transaction_type",
            "source_warehouse",
            "target_warehouse",
            "technician",
            "date",
            "note",
            "invoice_number",
            "linked_transaction",
        ]

    def get_transaction_type(self, obj):
        return as_key_value(obj.TransactionType(obj.transaction_type))


class TransactionRetrieveSerializer(TransactionListSerializer):
    class Meta(TransactionListSerializer.Meta):
        fields = [
            *TransactionListSerializer.Meta.fields,
            "created_at",
            "updated_at",
            "note",
        ]


class BaseWarehouseSerializer(SimpleWarehouseSerializer):
    class Meta(SimpleWarehouseSerializer.Meta):
        fields = [
            *SimpleWarehouseSerializer.Meta.fields,
            "address",
            "warehouse_type",
            "branch",
            "manager",
        ]


class WarehouseListSerializer(BaseWarehouseSerializer):
    warehouse_type = serializers.SerializerMethodField()
    branch = BranchSerializer(read_only=True)
    manager = EmployeeSerializer(read_only=True)

    class Meta(BaseWarehouseSerializer.Meta):
        fields = [*BaseWarehouseSerializer.Meta.fields, "is_active"]

    def get_warehouse_type(self, warehouse):
        return as_key_value(WarehouseType(warehouse.warehouse_type))


class WarehouseCreateSerializer(BaseWarehouseSerializer):
    class Meta(BaseWarehouseSerializer.Meta):
        fields = [*BaseWarehouseSerializer.Meta.fields, "branch"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        type = attrs.get("warehouse_type")
        branch = attrs.get("branch")

        if type == WarehouseType.SUB and not branch:
            raise serializers.ValidationError(
                {"branch": _("Branch is required for sub warehouse.")}
            )

        return attrs


class WarehouseUpdateSerializer(BaseWarehouseSerializer):
    class Meta(BaseWarehouseSerializer.Meta):
        fields = [*BaseWarehouseSerializer.Meta.fields, "is_active"]


class WarehouseRetrieveSerializer(WarehouseListSerializer):
    total_transactions = serializers.IntegerField(read_only=True)
    total_products = serializers.IntegerField(read_only=True)

    class Meta(WarehouseListSerializer.Meta):
        fields = [
            *WarehouseListSerializer.Meta.fields,
            "created_at",
            "updated_at",
            "total_transactions",
            "total_products",
        ]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name"]


class UnitSeriallizer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ["id", "name"]


class ExtraUnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExtraUnit
        fields = ["id", "name", "quantity"]


class WarehouseProductListSerializer(serializers.ModelSerializer):
    warehouse = SimpleWarehouseSerializer(read_only=True)
    total_quantity = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)

    class Meta:
        model = WarehouseProduct
        fields = ["warehouse", "total_quantity"]


class SimpleProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ["id", "name", "code"]


class BaseCombinedProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = CombinedProduct
        fields = ["id", "component", "quantity"]


class CombinedProductListSerializer(BaseCombinedProductSerializer):
    component = SimpleProductSerializer(read_only=True)

    class Meta(BaseCombinedProductSerializer.Meta):
        pass


class CombinedProductMutationSerializer(serializers.ModelSerializer):
    component_id = serializers.IntegerField()

    class Meta:
        model = CombinedProduct
        fields = ["component_id", "quantity"]


class StockBalanceSerializer(serializers.ModelSerializer):
    base_unit = serializers.SerializerMethodField()
    warehouse = SimpleWarehouseSerializer(read_only=True)
    extra_unit = ExtraUnitSerializer(read_only=True)

    class Meta:
        model = StockBalance
        fields = ["id", "quantity", "warehouse", "base_unit", "extra_unit", "invoice_number"]

    def get_base_unit(self, stock_balance):
        if not stock_balance.extra_unit:
            return stock_balance.product.unit.name
        return None


class BaseProductSerializer(SimpleProductSerializer):
    class Meta(SimpleProductSerializer.Meta):
        fields = [
            *SimpleProductSerializer.Meta.fields,
            "description",
            "min_quantity",
            "max_quantity",
            "category",
            "unit",
            "product_type",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        min_quantity = attrs.get("min_quantity")
        max_quantity = attrs.get("max_quantity")

        if min_quantity > max_quantity:
            raise serializers.ValidationError(
                {"max_quantity": _("min quantity cannot be greater than max quantity.")}
            )

        return attrs


class ProductListSerializer(BaseProductSerializer):
    product_type = serializers.SerializerMethodField()
    category = CategorySerializer(read_only=True)
    unit = UnitSeriallizer(read_only=True)
    total_quantity = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    total_main_warehouse_quantity = serializers.DecimalField(
        max_digits=15, decimal_places=2, read_only=True, required=False
    )
    quantity_status = serializers.SerializerMethodField(required=False)

    class Meta(BaseProductSerializer.Meta):
        fields = [
            *BaseProductSerializer.Meta.fields,
            "is_active",
            "total_quantity",
            "total_main_warehouse_quantity",
            "quantity_status",
        ]

    def get_product_type(self, product):
        return as_key_value(ProductType(product.product_type))

    def get_quantity_status(self, product):
        """
        Determine quantity status based on total_main_warehouse_quantity and min/max quantity.
        Returns: 'out_of_stock', 'low_stock', 'high_stock', or 'normal'
        """
        total_main = getattr(product, "total_main_warehouse_quantity", 0)
        min_qty = product.min_quantity
        max_qty = product.max_quantity

        if total_main == 0:
            return "out_of_stock"
        if total_main < min_qty:
            return "low_stock"
        if total_main > max_qty:
            return "high_stock"
        return "normal"

    def to_representation(self, instance):
        """Hide total_main_warehouse_quantity and quantity_status if product is not in MAIN warehouse"""
        data = super().to_representation(instance)
        total_main = data.get("total_main_warehouse_quantity", 0)

        # إذا المنتج مش موجود في MAIN warehouse، احذف الحقول المتعلقة
        if total_main == 0:
            data.pop("total_main_warehouse_quantity", None)
            data.pop("quantity_status", None)

        return data


class ProductCreateSerializer(BaseProductSerializer):
    class Meta(BaseProductSerializer.Meta):
        pass


class ProductUpdateSerializer(BaseProductSerializer):
    class Meta(BaseProductSerializer.Meta):
        fields = [*BaseProductSerializer.Meta.fields[:-1], "is_active"]


class ProductRetrieveSerializer(ProductListSerializer):
    components = CombinedProductListSerializer(many=True, read_only=True)
    extra_units = ExtraUnitSerializer(many=True, read_only=True)
    total_quantity = serializers.IntegerField(read_only=True)
    warehouses = WarehouseProductListSerializer(many=True, read_only=True)

    class Meta(ProductListSerializer.Meta):
        fields = [
            *ProductListSerializer.Meta.fields,
            "created_at",
            "updated_at",
            "components",
            "extra_units",
            "total_quantity",
            "warehouses",
        ]


class ProductWithExtraUnitSerializer(serializers.ModelSerializer):
    extra_units = ExtraUnitSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = ["id", "name", "code", "extra_units"]


class WarehouseProductSerializer(serializers.ModelSerializer):
    category = CategorySerializer(read_only=True)
    unit = UnitSeriallizer(read_only=True)
    extra_units = ExtraUnitSerializer(many=True, read_only=True)
    product_type = serializers.SerializerMethodField()
    total_quantity = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    total_borrow_quantity = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True, required=False)

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "code",
            "unit",
            "product_type",
            "category",
            "extra_units",
            "total_quantity",
            "total_borrow_quantity",
        ]

    def get_product_type(self, product):
        return as_key_value(ProductType(product.product_type))

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        # Only include total_borrow_quantity if it's a tool warehouse
        is_tool_warehouse = self.context.get("is_tool_warehouse", False)
        if not is_tool_warehouse:
            representation.pop("total_borrow_quantity", None)
        return representation


class StockBalanceProduct(serializers.Serializer):
    id = serializers.IntegerField(required=True)
    quantity = serializers.IntegerField(required=True, min_value=1)
    avg_price = serializers.DecimalField(
        required=True, max_digits=10, decimal_places=2, min_value=1
    )
    extra_unit_id = serializers.IntegerField(required=False, allow_null=True)


class StockBalanceCreateSerializer(serializers.Serializer):
    products = StockBalanceProduct(many=True, required=True)
    supplier_id = serializers.IntegerField(required=False, allow_null=True)
    note = serializers.CharField(allow_blank=True, allow_null=True)
    invoice_number = serializers.CharField(max_length=30, required=False, allow_blank=True, allow_null=True)
    date = serializers.DateField()

    def validate_date(self, value):
        if value > timezone.now().date():
            raise serializers.ValidationError(_("Date cannot be in the future."))
        return value


class TransactionProductListSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=True)
    quantity = serializers.IntegerField(required=True, min_value=1)
    extra_unit_id = serializers.IntegerField(required=True, allow_null=True)


class TransactionItemSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=True)
    quantity = serializers.IntegerField(required=True, min_value=1)
    extra_unit_id = serializers.IntegerField(required=True, allow_null=True)


class AdjustmentTransactionItemSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=True)
    quantity = serializers.IntegerField(required=True, min_value=1)


class OutInTransactionInputSerializer(serializers.Serializer):
    #
    date = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True)
    invoice_number = serializers.CharField(max_length=30, required=False, allow_blank=True, allow_null=True)

    #
    source_warehouse_id = serializers.IntegerField(allow_null=True)
    target_warehouse_id = serializers.IntegerField(allow_null=True)

    #
    items = TransactionItemSerializer(many=True, required=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        source_warehouse_id = attrs.get("source_warehouse_id")
        target_warehouse_id = attrs.get("target_warehouse_id")

        if not source_warehouse_id and not target_warehouse_id:
            raise serializers.ValidationError(
                _("Source or target warehouse is required.")
            )

        return attrs

    def validate_date(self, value):
        if value > timezone.now().date():
            raise serializers.ValidationError(_("Date cannot be in the future."))
        return value


class BorrowTransactionInputSerializer(serializers.Serializer):
    date = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True)
    invoice_number = serializers.CharField(max_length=30, required=False, allow_blank=True, allow_null=True)

    source_warehouse_id = serializers.IntegerField()
    technician_id = serializers.IntegerField()

    items = TransactionItemSerializer(many=True, required=True)

    def validate_date(self, value):
        if value > timezone.now().date():
            raise serializers.ValidationError(_("Date cannot be in the future."))
        return value


class ReturnTransactionInputSerializer(serializers.Serializer):
    date = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True)
    invoice_number = serializers.CharField(max_length=30, required=False, allow_blank=True, allow_null=True)

    warehouse_id = serializers.IntegerField()
    technician_id = serializers.IntegerField()

    items = TransactionItemSerializer(many=True, required=True)

    def validate_date(self, value):
        if value > timezone.now().date():
            raise serializers.ValidationError(_("Date cannot be in the future."))
        return value


class AdjustmentTransactionSerializer(serializers.Serializer):
    date = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True)
    invoice_number = serializers.CharField(max_length=30, required=False, allow_blank=True, allow_null=True)
    warehouse_id = serializers.IntegerField()
    items = AdjustmentTransactionItemSerializer(many=True, required=True)

    def validate_date(self, value):
        if value > timezone.now().date():
            raise serializers.ValidationError(_("Date cannot be in the future."))
        return value


class ExchangeTransactionSerializer(serializers.Serializer):
    date = serializers.DateField()
    note = serializers.CharField(required=False, allow_blank=True)
    invoice_number = serializers.CharField(max_length=30, required=False, allow_blank=True, allow_null=True)
    warehouse_id = serializers.IntegerField()
    client_id = serializers.IntegerField()
    contract_id = serializers.IntegerField()
    elevator_ids = serializers.ListField(child=serializers.IntegerField())
    items = TransactionItemSerializer(many=True, required=True)

    def validate_date(self, value):
        if value > timezone.now().date():
            raise serializers.ValidationError(_("Date cannot be in the future."))
        return value


Technician = apps.get_model("authentication", "Technician")


class ProductWithBorrowQuantitySerializer(serializers.Serializer):
    """المنتج مع الكمية المستعارة والوحدات الإضافية"""

    id = serializers.IntegerField()
    name = serializers.CharField()
    borrowed_quantity = serializers.DecimalField(max_digits=15, decimal_places=2)
    supplier_id = serializers.IntegerField(allow_null=True)
    supplier_name = serializers.CharField(allow_null=True)
    extra_units = ExtraUnitSerializer(many=True)


class WarehouseWithProductsSerializer(serializers.Serializer):
    """المستودع مع المنتجات المستعارة منو"""

    id = serializers.IntegerField()
    name = serializers.CharField()
    products = ProductWithBorrowQuantitySerializer(many=True)


class TechnicianBorrowStockSerializer(serializers.ModelSerializer):
    """الفني مع المستودعات والمنتجات المستعارة"""

    warehouses = serializers.SerializerMethodField()

    class Meta:
        model = Technician
        fields = ["id", "full_name", "warehouses"]

    def get_warehouses(self, obj):
        """تجميع المنتجات حسب المستودع مع grouping للمنتجات المتشابهة"""
        from collections import defaultdict

        # جلب كل الاستعارات للفني
        borrow_stocks = obj.borrow_stocks.select_related(
            "product", "warehouse", "supplier"
        ).prefetch_related("product__extra_units")

        # تجميع حسب المستودع
        warehouses_dict = defaultdict(
            lambda: {
                "id": None,
                "name": None,
                "products_dict": {},  # للـ grouping
            }
        )

        for borrow in borrow_stocks:
            warehouse_id = borrow.warehouse.id
            product_id = borrow.product.id

            # معلومات المستودع
            if warehouses_dict[warehouse_id]["id"] is None:
                warehouses_dict[warehouse_id]["id"] = warehouse_id
                warehouses_dict[warehouse_id]["name"] = borrow.warehouse.name

            # حساب الكمية المستعارة
            if borrow.eu_quantity_at_borrow > 0:
                borrowed_quantity = (
                    borrow.eu_quantity_at_borrow * borrow.borrow_quantity
                )
            else:
                borrowed_quantity = borrow.borrow_quantity

            # إذا المنتج موجود، اجمع الكمية
            if product_id in warehouses_dict[warehouse_id]["products_dict"]:
                warehouses_dict[warehouse_id]["products_dict"][product_id][
                    "borrowed_quantity"
                ] += borrowed_quantity
            else:
                # أول مرة، أضف المنتج
                extra_units = ExtraUnitSerializer(
                    borrow.product.extra_units.all(), many=True
                ).data

                warehouses_dict[warehouse_id]["products_dict"][product_id] = {
                    "id": borrow.product.id,
                    "name": borrow.product.name,
                    "borrowed_quantity": borrowed_quantity,
                    "supplier_id": borrow.supplier.id if borrow.supplier else None,
                    "supplier_name": borrow.supplier.name if borrow.supplier else None,
                    "extra_units": extra_units,
                }

        # تحويل products_dict إلى list
        result = []
        for warehouse_data in warehouses_dict.values():
            result.append(
                {
                    "id": warehouse_data["id"],
                    "name": warehouse_data["name"],
                    "products": list(warehouse_data["products_dict"].values()),
                }
            )

        return result


class NotToolWarehouseWithProductsSerializer(serializers.ModelSerializer):
    products = serializers.SerializerMethodField()

    class Meta:
        model = Warehouse
        fields = ["id", "name", "products"]

    def get_products(self, obj):
        # Use prefetched products to avoid N+1 queries
        # Filter by product type (already prefetched in the view)
        products = [
            product
            for product in obj.products.all()
            if product.product_type in [ProductType.GENERAL, ProductType.COMBINED]
        ]

        return ProductWithExtraUnitSerializer(products, many=True).data
