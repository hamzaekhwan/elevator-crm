from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.fields import AutoReferenceField
from apps.core.models import ActiveModel, ActiveSoftDeleteModel, TimeStampedModel


class WarehouseType(models.TextChoices):
    MAIN = "main", _("main")
    SUB = "sub", _("sub")
    TOOLS = "tools", _("tools")


class Warehouse(ActiveSoftDeleteModel):
    name = models.CharField(
        _("name"),
        max_length=150,
        unique=True,
        error_messages={"unique": _("A warehouse with this name already exists.")},
    )
    address = models.CharField(_("address"), max_length=255)
    warehouse_type = models.CharField(
        _("warehouse type"),
        max_length=10,
        choices=WarehouseType.choices,
        db_index=True,
    )
    branch = models.ForeignKey(
        "authentication.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="warehouses",
    )
    manager = models.ForeignKey(
        "authentication.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="managed_warehouses",
        verbose_name=_("manager"),
        limit_choices_to={"role": "sub_warehouse_manager"},
    )
    products = models.ManyToManyField("Product", through="WarehouseProduct")

    class Meta:
        db_table = "warehouses"
        verbose_name = _("warehouse")
        verbose_name_plural = _("warehouses")
        ordering = ["-created_at", "name"]

    def __str__(self) -> str:
        return self.name


class WarehouseProduct(TimeStampedModel):
    warehouse = models.ForeignKey("Warehouse", on_delete=models.CASCADE)
    product = models.ForeignKey(
        "Product", on_delete=models.CASCADE, related_name="warehouses"
    )

    class Meta:
        db_table = "warehouse_products"
        verbose_name = _("warehouse product")
        verbose_name_plural = _("warehouse products")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse", "product"],
                name="unique_warehouse_product",
                violation_error_message=_(
                    "A warehouse product with this warehouse and product already exists."
                ),
            )
        ]


class Category(TimeStampedModel):
    name = models.CharField(
        _("name"),
        max_length=150,
        unique=True,
        error_messages={"unique": _("A category with this field already exists.")},
    )

    class Meta:
        db_table = "categories"
        verbose_name = _("category")
        verbose_name_plural = _("categories")
        ordering = ["-created_at", "name"]

    def __str__(self) -> str:
        return self.name


class ProductType(models.TextChoices):
    GENERAL = "general", _("general category")
    COMBINED = "combined", _("combined category")
    TOOL = "tool", _("tools category")


class Product(ActiveModel):
    name = models.CharField(_("name"), max_length=150)
    code = models.CharField(
        _("code"),
        max_length=255,
        unique=True,
        error_messages={"unique": _("A product with this code already exists.")},
    )
    product_type = models.CharField(
        _("product type"), max_length=20, choices=ProductType.choices, db_index=True
    )
    description = models.TextField(_("description"), blank=True)
    min_quantity = models.DecimalField(
        _("min quantity"),
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    max_quantity = models.DecimalField(
        _("max quantity"),
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="products"
    )
    unit = models.ForeignKey("Unit", on_delete=models.CASCADE, related_name="products")

    class Meta:
        db_table = "products"
        verbose_name = _("product")
        verbose_name_plural = _("products")
        ordering = ["-created_at", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "product_type"],
                name="unique_product_name_type",
                violation_error_message=_(
                    "A product with this name and type already exists."
                ),
            )
        ]

    def __str__(self) -> str:
        return self.name


class GeneralProduct(Product):
    objects = Product.objects.filter(product_type=ProductType.GENERAL)

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.product_type = ProductType.GENERAL
        super().save(*args, **kwargs)


class CombinedProduct(TimeStampedModel):
    combined = models.ForeignKey(
        "Product",
        on_delete=models.CASCADE,
        related_name="components",
        limit_choices_to={"product_type": ProductType.COMBINED},
    )
    component = models.ForeignKey(
        "Product",
        on_delete=models.CASCADE,
        related_name="used_in_combine",
        limit_choices_to={"product_type": ProductType.GENERAL},
    )
    quantity = models.PositiveBigIntegerField(_("quantity"))

    class Meta:
        db_table = "combined_products"
        verbose_name = _("combined product")
        verbose_name_plural = _("combined products")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["combined", "component"],
                name="unique_combined_component",
                violation_error_message=_(
                    "A combined product with this combined and component already exists."
                ),
            )
        ]
        indexes = [
            models.Index(fields=["combined", "component"]),
        ]

    def __str__(self) -> str:
        return f"{self.combined} {self.component} - {self.quantity}"


class Unit(TimeStampedModel):
    name = models.CharField(
        _("name"),
        max_length=150,
        unique=True,
        error_messages={"unique": _("A unit with this name already exists.")},
    )

    class Meta:
        db_table = "units"
        verbose_name = _("unit")
        verbose_name_plural = _("units")
        ordering = ["-created_at", "name"]

    def __str__(self) -> str:
        return self.name


class ExtraUnit(TimeStampedModel):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="extra_units",
        limit_choices_to={"product_type__in": [ProductType.GENERAL, ProductType.TOOL]},
    )
    name = models.CharField(_("name"), max_length=150)
    quantity = models.DecimalField(
        _("quantity"),
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    class Meta:
        db_table = "extra_units"
        verbose_name = _("extra unit")
        verbose_name_plural = _("extra units")
        ordering = ["-created_at", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "name"],
                name="unique_product_name",
                violation_error_message=_(
                    "An extra unit with this product and name already exists."
                ),
            )
        ]

    def __str__(self) -> str:
        return f"{self.product} {self.name} - {self.quantity}"


class StockBalance(TimeStampedModel):
    quantity = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal("0")
    )
    avg_price = models.DecimalField(_("average price"), max_digits=10, decimal_places=2)
    eu_quantity_at_insert = models.DecimalField(
        _("eu quantity at insert"),
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
    )
    invoice_number = models.CharField(
        _("invoice number"),
        max_length=30,
        blank=True,
        null=True,
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="stock_balances",
    )
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name="stock_balances",
    )
    extra_unit = models.ForeignKey(
        ExtraUnit,
        on_delete=models.CASCADE,
        related_name="stock_balances",
        null=True,
        blank=True,
    )
    supplier = models.ForeignKey(
        "purchasing.Supplier",
        on_delete=models.CASCADE,
        related_name="stock_balances",
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "stock_balances"
        verbose_name = _("stock balance")
        verbose_name_plural = _("stocks balances")
        ordering = ["-created_at"]


class BorrowStock(TimeStampedModel):
    # model fields
    borrow_quantity = models.PositiveBigIntegerField(_("borrow quantity"))
    eu_quantity_at_borrow = models.PositiveBigIntegerField(
        _("eu quantity at borrow"), default=0
    )
    avg_price = models.DecimalField(
        _("average price"), max_digits=10, decimal_places=2, default=0
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="borrow_stocks",
    )
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name="borrow_stocks",
    )
    extra_unit = models.ForeignKey(
        ExtraUnit,
        on_delete=models.CASCADE,
        related_name="borrow_stocks",
        null=True,
        blank=True,
    )
    technician = models.ForeignKey(
        "authentication.Technician",
        on_delete=models.CASCADE,
        related_name="borrow_stocks",
    )
    transaction = models.ForeignKey(
        "Transaction",
        on_delete=models.CASCADE,
        related_name="borrow_stocks",
    )
    supplier = models.ForeignKey(  # ← إضافة هذا الحقل
        "purchasing.Supplier",
        on_delete=models.CASCADE,
        related_name="borrow_stocks",
        null=True,  # nullable لأنه ممكن ما يكون في supplier
        blank=True,
    )

    class Meta:
        db_table = "borrow_stocks"
        verbose_name = _("borrow stock")
        verbose_name_plural = _("borrow stocks")
        ordering = ["-created_at"]


class Transaction(TimeStampedModel):
    class TransactionType(models.TextChoices):
        IN = "in", _("in")
        OUT = "out", _("out")
        EXCHANGE = "exchange", _("exchange")
        RETURN = "return", _("return")
        BORROW = "borrow", _("borrow")
        MANUFACTURING = "manufacturing", _("manufacturing")
        ADJUSTMENT = "adjustment", _("adjustment")

    class AdjustmentType(models.TextChoices):
        POSITIVE = "positive", _("positive")
        NEGATIVE = "negative", _("negative")

    # model fields
    transaction_type = models.CharField(
        _("transaction type"), max_length=20, choices=TransactionType.choices
    )
    adjustment_type = models.CharField(  # noqa
        _("adjustment type"),
        max_length=20,
        choices=AdjustmentType.choices,
        blank=True,
        null=True,
    )
    reference_number = AutoReferenceField(prefix="ST")
    date = models.DateField(_("transaction date"))
    note = models.TextField(_("note"))
    invoice_number = models.CharField(
        _("invoice number"),
        max_length=30,
        blank=True,
        null=True,
    )

    # Forein Keys
    technician = models.ForeignKey(
        "authentication.Technician",
        on_delete=models.SET_NULL,
        related_name="transactions",
        blank=True,
        null=True,
    )
    created_by = models.ForeignKey(
        "authentication.User",
        on_delete=models.SET_NULL,
        related_name="created_transactions",
        blank=True,
        null=True,
        verbose_name=_("created by"),
    )
    source_warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.SET_NULL,
        related_name="source_transactions",
        blank=True,
        null=True,
    )
    target_warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.SET_NULL,
        related_name="target_transactions",
        blank=True,
        null=True,
    )
    linked_transaction = models.ForeignKey(
        "self",
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="mirror_transaction",
    )
    supplier = models.ForeignKey(
        "purchasing.Supplier",
        on_delete=models.SET_NULL,
        related_name="transactions",
        null=True,
        blank=True,
    )
    client = models.ForeignKey(
        "clients.Client", on_delete=models.SET_NULL, null=True, blank=True
    )
    contract = models.ForeignKey(
        "contracts.Contract", on_delete=models.SET_NULL, null=True, blank=True
    )
    elevators = models.ManyToManyField("elevators.Elevator")
    manufactured_product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        related_name="manufacturing_transactions",
        null=True,
        blank=True,
        verbose_name=_("manufactured product"),
        help_text=_("المنتج الذي تم تصنيعه في هذه الحركة (للتصنيع فقط)"),
    )

    class Meta:
        db_table = "stock_transactions"
        verbose_name = _("stock transaction")
        verbose_name_plural = _("stock transactions")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["target_warehouse"]),
            models.Index(fields=["source_warehouse", "target_warehouse"]),
            models.Index(fields=["transaction_type"]),
            models.Index(fields=["reference_number"]),
        ]


class TransactionItem(TimeStampedModel):
    # model fields
    quantity = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal("0")
    )
    eu_quantity_at_insert = models.DecimalField(
        _("eu quantity at insert"),
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    adjustment_net_difference = models.DecimalField(
        _("adjustment net difference"),
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_(
            "الفارق الصافي للتسوية (موجب أو سالب). يُستخدم فقط في حركات التسوية."
        ),
    )
    # Forein Keys
    transaction = models.ForeignKey(
        Transaction,
        on_delete=models.CASCADE,
        related_name="stock_transaction_items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="stock_transaction_items",
    )
    extra_unit = models.ForeignKey(
        ExtraUnit,
        on_delete=models.CASCADE,
        related_name="stock_transaction_items",
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "transaction_items"
        verbose_name = _("transaction item")
        verbose_name_plural = _("transactions items")
