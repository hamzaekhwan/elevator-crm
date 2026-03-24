from datetime import datetime

from django.apps import apps
from decimal import Decimal

from django.db.models import (
    Case,
    Count,
    DecimalField,
    F,
    IntegerField,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Cast, Coalesce
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.constants import UserRole
from apps.core.viewsets import SoftDestroyModelViewSet
from apps.inventory.filters import (
    ProductFilter,
    TransactionFilter,
    WarehouseFilter,
    WarehouseProductFilter,
)
from apps.inventory.models import (
    BorrowStock,
    Category,
    CombinedProduct,
    ExtraUnit,
    GeneralProduct,
    Product,
    ProductType,
    StockBalance,
    Transaction,
    Unit,
    Warehouse,
    WarehouseProduct,
    WarehouseType,
)
from apps.inventory.report_services import (
    BorrowedToolsReportService,
    CategoryMovementReportService,
    ExcelBorrowedToolsReportGenerator,
    ExcelCategoryMovementReportGenerator,
    ExcelInventoryCountReportGenerator,
    ExcelPriceReportGenerator,
    ExcelProductExportGenerator,
    ExcelProductMovementReportGenerator,
    ExcelProductStockDetailReportGenerator,
    ExcelTransactionDetailReportGenerator,
    ExcelWarehouseExportGenerator,
    ExcelWarehouseMovementReportGenerator,
    InventoryCountReportService,
    PriceReportService,
    ProductExportService,
    ProductMovementReportService,
    ProductStockDetailReportService,
    TransactionDetailReportService,
    WarehouseExportService,
    WarehouseMovementReportService,
)
from apps.inventory.serializers import (
    AdjustmentTransactionSerializer,
    BorrowTransactionInputSerializer,
    CategorySerializer,
    CombinedProductMutationSerializer,
    ExchangeTransactionSerializer,
    ExtraUnitSerializer,
    NotToolWarehouseWithProductsSerializer,
    OutInTransactionInputSerializer,
    ProductCreateSerializer,
    ProductListSerializer,
    ProductRetrieveSerializer,
    ProductUpdateSerializer,
    ProductWithExtraUnitSerializer,
    ReturnTransactionInputSerializer,
    SimpleProductSerializer,
    SimpleWarehouseSerializer,
    StockBalanceCreateSerializer,
    TechnicianBorrowStockSerializer,
    TransactionListSerializer,
    UnitSeriallizer,
    WarehouseCreateSerializer,
    WarehouseListSerializer,
    WarehouseProductSerializer,
    WarehouseRetrieveSerializer,
    WarehouseUpdateSerializer,
)
from apps.inventory.services import (
    CombinedProductService,
    ExtraUnitService,
    StockBalanceService,
    TransactionService,
)


class WarehouseViewSet(SoftDestroyModelViewSet):
    serializer_class = WarehouseListSerializer
    filterset_class = WarehouseFilter
    search_fields = ["name", "address"]

    def get_queryset(self):
        qs = Warehouse.objects.not_deleted().select_related("branch", "manager").all()

        # Filter for SUB_WAREHOUSE_MANAGER - only see their managed warehouse
        if self.request.user.role == UserRole.SUB_WAREHOUSE_MANAGER:
            qs = qs.filter(manager=self.request.user)
        if self.action == "retrieve":
            # For TOOL warehouses: count BORROW and RETURN transactions
            # For MAIN/SUB warehouses: count logical transfers between warehouses
            # Each transfer is counted once: OUT when source, IN when target
            qs = qs.annotate(
                total_transactions=Case(
                    When(
                        warehouse_type=WarehouseType.TOOLS,
                        then=Count(
                            "source_transactions",
                            distinct=True,
                            filter=Q(
                                source_transactions__transaction_type__in=[
                                    Transaction.TransactionType.BORROW,
                                    Transaction.TransactionType.RETURN,
                                ]
                            ),
                        )
                        + Count(
                            "target_transactions",
                            distinct=True,
                            filter=Q(
                                target_transactions__transaction_type__in=[
                                    Transaction.TransactionType.BORROW,
                                    Transaction.TransactionType.RETURN,
                                ]
                            ),
                        ),
                    ),
                    default=Count(
                        "source_transactions",
                        distinct=True,
                        filter=Q(
                            source_transactions__transaction_type=Transaction.TransactionType.OUT,
                            source_transactions__target_warehouse__isnull=False,
                        ),
                    )
                    + Count(
                        "target_transactions",
                        distinct=True,
                        filter=Q(
                            target_transactions__transaction_type=Transaction.TransactionType.IN,
                            target_transactions__source_warehouse__isnull=False,
                        ),
                    ),
                ),
                total_products=Count("products", distinct=True),
            )
        return qs

    def get_serializer_class(self):
        if self.action == "create":
            return WarehouseCreateSerializer
        if self.action in ["update", "partial_update"]:
            return WarehouseUpdateSerializer
        if self.action == "retrieve":
            return WarehouseRetrieveSerializer
        return super().get_serializer_class()


class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    search_fields = ["name"]


class CategoryView(generics.ListAPIView):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    pagination_class = None


class ProductViewSet(viewsets.ModelViewSet):
    queryset = None  # Set to None to use get_queryset()
    serializer_class = ProductListSerializer
    filterset_class = ProductFilter
    search_fields = ["name", "code"]

    def get_queryset(self):
        """
        Calculate:
        - total_quantity: من كل المستودعات (MAIN + SUB + TOOLS)
        - total_main_warehouse_quantity: من MAIN warehouses فقط
        - quantity_status: حالة الكمية بناءً على MAIN quantity
        Order by quantity_status: out_of_stock أولاً ثم normal آخراً
        """
        # Subquery 1: Calculate total quantity from ALL warehouses
        all_warehouses_stock = (
            StockBalance.objects.filter(product_id=OuterRef("pk"))
            .values("product_id")
            .annotate(
                total=Coalesce(
                    Sum(
                        Case(
                            When(
                                eu_quantity_at_insert__isnull=True, then=F("quantity")
                            ),
                            default=F("quantity") * F("eu_quantity_at_insert"),
                            output_field=DecimalField(max_digits=15, decimal_places=2),
                        ),
                    ),
                    Decimal("0"),
                )
            )
            .values("total")
        )

        # Subquery 2: Calculate total quantity from ALL warehouses (was MAIN only)
        main_warehouse_stock = (
            StockBalance.objects.filter(
                product_id=OuterRef("pk"),
            )
            .values("product_id")
            .annotate(
                total=Coalesce(
                    Sum(
                        Case(
                            When(
                                eu_quantity_at_insert__isnull=True, then=F("quantity")
                            ),
                            default=F("quantity") * F("eu_quantity_at_insert"),
                            output_field=DecimalField(max_digits=15, decimal_places=2),
                        ),
                    ),
                    Decimal("0"),
                )
            )
            .values("total")
        )

        # Subquery 3: Calculate total quantity per warehouse for each product
        warehouse_product_stock_subquery = (
            StockBalance.objects.filter(
                warehouse_id=OuterRef("warehouse_id"),
                product_id=OuterRef("product_id"),
            )
            .values("warehouse_id", "product_id")
            .annotate(
                total=Coalesce(
                    Sum(
                        Case(
                            When(
                                eu_quantity_at_insert__isnull=True, then=F("quantity")
                            ),
                            default=F("quantity") * F("eu_quantity_at_insert"),
                            output_field=DecimalField(max_digits=15, decimal_places=2),
                        )
                    ),
                    Decimal("0"),
                )
            )
            .values("total")
        )

        # Base queryset with prefetches and selects
        queryset = (
            Product.objects.prefetch_related(
                "components",
                "extra_units",
                Prefetch(
                    "warehouses",
                    queryset=WarehouseProduct.objects.select_related("warehouse")
                    .annotate(
                        total_quantity=Coalesce(
                            Subquery(
                                warehouse_product_stock_subquery,
                                output_field=DecimalField(
                                    max_digits=15, decimal_places=2
                                ),
                            ),
                            Decimal("0"),
                        )
                    )
                    .all(),
                ),
            )
            .select_related("category", "unit")
            .annotate(
                total_quantity=Coalesce(
                    Subquery(
                        all_warehouses_stock,
                        output_field=DecimalField(max_digits=15, decimal_places=2),
                    ),
                    Decimal("0"),
                ),
                total_main_warehouse_quantity=Coalesce(
                    Subquery(
                        main_warehouse_stock,
                        output_field=DecimalField(max_digits=15, decimal_places=2),
                    ),
                    Decimal("0"),
                ),
                quantity_status=Case(
                    When(
                        total_main_warehouse_quantity=0, then=Value(0)
                    ),  # out_of_stock = 0
                    When(
                        total_main_warehouse_quantity__lt=F("min_quantity"),
                        then=Value(1),
                    ),  # low_stock = 1
                    When(
                        total_main_warehouse_quantity__gt=F("max_quantity"),
                        then=Value(2),
                    ),  # high_stock = 2
                    default=Value(3),  # normal = 3
                    output_field=IntegerField(),
                ),
            )
        )

        # Order by quantity_status (out_of_stock, low_stock, high_stock, normal)
        # Non-MAIN warehouse products (total_main_warehouse_quantity=0) appear at the end
        if self.action == "list":
            queryset = queryset.order_by(
                Case(
                    When(
                        total_main_warehouse_quantity=0, then=Value(999)
                    ),  # Non-MAIN products at the end
                    default=F("quantity_status"),
                    output_field=IntegerField(),
                )
            )

        return queryset

    def get_serializer_class(self):
        if self.action == "create":
            return ProductCreateSerializer
        if self.action in ["update", "partial_update"]:
            return ProductUpdateSerializer
        if self.action == "retrieve":
            return ProductRetrieveSerializer
        return super().get_serializer_class()


class WarehouseProductView(generics.ListAPIView):
    serializer_class = WarehouseProductSerializer
    filterset_class = WarehouseProductFilter
    search_fields = ["name", "code"]

    def get_warehouse(self):
        """Cache warehouse object to avoid duplicate queries"""
        if not hasattr(self, "_warehouse"):
            warehouse_id = self.kwargs["warehouse_id"]
            self._warehouse = Warehouse.objects.get(pk=warehouse_id)
        return self._warehouse

    def get_queryset(self):
        warehouse = self.get_warehouse()
        warehouse_id = warehouse.id

        # Calculate total quantity from StockBalance
        stock_balance_subquery = (
            StockBalance.objects.filter(
                product_id=OuterRef("pk"), warehouse_id=warehouse_id
            )
            .values("product_id")
            .annotate(
                total=Coalesce(
                    Sum(
                        Case(
                            When(
                                Q(eu_quantity_at_insert__isnull=True)
                                | Q(eu_quantity_at_insert=0),
                                then=F("quantity"),
                            ),
                            default=F("quantity") * F("eu_quantity_at_insert"),
                            output_field=DecimalField(max_digits=15, decimal_places=2),
                        ),
                    ),
                    Decimal("0"),
                )
            )
            .values("total")
        )

        queryset = (
            Product.objects.prefetch_related("extra_units")
            .select_related("category", "unit")
            .filter(warehouses__warehouse_id=warehouse_id)
            .annotate(total_quantity=Subquery(stock_balance_subquery))
        )

        # For TOOL warehouses, also calculate total_borrow_quantity
        if warehouse.warehouse_type == WarehouseType.TOOLS:
            borrow_stock_subquery = (
                BorrowStock.objects.filter(
                    product_id=OuterRef("pk"), warehouse_id=warehouse_id
                )
                .values("product_id")
                .annotate(
                    total=Coalesce(
                        Sum(
                            Case(
                                When(
                                    eu_quantity_at_borrow=0, then=F("borrow_quantity")
                                ),
                                default=F("borrow_quantity")
                                * F("eu_quantity_at_borrow"),
                                output_field=DecimalField(
                                    max_digits=15, decimal_places=2
                                ),
                            ),
                        ),
                        Decimal("0"),
                    )
                )
                .values("total")
            )
            queryset = queryset.annotate(
                total_borrow_quantity=Subquery(borrow_stock_subquery)
            )

        return queryset.distinct()

    def get_serializer_context(self):
        context = super().get_serializer_context()
        warehouse = self.get_warehouse()
        context["is_tool_warehouse"] = warehouse.warehouse_type == WarehouseType.TOOLS
        return context


class CombinedProductViewSet(mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = CombinedProductMutationSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.validated_data["combined_id"] = self.kwargs["product_pk"]
        service = CombinedProductService()
        service.add_combined_product_by_id(**serializer.validated_data)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ProductWithExtraUnitView(generics.ListAPIView):
    queryset = (
        Product.objects.prefetch_related("extra_units")
        .filter(product_type__in=[ProductType.GENERAL, ProductType.COMBINED])
        .all()
    )
    serializer_class = ProductWithExtraUnitSerializer
    pagination_class = None


class CombinedProductDeleteView(generics.DestroyAPIView):
    queryset = CombinedProduct.objects.all()


class GeneralProductView(generics.ListAPIView):
    queryset = GeneralProduct.objects.all()
    serializer_class = SimpleProductSerializer
    pagination_class = None


class UnitView(generics.ListAPIView):
    queryset = Unit.objects.all()
    serializer_class = UnitSeriallizer
    pagination_class = None


class ExtraUnitDetailView(generics.DestroyAPIView, generics.UpdateAPIView):
    queryset = ExtraUnit.objects.all()
    serializer_class = ExtraUnitSerializer


class ExtraUnitCreateView(generics.GenericAPIView):
    serializer_class = ExtraUnitSerializer

    def post(self, request, pk):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        service = ExtraUnitService()
        service.add_extra_unit_by_id(product_id=pk, **serializer.validated_data)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class StockBalanceCreateViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    def create(self, request, warehouse_id, *args, **kwargs) -> Response:
        serializer = StockBalanceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        StockBalanceService.create(
            **serializer.validated_data, warehouse_id=warehouse_id, user=request.user
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class StockBalanceViewSet(mixins.DestroyModelMixin, viewsets.GenericViewSet):
    queryset = StockBalance.objects.all()


class TransactionViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["post"], url_path="out-in")
    def create_out_in_transaction(self, request, *args, **kwargs):
        serializer = OutInTransactionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        TransactionService.create_out_in_transaction(
            **serializer.validated_data, user=request.user
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], url_path="borrow")
    def create_borrow_transaction(self, request, *args, **kwargs):
        serializer = BorrowTransactionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        TransactionService.create_borrow_transaction(
            **serializer.validated_data, user=request.user
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], url_path="return")
    def create_return_transaction(self, request, *args, **kwargs):
        serializer = ReturnTransactionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        TransactionService.create_return_transaction(
            **serializer.validated_data, user=request.user
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], url_path="adjustment")
    def create_adjustment_transaction(self, request, *args, **kwargs):
        serializer = AdjustmentTransactionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = TransactionService.create_adjustment_transaction(
            **serializer.validated_data, user=request.user
        )
        return Response(data["summary"], status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], url_path="exchange")
    def create_exchange_transaction(self, request, *args, **kwargs):
        serializer = ExchangeTransactionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        TransactionService.create_exchange_transaction(
            **serializer.validated_data, user=request.user
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class ProductForCertainWarehouseView(generics.ListAPIView):
    serializer_class = ProductWithExtraUnitSerializer
    pagination_class = None

    def get_queryset(self):
        warehouse_id = self.kwargs["warehouse_id"]
        return Product.objects.prefetch_related("extra_units").filter(
            warehouses__warehouse_id=warehouse_id,
            product_type__in=[ProductType.COMBINED, ProductType.GENERAL],
        )


class NotToolWarehouseView(generics.ListAPIView):
    serializer_class = SimpleWarehouseSerializer
    pagination_class = None

    def get_queryset(self):
        qs = (
            Warehouse.objects.not_deleted()
            .filter(warehouse_type__in=[WarehouseType.MAIN, WarehouseType.SUB])
            .all()
        )

        # Filter for SUB_WAREHOUSE_MANAGER - only see their managed warehouse
        if self.request.user.role == UserRole.SUB_WAREHOUSE_MANAGER:
            qs = qs.filter(manager=self.request.user)

        return qs


class NotToolWarehouseViewExchange(generics.ListAPIView):
    serializer_class = SimpleWarehouseSerializer
    pagination_class = None

    def get_queryset(self):
        qs = Warehouse.objects.not_deleted().all()
        return qs


class TransactionView(generics.ListAPIView):
    filterset_class = TransactionFilter
    search_fields = ["source_warehouse__name", "target_warehouse__name"]
    serializer_class = TransactionListSerializer

    def get_queryset(self):
        qs = Transaction.objects.select_related(
            "source_warehouse", "target_warehouse"
        ).all()

        # Filter for SUB_WAREHOUSE_MANAGER - only see transactions for their warehouse
        if self.request.user.role == UserRole.SUB_WAREHOUSE_MANAGER:
            managed_warehouses = Warehouse.objects.filter(manager=self.request.user)
            qs = qs.filter(
                Q(source_warehouse__in=managed_warehouses)
                | Q(target_warehouse__in=managed_warehouses)
            )

        return qs


class TransactionWarehouseView(generics.ListAPIView):
    filterset_class = TransactionFilter
    search_fields = [
        "reference_number",
        "source_warehouse__name",
        "target_warehouse__name",
        "technician__full_name",
    ]
    serializer_class = TransactionListSerializer

    def get_queryset(self):
        warehouse_id = self.kwargs["warehouse_id"]

        # Check if SUB_WAREHOUSE_MANAGER has access to this warehouse
        if self.request.user.role == UserRole.SUB_WAREHOUSE_MANAGER:
            if not Warehouse.objects.filter(
                id=warehouse_id, manager=self.request.user
            ).exists():
                return Transaction.objects.none()

        return Transaction.objects.select_related(
            "source_warehouse", "target_warehouse", "technician"
        ).filter(
            (
                Q(source_warehouse_id=warehouse_id, target_warehouse__isnull=False)
                & Q(transaction_type=Transaction.TransactionType.OUT)
            )
            | (
                Q(target_warehouse_id=warehouse_id, source_warehouse__isnull=False)
                & Q(transaction_type=Transaction.TransactionType.IN)
            )
            | (
                Q(target_warehouse_id=warehouse_id)
                & Q(transaction_type=Transaction.TransactionType.RETURN)
            )
            | (
                Q(source_warehouse_id=warehouse_id)
                & Q(transaction_type=Transaction.TransactionType.BORROW)
            )
        )


class ToolProductWithExtraUnitView(generics.ListAPIView):
    queryset = (
        Product.objects.prefetch_related("extra_units")
        .filter(product_type=ProductType.TOOL)
        .all()
    )
    serializer_class = ProductWithExtraUnitSerializer
    pagination_class = None


class AvailableToolForWarehouseView(generics.ListAPIView):
    serializer_class = ProductWithExtraUnitSerializer
    pagination_class = None

    def get_queryset(self):
        warehouse_id = self.kwargs["warehouse_id"]

        # Subquery: Calculate total quantity for each product in this warehouse
        total_quantity_subquery = (
            StockBalance.objects.filter(
                warehouse_id=warehouse_id,
                product_id=OuterRef("pk"),
            )
            .values("product_id")
            .annotate(
                total=Coalesce(
                    Sum(
                        Case(
                            When(
                                eu_quantity_at_insert__isnull=True, then=F("quantity")
                            ),
                            default=F("quantity") * F("eu_quantity_at_insert"),
                            output_field=DecimalField(max_digits=15, decimal_places=2),
                        )
                    ),
                    0,
                )
            )
            .values("total")
        )

        return (
            Product.objects.annotate(
                total_quantity=Coalesce(
                    Subquery(
                        total_quantity_subquery,
                        output_field=DecimalField(max_digits=15, decimal_places=2),
                    ),
                    Decimal("0"),
                )
            )
            .prefetch_related("extra_units")
            .filter(
                warehouses__warehouse_id=warehouse_id,
                product_type=ProductType.TOOL,
                total_quantity__gt=0,
            )
        )


Technician = apps.get_model("authentication", "Technician")


class TechnicianBorrowStock(generics.ListAPIView):
    serializer_class = TechnicianBorrowStockSerializer
    queryset = Technician.objects.prefetch_related(
        "borrow_stocks__product__extra_units",
        "borrow_stocks__warehouse",
        "borrow_stocks__supplier",
    ).all()
    pagination_class = None


class CombinedProductView(generics.ListAPIView):
    queryset = Product.objects.filter(product_type=ProductType.COMBINED).all()
    serializer_class = SimpleProductSerializer
    pagination_class = None


class WarehouseListView(generics.ListAPIView):
    serializer_class = SimpleWarehouseSerializer
    pagination_class = None

    def get_queryset(self):
        qs = Warehouse.objects.not_deleted().select_related("branch", "manager").all()

        # Filter for SUB_WAREHOUSE_MANAGER - only see their managed warehouse
        if self.request.user.role == UserRole.SUB_WAREHOUSE_MANAGER:
            qs = qs.filter(manager=self.request.user)

        return qs


class NotToolWarehouseWithProductsView(generics.ListAPIView):
    serializer_class = NotToolWarehouseWithProductsSerializer
    pagination_class = None

    def get_queryset(self):
        # Prefetch only non-tool products with their extra units
        non_tool_products = Prefetch(
            "products",
            queryset=Product.objects.filter(
                product_type__in=[ProductType.GENERAL, ProductType.COMBINED]
            ).prefetch_related("extra_units"),
        )

        qs = (
            Warehouse.objects.not_deleted()
            .filter(warehouse_type__in=[WarehouseType.MAIN, WarehouseType.SUB])
            .prefetch_related(non_tool_products)
            .all()
        )

        # Filter for SUB_WAREHOUSE_MANAGER - only see their managed warehouse
        if self.request.user.role == UserRole.SUB_WAREHOUSE_MANAGER:
            qs = qs.filter(manager=self.request.user)

        return qs


class PriceReportView(APIView):
    """
    Generate Excel report for product prices.

    Endpoint: GET /api/v1/inventory/price-report/

    Query Parameters:
        (None - no parameters required)

    Returns:
        Excel file with price data for all products:
        - Product name and code
        - Supplier information
        - Unit type (main/extra)
        - Latest price
        - Average price
        - Minimum price
        - Maximum price

    Example:
        GET /api/v1/inventory/price-report/
    """

    @extend_schema(
        summary="Price Report",
        description="Generate Excel report for product prices with supplier information",
        tags=["Reports - Inventory"],
        parameters=[],  # No parameters required
    )
    def get(self, request):
        try:
            # Fetch report data (business logic)
            products_data = PriceReportService.get_price_report_data()

            # Generate Excel file (presentation logic)
            excel_generator = ExcelPriceReportGenerator()
            workbook = excel_generator.generate_price_report(products_data)

            # Prepare HTTP response
            response = HttpResponse(
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            filename = f"price_report_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            # Save workbook to response
            workbook.save(response)
            return response

        except Exception as e:
            # Log the error in production
            return HttpResponse(f"Error generating report: {e!s}", status=500)


class ProductPriceReportView(APIView):
    """
    Generate Excel price report for a specific product.

    Endpoint: GET /api/v1/inventory/product-price-report/<product_id>/

    Path Parameters:
        - product_id (required, integer): The product ID to generate report for

    Query Parameters:
        (None - no additional parameters)

    Returns:
        Excel file with price data for the specific product:
        - Product name and code
        - Supplier information
        - Unit types (main/extra)
        - Latest price
        - Average price
        - Minimum price
        - Maximum price

    Example:
        GET /api/v1/inventory/product-price-report/15/
    """

    @extend_schema(
        summary="Product Price Report",
        description="Generate Excel report for a specific product with price history",
        tags=["Reports - Inventory"],
        parameters=[],  # product_id is in path
    )
    def get(self, request, product_id):
        try:
            # Fetch report data for specific product (business logic)
            products_data = PriceReportService.get_product_price_report_data(
                product_id=product_id
            )

            # Get product name for title and filename
            product_name = products_data[0].product_name if products_data else "product"

            # Generate Excel file (presentation logic)
            excel_generator = ExcelPriceReportGenerator()
            workbook = excel_generator.generate_price_report(
                products_data, product_name=product_name
            )

            # Prepare HTTP response
            response = HttpResponse(
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

            # Use product name in filename
            filename = f"price_report_{product_name}_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            # Save workbook to response
            workbook.save(response)
            return response

        except Product.DoesNotExist:
            return HttpResponse("Product not found", status=404)
        except Exception as e:
            # Log the error in production
            return HttpResponse(f"Error generating report: {e!s}", status=500)


class ProductMovementReportView(APIView):
    """
    Generate Excel report for product movements with classification (رائج/راكد).

    Endpoint: GET /api/v1/inventory/product-movement-report/

    Query Parameters:
        - category_ids (optional, string): Comma-separated category IDs (e.g., "1,2,3")
        - from_date (optional, ISO format YYYY-MM-DD): Start date filter
        - to_date (optional, ISO format YYYY-MM-DD): End date filter
    """

    @extend_schema(
        summary="Product Movement Report",
        description="Generate Excel report for product movements with classification (active/slow-moving)",
        tags=["Reports - Inventory"],
        parameters=[
            OpenApiParameter(
                name="category_ids",
                description="معرفات المجموعات مفصولة بفاصلة (مثال: '1,2,3')",
                required=False,
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="from_date",
                description="Start date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="to_date",
                description="End date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
        ],
    )
    def get(self, request):
        try:
            # Extract query parameters
            category_ids_param = request.query_params.get("category_ids")
            from_date = request.query_params.get("from_date")
            to_date = request.query_params.get("to_date")

            # ✅ Parse and validate category_ids
            category_ids = None
            category_names = []
            if category_ids_param:
                try:
                    category_ids = [
                        int(id.strip())
                        for id in category_ids_param.split(",")
                        if id.strip()
                    ]
                    categories = Category.objects.filter(pk__in=category_ids)

                    if categories.count() != len(category_ids):
                        found_ids = set(categories.values_list("id", flat=True))
                        missing_ids = set(category_ids) - found_ids
                        return HttpResponse(
                            f"Categories not found: {missing_ids}", status=404
                        )

                    category_names = list(categories.values_list("name", flat=True))
                except ValueError:
                    return HttpResponse(
                        "category_ids must be comma-separated numbers", status=400
                    )

            # Fetch report data (business logic)
            products_data = ProductMovementReportService.get_product_movement_report(
                category_ids=category_ids,  # ✅ جديد
                from_date=from_date,
                to_date=to_date,
            )

            # Generate Excel file (presentation logic)
            excel_generator = ExcelProductMovementReportGenerator()
            workbook = excel_generator.generate_movement_report(
                products_data,
                category_names=category_names,  # ✅ جديد
                from_date=from_date,
                to_date=to_date,
            )

            # Prepare HTTP response
            response = HttpResponse(
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            filename = f"product_movement_report_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            workbook.save(response)
            return response

        except Exception as e:
            return HttpResponse(f"Error generating report: {e!s}", status=500)


class BorrowedToolsReportView(APIView):
    """
    Generate Excel report for borrowed tools.

    Endpoint: GET /api/v1/inventory/borrowed-tools-report/

    Query Parameters:
        - warehouse_id (optional, integer): Filter by specific warehouse. If provided, warehouse name will be displayed in report
        - from_date (optional, ISO format YYYY-MM-DD): Start date filter
        - to_date (optional, ISO format YYYY-MM-DD): End date filter

    Returns:
        Excel file with borrowed tools information:
        - Report date and warehouse (if filtered)
        - Date range (if provided)
        - For each borrowed tool:
          * Technician name
          * Tool name and code
          * Unit type (main/extra)
          * Borrowed quantity and date
          * Returned quantity and date
          * Outstanding quantity
          * Notes

    Example:
        GET /api/v1/inventory/borrowed-tools-report/?warehouse_id=5&from_date=2025-01-01
        GET /api/v1/inventory/borrowed-tools-report/?from_date=2025-01-01&to_date=2025-12-31
        GET /api/v1/inventory/borrowed-tools-report/
    """

    @extend_schema(
        summary="Borrowed Tools Report",
        description="Generate Excel report for tools borrowed by technicians with warehouse filtering",
        tags=["Reports - Inventory"],
        parameters=[
            OpenApiParameter(
                name="warehouse_id",
                description="Filter by specific warehouse. If provided, warehouse name will be displayed in report",
                required=False,
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="from_date",
                description="Start date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="to_date",
                description="End date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
        ],
    )
    def get(self, request):
        try:
            # Extract query parameters
            warehouse_id = request.query_params.get("warehouse_id")
            from_date = request.query_params.get("from_date")
            to_date = request.query_params.get("to_date")

            # Convert warehouse_id to integer if provided
            warehouse_name = None
            if warehouse_id:
                try:
                    warehouse_id = int(warehouse_id)
                    # Get warehouse name if warehouse_id is provided
                    warehouse = Warehouse.objects.get(pk=warehouse_id)
                    warehouse_name = warehouse.name
                except (ValueError, TypeError):
                    return HttpResponse(
                        "warehouse_id must be a valid integer", status=400
                    )
                except Warehouse.DoesNotExist:
                    return HttpResponse("Warehouse not found", status=404)

            # Fetch report data (business logic)
            borrowed_tools_data = BorrowedToolsReportService.get_borrowed_tools_report(
                warehouse_id=warehouse_id, from_date=from_date, to_date=to_date
            )

            # Generate Excel file (presentation logic)
            excel_generator = ExcelBorrowedToolsReportGenerator()
            workbook = excel_generator.generate_borrowed_tools_report(
                borrowed_tools_data,
                warehouse_name=warehouse_name,
                from_date=from_date,
                to_date=to_date,
            )

            # Prepare HTTP response
            response = HttpResponse(
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            filename = f"borrowed_tools_report_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            # Save workbook to response
            workbook.save(response)
            return response

        except Exception as e:
            # Log the error in production
            return HttpResponse(f"Error generating report: {e!s}", status=500)


class InventoryCountReportView(APIView):
    """
    Generate Excel report for inventory count (جرد).

    Query Parameters:
        - warehouse_id (required, integer): Warehouse ID
        - category_ids (optional, string): Comma-separated category IDs (e.g., "1,2,3")
        - from_date (optional): Start date filter
        - to_date (optional): End date filter
    """

    @extend_schema(
        summary="Inventory Count Report",
        description="Generate Excel report for inventory count with book vs actual balances",
        tags=["Reports - Inventory"],
        parameters=[
            OpenApiParameter(
                name="warehouse_id",
                description="Warehouse ID to generate report for",
                required=True,
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="category_ids",
                description="Comma-separated category IDs (e.g., '1,2,3')",
                required=False,
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="from_date",
                description="Start date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="to_date",
                description="End date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
        ],
    )
    def get(self, request):
        try:
            # Extract query parameters
            warehouse_id = request.query_params.get("warehouse_id")
            category_ids_param = request.query_params.get("category_ids")
            from_date = request.query_params.get("from_date")
            to_date = request.query_params.get("to_date")

            # Validate warehouse_id
            if not warehouse_id:
                return HttpResponse("warehouse_id is required", status=400)

            try:
                warehouse_id = int(warehouse_id)
            except ValueError:
                return HttpResponse("warehouse_id must be a number", status=400)

            # ✅ Parse and validate category_ids
            category_ids = None
            category_names = []
            if category_ids_param:
                try:
                    category_ids = [
                        int(id.strip())
                        for id in category_ids_param.split(",")
                        if id.strip()
                    ]
                    categories = Category.objects.filter(pk__in=category_ids)

                    if categories.count() != len(category_ids):
                        found_ids = set(categories.values_list("id", flat=True))
                        missing_ids = set(category_ids) - found_ids
                        return HttpResponse(
                            f"Categories not found: {missing_ids}", status=404
                        )

                    category_names = list(categories.values_list("name", flat=True))
                except ValueError:
                    return HttpResponse(
                        "category_ids must be comma-separated numbers", status=400
                    )

            # Get warehouse name
            warehouse = Warehouse.objects.get(pk=warehouse_id)
            warehouse_name = warehouse.name

            # Fetch report data
            inventory_data = InventoryCountReportService.get_inventory_count_report(
                warehouse_id=warehouse_id,
                category_ids=category_ids,  # ✅ قائمة
                from_date=from_date,
                to_date=to_date,
            )

            # Generate Excel file
            excel_generator = ExcelInventoryCountReportGenerator()
            workbook = excel_generator.generate_inventory_count_report(
                inventory_data,
                warehouse_name=warehouse_name,
                category_names=category_names,  # ✅ قائمة أسماء
                from_date=from_date,
                to_date=to_date,
            )

            # Prepare HTTP response
            response = HttpResponse(
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            filename = f"inventory_count_report_{warehouse_name}_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            workbook.save(response)
            return response

        except Warehouse.DoesNotExist:
            return HttpResponse("Warehouse not found", status=404)
        except Exception as e:
            return HttpResponse(f"Error generating report: {e!s}", status=500)


class TransactionDetailReportView(APIView):
    """
    API endpoint for generating detailed transaction report.

    Endpoint: GET /api/v1/inventory/transaction-detail-report/

    Query Parameters:
        - transaction_id (required, integer): Transaction ID to generate report for

    Returns:
        Excel file with transaction details:
        - Transaction reference number and date
        - Transaction type (صرف/استلام/تبديل/إرجاع/استعارة/تصنيع/تسوية)
        - Created by user name
        - Transaction items:
          * Product name and code
          * Unit type (main/extra)
          * Quantity
        - Linked transaction details (if exists):
          * Reference number and type
          * Items from linked transaction

    Example:
        GET /api/v1/inventory/transaction-detail-report/?transaction_id=72
    """

    @extend_schema(
        summary="Transaction Detail Report",
        description="Generate Excel report for a specific transaction with linked transactions",
        tags=["Reports - Inventory"],
        parameters=[
            OpenApiParameter(
                name="transaction_id",
                description="Transaction ID to generate report for",
                required=True,
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
            ),
        ],
    )
    def get(self, request):
        try:
            # Extract and validate transaction_id
            transaction_id = request.query_params.get("transaction_id")

            if not transaction_id:
                return Response(
                    {"error": "transaction_id is required"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                transaction_id = int(transaction_id)
            except ValueError:
                return Response(
                    {"error": "transaction_id must be a number"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Fetch report data (business logic)
            transaction_data = (
                TransactionDetailReportService.get_transaction_detail_report(
                    transaction_id=transaction_id
                )
            )

            # Generate Excel file (presentation logic)
            excel_generator = ExcelTransactionDetailReportGenerator(transaction_data)
            excel_file = excel_generator.generate()

            # Prepare HTTP response
            response = HttpResponse(
                excel_file,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            filename = f"transaction_detail_{transaction_id}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Transaction.DoesNotExist:
            return Response(
                {"error": f"Transaction with id {transaction_id} not found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            # Log the error in production
            return Response(
                {"error": f"Error generating report: {e!s}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class ProductExportView(APIView):
    """
    Generate Excel export for products.

    Endpoint: POST /api/v1/inventory/reports/items/

    Request Body:
        {
            "ids": [1, 2, 3]  // Specific product IDs to export
        }
        OR
        {
            "ids": []  // Empty array exports all products
        }

    Returns:
        Excel file with product information:
        - Product ID and code
        - Product name
        - Type (عام/مركب/عدة)
        - Description
        - Category
        - Unit
        - Min/Max quantity
        - Status (نشط/غير نشط)
        - Created date

    Example:
        POST /api/v1/inventory/reports/items/
        Body: {"ids": [1, 2, 3]}
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Products Export",
        description="Generate Excel export for products with optional ID filtering",
        tags=["Reports - Inventory"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Product IDs to export. Empty array exports all products.",
                    }
                },
                "required": ["ids"],
            }
        },
    )
    def post(self, request):
        try:
            # Extract IDs from request body
            ids = request.data.get("ids", [])

            if not isinstance(ids, list):
                return HttpResponse(
                    "Invalid request: 'ids' must be an array", status=400
                )

            # Build queryset
            queryset = Product.objects.all()
            if ids:
                queryset = queryset.filter(id__in=ids)

            # Fetch report data (business logic)
            report_data = ProductExportService.get_products_export(queryset)

            # Generate Excel file (presentation logic)
            generator = ExcelProductExportGenerator(report_data)
            excel_bytes = generator.generate()

            # Prepare HTTP response
            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            filename = (
                f"products_export_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            # Log the error in production
            return HttpResponse(f"Error generating export: {e!s}", status=500)


class WarehouseExportView(APIView):
    """
    Generate Excel export for warehouses.

    Endpoint: POST /api/v1/inventory/reports/warehouses/

    Request Body:
        {
            "ids": [1, 2, 3]  // Specific warehouse IDs to export
        }
        OR
        {
            "ids": []  // Empty array exports all warehouses
        }

    Returns:
        Excel file with warehouse information:
        - Warehouse ID
        - Warehouse name
        - Type (رئيسي/فرعي/عدد)
        - Address
        - Branch
        - Status (نشط/غير نشط)
        - Created date

    Example:
        POST /api/v1/inventory/reports/warehouses/
        Body: {"ids": [1, 2, 3]}
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Warehouses Export",
        description="Generate Excel export for warehouses with optional ID filtering",
        tags=["Reports - Inventory"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Warehouse IDs to export. Empty array exports all warehouses.",
                    }
                },
                "required": ["ids"],
            }
        },
    )
    def post(self, request):
        try:
            # Extract IDs from request body
            ids = request.data.get("ids", [])

            if not isinstance(ids, list):
                return HttpResponse(
                    "Invalid request: 'ids' must be an array", status=400
                )

            # Build queryset
            queryset = Warehouse.objects.all()
            if ids:
                queryset = queryset.filter(id__in=ids)

            # Fetch report data (business logic)
            report_data = WarehouseExportService.get_warehouses_export(queryset)

            # Generate Excel file (presentation logic)
            generator = ExcelWarehouseExportGenerator(report_data)
            excel_bytes = generator.generate()

            # Prepare HTTP response
            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            filename = (
                f"warehouses_export_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            # Log the error in production
            return HttpResponse(f"Error generating export: {e!s}", status=500)


class CategoryMovementReportView(APIView):
    """
    Generate Excel report for product movements grouped by categories.

    Endpoint: GET /api/v1/inventory/category-movement-report/

    Query Parameters:
        - category_ids (optional, comma-separated): Filter by specific category IDs
        - from_date (optional, ISO format YYYY-MM-DD): Start date filter
        - to_date (optional, ISO format YYYY-MM-DD): End date filter

    Returns:
        Excel file with product movements grouped by categories:
        - Category name
        - Product name and code
        - Quantity IN (additions)
        - Quantity OUT (removals)
        - Net movement (IN - OUT)

    Example:
        GET /api/v1/inventory/category-movement-report/?category_ids=1,2,3&from_date=2025-01-01&to_date=2025-12-31
        GET /api/v1/inventory/category-movement-report/
    """

    @extend_schema(
        summary="Category Movement Report",
        description="Generate Excel report for product movements grouped by categories with IN/OUT quantities",
        tags=["Reports - Inventory"],
        parameters=[
            OpenApiParameter(
                name="category_ids",
                description="Comma-separated category IDs to filter (optional, all categories if not provided)",
                required=False,
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="from_date",
                description="Start date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="to_date",
                description="End date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
        ],
    )
    def get(self, request):
        try:
            # Extract query parameters
            category_ids_str = request.query_params.get("category_ids")
            from_date = request.query_params.get("from_date")
            to_date = request.query_params.get("to_date")

            # Parse category IDs
            category_ids = None
            if category_ids_str:
                try:
                    category_ids = [
                        int(id.strip())
                        for id in category_ids_str.split(",")
                        if id.strip()
                    ]
                except ValueError:
                    return HttpResponse(
                        "Invalid category_ids format. Use comma-separated integers.",
                        status=400,
                    )

            # Fetch report data (business logic)
            report_data = CategoryMovementReportService.get_category_movement_report(
                category_ids=category_ids, from_date=from_date, to_date=to_date
            )

            # Generate Excel file (presentation logic)
            excel_generator = ExcelCategoryMovementReportGenerator()
            excel_bytes = excel_generator.generate(
                report_data, from_date=from_date, to_date=to_date
            )

            # Prepare HTTP response
            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            filename = f"category_movement_report_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            # Log the error in production
            return HttpResponse(f"Error generating report: {e!s}", status=500)


class ProductStockDetailReportView(APIView):
    """Generate Excel report for product stock detail with all movements"""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Product Stock Detail Report",
        description="Generate a detailed report showing current stock and all movements for products within a specified period",
        tags=["Reports - Inventory"],
        parameters=[
            OpenApiParameter(
                name="product_ids",
                description="Comma-separated list of product IDs to include (optional)",
                required=False,
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="warehouse_id",
                description="Filter by warehouse ID (optional)",
                required=False,
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="from_date",
                description="Start date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="to_date",
                description="End date filter (ISO format YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
        ],
    )
    def get(self, request):
        """Generate product stock detail report Excel file"""
        try:
            # Get query parameters
            product_ids_str = request.query_params.get("product_ids")
            warehouse_id = request.query_params.get("warehouse_id")
            from_date = request.query_params.get("from_date")
            to_date = request.query_params.get("to_date")

            # Parse product_ids if provided
            product_ids = None
            if product_ids_str:
                try:
                    product_ids = [int(id.strip()) for id in product_ids_str.split(",")]
                except ValueError:
                    return HttpResponse("Invalid product_ids format", status=400)

            # Parse warehouse_id if provided
            warehouse_id_int = None
            if warehouse_id:
                try:
                    warehouse_id_int = int(warehouse_id)
                except ValueError:
                    return HttpResponse("Invalid warehouse_id format", status=400)

            # Get report data
            report_data = (
                ProductStockDetailReportService.get_product_stock_detail_report(
                    product_ids=product_ids,
                    warehouse_id=warehouse_id_int,
                    from_date=from_date,
                    to_date=to_date,
                )
            )

            # Generate Excel file
            generator = ExcelProductStockDetailReportGenerator()
            excel_bytes = generator.generate(
                report_data=report_data,
                from_date=from_date,
                to_date=to_date,
            )

            # Return Excel file as response
            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            filename = f"product_stock_detail_report_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            # Log the error in production
            return HttpResponse(f"Error generating report: {e!s}", status=500)


class WarehouseMovementReportView(APIView):
    @extend_schema(
        summary="Warehouse Movements Report",
        description="تقرير شامل لجميع حركات مستودع محدد مع التفاصيل الكاملة",
        tags=["Reports - Inventory"],
        parameters=[
            OpenApiParameter(
                name="warehouse_id",
                description="معرف المستودع (إلزامي)",
                required=True,
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="category_ids",
                description="معرفات المجموعات مفصولة بفاصلة (مثال: '1,2,3')",
                required=False,
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="from_date",
                description="تاريخ البداية (YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="to_date",
                description="تاريخ النهاية (YYYY-MM-DD)",
                required=False,
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="transaction_type",
                description="نوع الحركة (اختياري)",
                required=False,
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                enum=[
                    "in",
                    "out",
                    "exchange",
                    "return",
                    "borrow",
                    "manufacturing",
                    "adjustment",
                ],
            ),
        ],
    )
    def get(self, request):
        try:
            # Get required warehouse_id
            warehouse_id = request.query_params.get("warehouse_id")
            if not warehouse_id:
                return HttpResponse("warehouse_id is required", status=400)

            try:
                warehouse_id = int(warehouse_id)
            except ValueError:
                return HttpResponse("Invalid warehouse_id format", status=400)

            # ✅ Parse and validate category_ids
            category_ids_param = request.query_params.get("category_ids")
            category_ids = None
            category_names = []
            if category_ids_param:
                try:
                    category_ids = [
                        int(id.strip())
                        for id in category_ids_param.split(",")
                        if id.strip()
                    ]
                    categories = Category.objects.filter(pk__in=category_ids)

                    if categories.count() != len(category_ids):
                        found_ids = set(categories.values_list("id", flat=True))
                        missing_ids = set(category_ids) - found_ids
                        return HttpResponse(
                            f"Categories not found: {missing_ids}", status=404
                        )

                    category_names = list(categories.values_list("name", flat=True))
                except ValueError:
                    return HttpResponse(
                        "category_ids must be comma-separated numbers", status=400
                    )

            # Get optional filters
            from_date = request.query_params.get("from_date")
            to_date = request.query_params.get("to_date")
            transaction_type = request.query_params.get("transaction_type")

            # Get report data
            try:
                warehouse_name, report_data = (
                    WarehouseMovementReportService.get_warehouse_movements_report(
                        warehouse_id=warehouse_id,
                        category_ids=category_ids,  # ✅ قائمة
                        from_date=from_date,
                        to_date=to_date,
                        transaction_type=transaction_type,
                    )
                )
            except Warehouse.DoesNotExist:
                return HttpResponse(
                    f"Warehouse with id {warehouse_id} not found", status=404
                )

            # Generate Excel file
            generator = ExcelWarehouseMovementReportGenerator()
            excel_bytes = generator.generate(
                warehouse_name=warehouse_name,
                category_names=category_names,  # ✅ قائمة أسماء
                report_data=report_data,
                from_date=from_date,
                to_date=to_date,
            )

            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            filename = f"warehouse_movements_{warehouse_id}_{datetime.now().strftime('%Y_%m_%d_%H%M%S')}.xlsx"
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            return HttpResponse(f"Error generating report: {e!s}", status=500)
