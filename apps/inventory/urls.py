from django.urls import path
from rest_framework import routers

from apps.inventory import views


router = routers.DefaultRouter()


router.register(r"categories", views.CategoryViewSet, basename="category")
router.register(r"products", views.ProductViewSet, basename="product")
router.register(r"stock-balances", views.StockBalanceViewSet)
router.register(r"warehouses", views.WarehouseViewSet, basename="warehouse")
router.register(r"transactions", views.TransactionViewSet, basename="transaction")
router.register(
    r"products/(?P<product_pk>\d+)/components",
    views.CombinedProductViewSet,
    basename="component",
)
router.register(
    r"warehouses/(?P<warehouse_id>\d+)/stock-balance",
    views.StockBalanceCreateViewSet,
    basename="stock-balance",
)
urlpatterns = [
    *router.urls,
    path(r"units/", views.UnitView.as_view(), name="unit"),
    path(r"categories-list/", views.CategoryView.as_view(), name="category-list"),
    path(
        r"components/<int:pk>/",
        views.CombinedProductDeleteView.as_view(),
        name="component-delete",
    ),
    path(
        r"general-products/",
        views.GeneralProductView.as_view(),
        name="general-product-list",
    ),
    path(
        r"products/<int:pk>/extra-units/",
        views.ExtraUnitCreateView.as_view(),
        name="extra-unit",
    ),
    path(
        r"extra-units/<int:pk>/",
        views.ExtraUnitDetailView.as_view(),
        name="extra-unit-delete",
    ),
    path(
        r"products-with-extra-units/",
        views.ProductWithExtraUnitView.as_view(),
        name="product-via-extra-unit",
    ),
    path(
        r"warehouses/<int:warehouse_id>/products/",
        views.WarehouseProductView.as_view(),
        name="warehouse-product-list",
    ),
    path(
        r"warehouses/<int:warehouse_id>/transactions/",
        views.TransactionWarehouseView.as_view(),
        name="transaction-warehouse",
    ),
    path(
        r"products-for-certain-warehouse/<int:warehouse_id>/",
        views.ProductForCertainWarehouseView.as_view(),
        name="products-for-certain-warehouse",
    ),
    path(
        r"not-tool-warehouses/",
        views.NotToolWarehouseView.as_view(),
        name="not-tool-warehouse",
    ),
    path(
        r"not-tool-warehouse-exchange/",
        views.NotToolWarehouseViewExchange.as_view(),
        name="not-tool-warehouse-exchange",
    ),
    path(
        r"tool-products-with-extra-units/",
        views.ToolProductWithExtraUnitView.as_view(),
        name="tool-product-via-extra-unit",
    ),
    path(
        r"available-tool-for-warehouse/<int:warehouse_id>/",
        views.AvailableToolForWarehouseView.as_view(),
        name="available-tool-for-warehouse",
    ),
    path(r"transactions/", views.TransactionView.as_view(), name="transaction"),
    path(
        r"technician-borrow-stock/",
        views.TechnicianBorrowStock.as_view(),
        name="technician-borrow-stock",
    ),
    path(
        r"combined-products/",
        views.CombinedProductView.as_view(),
        name="combined-product-list",
    ),
    path(
        r"warehouses-list/",
        views.WarehouseListView.as_view(),
        name="warehouse-list",
    ),
    path(
        r"not-tool-warehouses-with-products/",
        views.NotToolWarehouseWithProductsView.as_view(),
        name="not-tool-warehouse-with-products",
    ),
    path(
        r"reports/prices/",
        views.PriceReportView.as_view(),
        name="price-report",
    ),
    path(
        r"reports/prices/<int:product_id>/",
        views.ProductPriceReportView.as_view(),
        name="product-price-report",
    ),
    path(
        r"reports/product-movement/",
        views.ProductMovementReportView.as_view(),
        name="product-movement-report",
    ),
    path(
        r"reports/borrowed-tools/",
        views.BorrowedToolsReportView.as_view(),
        name="borrowed-tools-report",
    ),
    path(
        r"reports/inventory-count/",
        views.InventoryCountReportView.as_view(),
        name="inventory-count-report",
    ),
    path(
        r"reports/transaction-detail/",
        views.TransactionDetailReportView.as_view(),
        name="transaction-detail-report",
    ),
    path(
        r"reports/items/",
        views.ProductExportView.as_view(),
        name="items-export",
    ),
    path(
        r"reports/warehouses/",
        views.WarehouseExportView.as_view(),
        name="warehouses-export",
    ),
    path(
        r"reports/category-movement/",
        views.CategoryMovementReportView.as_view(),
        name="category-movement-report",
    ),
    path(
        r"reports/product-stock-detail/",
        views.ProductStockDetailReportView.as_view(),
        name="product-stock-detail-report",
    ),
    path(
        r"reports/warehouse-movements/",
        views.WarehouseMovementReportView.as_view(),
        name="warehouse-movements-report",
    ),
]
