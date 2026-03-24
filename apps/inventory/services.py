import logging
from collections import defaultdict
from decimal import Decimal

from django.apps import apps
from django.db import IntegrityError, transaction
from django.db.models import Avg, Exists, OuterRef, Sum
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError

from apps.clients.models import Client
from apps.contracts.models import Contract, ContractStatus
from apps.core.services.base import BaseService
from apps.core.services.utils import get_instance_or_raise
from apps.elevators.models import Elevator
from apps.inventory import selectors
from apps.inventory.models import (
    BorrowStock,
    CombinedProduct,
    ExtraUnit,
    Product,
    ProductType,
    StockBalance,
    Transaction,
    TransactionItem,
    Warehouse,
    WarehouseProduct,
    WarehouseType,
)


logger = logging.getLogger(__name__)

Supplier = apps.get_model("purchasing", "Supplier")
Technician = apps.get_model("authentication", "Technician")


class CombinedProductService:
    def add_combined_product(
        self, combined: Product, component: Product, quantity: int
    ) -> CombinedProduct:
        """
        Add a component to a combined product.

        Args:
            combined: The combined product
            component: The component to add
            quantity: Quantity of the component

        Returns:
            The created CombinedProduct instance

        Raises:
            ValidationError: If validation fails
        """
        self._validate_relationship(combined, component)
        return self._create_or_update_combined_product(combined, component, quantity)

    def add_combined_product_by_id(
        self, combined_id: int, component_id: int, quantity: int
    ) -> CombinedProduct:
        """
        Add a component to a combined product using IDs.

        Args:
            combined_id: ID of the combined product
            component_id: ID of the component
            quantity: Quantity of the component

        Returns:
            The created CombinedProduct instance

        Raises:
            ValidationError: If products not found or validation fails
        """
        combined = self._get_product_or_raise(combined_id, field_name="combined")
        component = self._get_product_or_raise(component_id, field_name="component")

        return self.add_combined_product(combined, component, quantity)

    def _create_or_update_combined_product(
        self, combined: Product, component: Product, quantity: int
    ) -> CombinedProduct:
        """Create a combined product record in the database."""
        try:
            instance = CombinedProduct.objects.create(
                combined=combined, component=component, quantity=quantity
            )
            logger.info(
                f"Create a new instance of CombinedProduct {instance.combined} - {instance.component}"
            )
            return instance
        except IntegrityError:
            instance = CombinedProduct.objects.get(
                combined=combined, component=component
            )
            instance.quantity = quantity
            instance.save(update_fields=["quantity", "updated_at"])
            logger.info(
                f"Update the quantity of CombinedProduct Instance with ID {instance.id} to be {instance.quantity}"
            )
            return instance

    def _get_product_or_raise(
        self, product_id: int, field_name: str = "product"
    ) -> Product:
        """
        Get a product by ID or raise ValidationError if not found.

        Args:
            product_id: The product ID
            field_name: Field name for error message

        Returns:
            The Product instance

        Raises:
            ValidationError: If product not found
        """
        product = selectors.get_product_by_id(product_id=product_id)
        if product is None:
            raise ValidationError(
                {field_name: _(f"Product with ID {product_id} does not exist.")}
            )
        return product

    def _validate_component_type(self, component: Product) -> None:
        """Validate that the component is a general product type."""
        if component.product_type != ProductType.GENERAL:
            raise ValidationError(
                {"component": _("The product must be a general product.")}
            )

    def _validate_combined_type(self, combined: Product) -> None:
        """Validate that the product is a combined product type."""
        if combined.product_type != ProductType.COMBINED:
            raise ValidationError(
                {"combined": _("The product must be a combined product.")}
            )

    def _validate_not_self_reference(
        self, combined: Product, component: Product
    ) -> None:
        """Validate that a product doesn't reference itself."""
        if combined.id == component.id:
            raise ValidationError(
                {"component": _("A product cannot contain itself as a component.")}
            )

    def _validate_no_duplicate_component(
        self, combined: Product, component: Product
    ) -> None:
        """Validate that the component isn't already added to this combined product."""
        if CombinedProduct.objects.filter(
            combined=combined, component=component
        ).exists():
            raise ValidationError(
                {
                    "component": _(
                        "This component is already added to the combined product."
                    )
                }
            )

    def _validate_relationship(self, combined: Product, component: Product) -> None:
        """Validate all business rules for combined product relationship."""
        self._validate_combined_type(combined)
        self._validate_component_type(component)
        self._validate_not_self_reference(combined, component)


class ExtraUnitService:
    def add_extra_unit_by_id(
        self, product_id: int, name: str, quantity: int
    ) -> ExtraUnit:
        product = self._get_product_or_raise(product_id=product_id)
        return self.add_extra_unit(product, name, quantity)

    def add_extra_unit(self, product: Product, name: str, quantity: int) -> ExtraUnit:
        self._validate_product_type(product)
        return self._create_or_update_extra_unit(product, name, quantity)

    def _create_or_update_extra_unit(
        self, product: Product, name: str, quantity: int
    ) -> ExtraUnit:
        try:
            instance = ExtraUnit.objects.create(
                product=product, name=name, quantity=quantity
            )
            logger.info(
                f"Create a new instance of ExtraUnit {instance.product} - {instance.name} - {instance.quantity}"
            )
            return instance
        except IntegrityError:
            instance = ExtraUnit.objects.get(product=product, name=name)
            instance.quantity = quantity
            instance.save(update_fields=["quantity", "updated_at"])
            logger.info(
                f"Update the quantity of ExtraUnit Instance with ID {instance.id} to be {instance.quantity}"
            )
            return instance

    def _get_product_or_raise(
        self, product_id: int, field_name: str = "product"
    ) -> Product:
        """
        Get a product by ID or raise ValidationError if not found.

        Args:
            product_id: The product ID
            field_name: Field name for error message

        Returns:
            The Product instance

        Raises:
            ValidationError: If product not found
        """
        product = selectors.get_product_by_id(product_id=product_id)
        if product is None:
            raise ValidationError(
                {field_name: _(f"Product with ID {product_id} does not exist.")}
            )
        return product

    def _validate_product_type(self, product: Product) -> None:
        if product.product_type == ProductType.COMBINED:
            raise ValidationError(
                {"product": _("combined product cannot have extra units.")}
            )


class StockBalanceService(BaseService):
    model_class = StockBalance

    @classmethod
    def _calculate_actual_quantity(cls, stock_balance) -> int:
        """
        حساب الكمية الفعلية للمنتج
        - إذا كان مع واحدة إضافية: quantity * eu_quantity_at_insert
        - إذا لم يكن: quantity
        """
        if stock_balance.extra_unit and stock_balance.eu_quantity_at_insert:
            return stock_balance.quantity * stock_balance.eu_quantity_at_insert
        return stock_balance.quantity

    @classmethod
    def _validate_create(cls, **kwargs) -> None:
        products = kwargs.get("products")
        warehouse_id = kwargs.get("warehouse_id")
        supplier_id = kwargs.get("supplier_id")

        if not products:
            raise ValidationError(_("Products list cannot be empty."))

        warehouse = get_instance_or_raise(Warehouse, id=warehouse_id)
        if supplier_id:
            get_instance_or_raise(Supplier, id=supplier_id)

        # جلب المنتجات دفعة واحدة
        product_ids = [p["id"] for p in products]
        existing_products = Product.objects.filter(id__in=product_ids)
        products_dict = {prod.id: prod for prod in existing_products}

        if len(products_dict) != len(set(product_ids)):
            raise ValidationError(_("Some products do not exist."))

        # ✅ التحقق من توافق نوع المنتج مع نوع المستودع
        if warehouse.warehouse_type == WarehouseType.TOOLS:
            non_tool_products = [
                prod.name
                for prod in existing_products
                if prod.product_type != ProductType.TOOL
            ]
            if non_tool_products:
                raise ValidationError(
                    _(
                        "Tools warehouse can only contain tool products. "
                        "Invalid products: {}"
                    ).format(", ".join(non_tool_products))
                )

        elif warehouse.warehouse_type in [WarehouseType.SUB, WarehouseType.MAIN]:
            tool_products = [
                prod.name
                for prod in existing_products
                if prod.product_type == ProductType.TOOL
            ]
            if tool_products:
                raise ValidationError(
                    _(
                        "Main and sub warehouses cannot contain tool products. "
                        "Invalid products: {}"
                    ).format(", ".join(tool_products))
                )

        # ✅ التحقق من نوع المنتج حسب نوع العملية (supplier_id)
        if supplier_id:
            # حركة إضافة: يجب أن تكون المنتجات عامة أو أدوات فقط (ليست مركبة)
            combined_products = [
                prod.name
                for prod in existing_products
                if prod.product_type == ProductType.COMBINED
            ]
            if combined_products:
                raise ValidationError(
                    _(
                        "Cannot add combined products with supplier. "
                        "Combined products can only be added through manufacturing. "
                        "Invalid products: {}"
                    ).format(", ".join(combined_products))
                )
        else:
            # حركة تصنيع: يجب أن تكون المنتجات مركبة فقط
            non_combined_products = [
                prod.name
                for prod in existing_products
                if prod.product_type != ProductType.COMBINED
            ]
            if non_combined_products:
                raise ValidationError(
                    _(
                        "Manufacturing operation only accepts combined products. "
                        "Invalid products: {}"
                    ).format(", ".join(non_combined_products))
                )

            # ✅ التحقق من توفر المكونات في المخزون
            for product_data in products:
                product_obj = products_dict[product_data["id"]]
                quantity_to_manufacture = product_data["quantity"]

                # جلب مكونات المنتج المركب
                components = CombinedProduct.objects.filter(
                    combined=product_obj
                ).select_related("component")

                if not components.exists():
                    raise ValidationError(
                        _("Product '{}' has no components defined.").format(
                            product_obj.name
                        )
                    )

                # التحقق من توفر كل مكون في المخزون
                for component in components:
                    required_quantity = component.quantity * quantity_to_manufacture

                    # جلب جميع أرصدة المكون في المستودع
                    stock_balances = StockBalance.objects.filter(
                        product=component.component,
                        warehouse_id=warehouse_id,
                    )

                    # حساب الكمية المتوفرة مع الأخذ بعين الاعتبار الواحدات الإضافية
                    available_quantity = sum(
                        cls._calculate_actual_quantity(sb) for sb in stock_balances
                    )

                    if available_quantity < required_quantity:
                        raise ValidationError(
                            {
                                "error": _(
                                    "Insufficient stock for component '{}'. "
                                    "Required: {}, Available: {}"
                                ).format(
                                    component.component.name,
                                    required_quantity,
                                    available_quantity,
                                )
                            }
                        )

        # جلب الوحدات الإضافية دفعة واحدة
        extra_unit_ids = [
            p["extra_unit_id"] for p in products if p.get("extra_unit_id")
        ]

        units_dict = {}
        if extra_unit_ids:
            existing_units = ExtraUnit.objects.filter(id__in=extra_unit_ids)
            units_dict = {unit.id: unit for unit in existing_units}

            if len(units_dict) != len(set(extra_unit_ids)):
                raise ValidationError(_("Some extra units do not exist."))

        # إضافة الـ objects للـ products list
        for product in products:
            product["product_obj"] = products_dict[product["id"]]
            product["extra_unit"] = units_dict.get(product.get("extra_unit_id"))

    @classmethod
    @transaction.atomic
    def create(cls, **kwargs) -> list[StockBalance]:
        cls._pre_create(**kwargs)
        products = kwargs.get("products")
        warehouse_id = kwargs.get("warehouse_id")
        supplier_id = kwargs.get("supplier_id")
        note = kwargs.get("note", "")
        invoice_number = kwargs.get("invoice_number")
        user = kwargs.get("user")
        date = kwargs.get("date")

        # ✅ تحديد نوع المعاملة بناءً على وجود المورد
        if supplier_id:
            transaction_type = Transaction.TransactionType.IN
        else:
            transaction_type = Transaction.TransactionType.MANUFACTURING

        # ✅ استخراج المنتج النهائي المُصنَّع (في حالة التصنيع)
        manufactured_product_id = None
        if not supplier_id and products:
            # في حالة التصنيع، products تحتوي على المنتج النهائي المُصنَّع
            manufactured_product_id = products[0]["product_obj"].id

        # ✅ في حالة التصنيع: إنشاء معاملة OUT للخصم أولاً
        deduction_transaction = None
        if not supplier_id:
            deduction_transaction = Transaction.objects.create(
                transaction_type=Transaction.TransactionType.OUT,
                source_warehouse_id=warehouse_id,
                date=date,
                note=f"خصم مكونات للتصنيع - {note}" if note else "خصم مكونات للتصنيع",
                created_by=user,
            )

        # ✅ إنشاء معاملة IN أو MANUFACTURING
        stock_transaction = Transaction.objects.create(
            transaction_type=transaction_type,
            target_warehouse_id=warehouse_id,
            date=date,
            note=note,
            invoice_number=invoice_number,
            supplier_id=supplier_id,
            linked_transaction=deduction_transaction if deduction_transaction else None,
            created_by=user,
            manufactured_product_id=manufactured_product_id,
        )

        stock_balances = []
        transaction_items = []
        deduction_items = []

        # ✅ في حالة التصنيع: خصم المكونات من المخزون
        if not supplier_id:
            for product in products:
                product_obj = product["product_obj"]
                quantity_to_manufacture = product["quantity"]

                # جلب مكونات المنتج المركب
                components = CombinedProduct.objects.filter(
                    combined=product_obj
                ).select_related("component")

                for component in components:
                    required_quantity = component.quantity * quantity_to_manufacture

                    # جلب أرصدة المكون من المستودع (FIFO)
                    stock_balances_to_deduct = StockBalance.objects.filter(
                        product=component.component,
                        warehouse_id=warehouse_id,
                    ).order_by("created_at")

                    remaining_to_deduct = required_quantity

                    # خصم الكمية من الأرصدة الموجودة
                    for stock_balance in stock_balances_to_deduct:
                        if remaining_to_deduct <= 0:
                            break

                        # حساب الكمية الفعلية المتوفرة في هذا الصف
                        actual_available = cls._calculate_actual_quantity(stock_balance)

                        if actual_available >= remaining_to_deduct:
                            # الكمية المتوفرة كافية
                            if (
                                stock_balance.extra_unit
                                and stock_balance.eu_quantity_at_insert
                            ):
                                # حساب كم وحدة إضافية نحتاج خصمها
                                units_to_deduct = (
                                    remaining_to_deduct
                                    / stock_balance.eu_quantity_at_insert
                                )
                                stock_balance.quantity -= int(units_to_deduct)
                                if (
                                    remaining_to_deduct
                                    % stock_balance.eu_quantity_at_insert
                                    != 0
                                ):
                                    # إذا كان هناك باقي، نخصم وحدة إضافية كاملة
                                    stock_balance.quantity -= 1
                            else:
                                stock_balance.quantity -= remaining_to_deduct

                            remaining_to_deduct = 0
                        else:
                            # نخصم كل ما هو متوفر في هذا الصف
                            remaining_to_deduct -= actual_available
                            stock_balance.quantity = 0

                        stock_balance.save()

                    # تسجيل حركة الخصم في معاملة OUT
                    deduction_items.append(
                        TransactionItem(
                            transaction=deduction_transaction,
                            product=component.component,
                            quantity=component.quantity * quantity_to_manufacture,
                            extra_unit=None,
                            eu_quantity_at_insert=None,
                        )
                    )

        # ✅ إضافة المنتجات المصنعة أو المشتراة للمخزون
        for product in products:
            stock_balance = StockBalance(
                product=product["product_obj"],
                warehouse_id=warehouse_id,
                supplier_id=supplier_id,
                quantity=product["quantity"],
                avg_price=product["avg_price"],
                extra_unit=product["extra_unit"],
                eu_quantity_at_insert=product["extra_unit"].quantity
                if product.get("extra_unit")
                else None,
                invoice_number=invoice_number,
            )
            stock_balances.append(stock_balance)

            # ✅ إنشاء TransactionItem للمنتج المضاف
            transaction_items.append(
                TransactionItem(
                    transaction=stock_transaction,
                    product=product["product_obj"],
                    quantity=product["quantity"],
                    extra_unit=product.get("extra_unit"),
                    eu_quantity_at_insert=product["extra_unit"].quantity
                    if product.get("extra_unit")
                    else None,
                )
            )

        instances = StockBalance.objects.bulk_create(
            stock_balances, ignore_conflicts=True
        )

        # ✅ إنشاء TransactionItems للخصم (إن وجد)
        if deduction_items:
            TransactionItem.objects.bulk_create(deduction_items)

        # ✅ إنشاء TransactionItems للإضافة
        TransactionItem.objects.bulk_create(transaction_items)

        WarehouseProduct.objects.bulk_create(
            [
                WarehouseProduct(
                    warehouse_id=warehouse_id,
                    product_id=instance.product_id,
                )
                for instance in instances
            ],
            ignore_conflicts=True,
        )

        return instances


class TransactionService:
    """
    خدمة إدارة العمليات على المخزون والاستعارة والتسوية
    """

    # ==================== Public Methods ====================

    @classmethod
    @transaction.atomic
    def create_exchange_transaction(cls, **data):
        """
        إنشاء عملية صرف/تبديل من المستودع للعميل/العقد
        """
        warehouse_id = data.get("warehouse_id")  # ✅ استخدام warehouse_id
        client_id = data.get("client_id")
        contract_id = data.get("contract_id")
        elevator_ids = data.get("elevator_ids", [])
        user = data.get("user")
        products = data.pop("items", [])

        # التحقق من البيانات الأساسية
        cls._validate_items_not_empty(products)

        # التحقق والحصول على الـ objects
        validated_data = cls._validate_exchange_requirements(
            warehouse_id, client_id, contract_id, elevator_ids, products
        )

        # جلب بيانات المنتجات
        products_data = cls._fetch_and_validate_products(products, None)

        # معالجة العناصر
        normalized_items = cls._normalize_items(products)

        # التحقق من توفر المخزون
        cls._validate_stock_availability(
            warehouse_id,  # ✅ استخدام warehouse_id
            validated_data["warehouse"].name,
            normalized_items,
            products_data,
        )

        # إنشاء معاملة EXCHANGE
        transaction_data = cls._prepare_transaction_data(
            data,
            Transaction.TransactionType.EXCHANGE,
            source_warehouse_id=warehouse_id,  # ✅ نستخدم warehouse_id ونمرره كـ source_warehouse_id للـ Transaction
            client_id=client_id,
            contract_id=contract_id,
            created_by=user,
        )
        exchange_transaction = Transaction.objects.create(**transaction_data)

        # ربط المصاعد بالمعاملة
        if elevator_ids:
            exchange_transaction.elevators.set(elevator_ids)

        # خصم من المخزون
        records_to_delete = []
        records_to_update = []

        for item in normalized_items:
            cls._deduct_from_stock(
                warehouse_id,  # ✅ استخدام warehouse_id
                item["id"],
                item["total_required_quantity"],
                records_to_delete,
                records_to_update,
            )

        # تنفيذ العمليات المجمعة
        if records_to_delete:
            StockBalance.objects.filter(id__in=records_to_delete).delete()

        if records_to_update:
            StockBalance.objects.bulk_update(records_to_update, ["quantity"])

        # تنظيف السجلات الفارغة
        cls._cleanup_empty_warehouse_products(
            warehouse_id,
            [item["id"] for item in normalized_items],  # ✅ استخدام warehouse_id
        )

        # إنشاء سجلات العملية
        cls._create_transaction_items(exchange_transaction.id, normalized_items)

        return exchange_transaction

    @classmethod
    def _validate_exchange_requirements(
        cls, warehouse_id, client_id, contract_id, elevator_ids, products
    ):
        """
        التحقق من متطلبات الصرف/التبديل وإرجاع الـ objects

        Returns:
            dict: {
                'warehouse': Warehouse object,
                'client': Client object,
                'contract': Contract object,
                'elevators': list of Elevator objects
            }
        """
        # التحقق من وجود المستودع
        if not warehouse_id:
            raise ValidationError(
                {
                    "warehouse_id": _("Warehouse is required for exchange.")
                }  # ✅ تغيير المفتاح
            )

        warehouse = get_instance_or_raise(Warehouse, id=warehouse_id)

        # التحقق من وجود العميل
        if not client_id:
            raise ValidationError({"client_id": _("Client is required for exchange.")})

        client = get_instance_or_raise(Client, id=client_id)

        # التحقق من وجود العقد
        if not contract_id:
            raise ValidationError(
                {"contract_id": _("Contract is required for exchange.")}
            )

        contract = get_instance_or_raise(Contract, id=contract_id)

        allowed_statuses = [
            ContractStatus.STAGE_ONE,
            ContractStatus.PRE_STAGE_TWO,
            ContractStatus.STAGE_TWO,
            ContractStatus.PRE_STAGE_THREE,
            ContractStatus.STAGE_THREE,
            ContractStatus.MAINTENANCE,
            ContractStatus.CLEARED,
        ]
        if contract.status not in allowed_statuses:
            raise ValidationError(
                {
                    "contract_id": _(
                        "Cannot create exchange for contract '{}'. "
                        "Contract must be in one of the following stages: Stage One, Stage Two, or Stage Three. "
                        "Current status: {}"
                    ).format(contract.contract_number, contract.get_status_display())
                }
            )

        # ✅ التحقق من أن العقد ينتمي للعميل
        if contract.client_id != client_id:
            raise ValidationError(
                {
                    "contract_id": _(
                        "Contract '{}' does not belong to client '{}'."
                    ).format(
                        contract.contract_number,
                        client.full_name_ar
                        if hasattr(client, "full_name_ar")
                        else client.id,
                    )
                }
            )

        elevators = []
        # ✅ التحقق من المصاعد
        if elevator_ids:
            # التحقق من وجود المصاعد
            elevators = list(Elevator.objects.filter(id__in=elevator_ids))

            if len(elevators) != len(elevator_ids):
                missing_ids = set(elevator_ids) - set(e.id for e in elevators)
                raise ValidationError(
                    {
                        "elevator_ids": _(
                            "Some elevators do not exist. Missing IDs: {ids}"
                        ).format(ids=", ".join(map(str, missing_ids)))
                    }
                )

            # ✅ التحقق من أن المصاعد تنتمي للعقد
            invalid_elevators = []
            for elevator in elevators:
                if elevator.contract_id != contract_id:
                    elevator_name = (
                        getattr(elevator, "elevator_no", None)
                        or getattr(elevator, "code", None)
                        or f"ID:{elevator.id}"
                    )
                    invalid_elevators.append(elevator_name)

            if invalid_elevators:
                raise ValidationError(
                    {
                        "elevator_ids": _(
                            "The following elevators do not belong to contract '{}': {}"
                        ).format(contract.contract_number, ", ".join(invalid_elevators))
                    }
                )

        return {
            "warehouse": warehouse,
            "client": client,
            "contract": contract,
            "elevators": elevators,
        }

    @classmethod
    @transaction.atomic
    def create_adjustment_transaction(cls, **data):
        """
        إنشاء عملية تسوية المخزون - حذف كامل وإدخال جديد
        """
        warehouse_id = data.get("warehouse_id")
        products = data.pop("items", [])
        note = data.get("note", "")  # noqa
        user = data.get("user")

        # التحقق من البيانات الأساسية
        cls._validate_items_not_empty(products)

        # جلب بيانات المنتجات والمستودع
        products_data = cls._fetch_and_validate_products(products, None)
        warehouse = get_instance_or_raise(Warehouse, id=warehouse_id)  # noqa

        # ✅ حساب avg_price لكل منتج قبل الحذف
        product_ids = [p.get("product_id") or p.get("id") for p in products]
        avg_prices = cls._calculate_avg_prices_before_deletion(
            warehouse_id, product_ids
        )

        # حساب الفروقات قبل الحذف (للتقرير)
        adjustment_items = cls._calculate_adjustments(
            warehouse_id, products, products_data
        )

        # إضافة avg_price و supplier_id لكل عنصر
        for item in adjustment_items:
            price_data = avg_prices.get(
                item["id"], {"avg_price": Decimal("0"), "supplier_id": None}
            )
            item["avg_price"] = price_data["avg_price"]
            item["supplier_id"] = price_data["supplier_id"]

        # تصنيف المنتجات
        products_with_stock = [
            item for item in adjustment_items if item["quantity"] > 0
        ]
        products_zero_stock = [
            item for item in adjustment_items if item["quantity"] == 0
        ]
        positive_items = [item for item in adjustment_items if item["difference"] > 0]
        negative_items = [item for item in adjustment_items if item["difference"] < 0]

        # ✅ حذف كل StockBalance القديم للمنتجات
        StockBalance.objects.filter(
            warehouse_id=warehouse_id, product_id__in=product_ids
        ).delete()

        positive_transaction = None
        negative_transaction = None
        new_stock_balances = []

        # ✅ إنشاء معاملة حسب نوع التسوية الغالب
        if positive_items and not negative_items:
            # كل التسوية إيجابية
            transaction_data = cls._prepare_transaction_data(
                data,
                Transaction.TransactionType.ADJUSTMENT,
                target_warehouse_id=warehouse_id,
                adjustment_type=Transaction.AdjustmentType.POSITIVE,
                created_by=user,
            )
            positive_transaction = Transaction.objects.create(**transaction_data)

            # ✅ استخدام الدالة الجديدة بدون إنشاء TransactionItems
            new_stock_balances = cls._create_new_stock_balances_for_adjustment(
                warehouse_id, products_with_stock
            )

            # ✅ تسجيل TransactionItems مع الفروقات (مرة واحدة فقط)
            cls._create_adjustment_transaction_items(
                positive_transaction, None, adjustment_items
            )

        elif negative_items and not positive_items:
            # كل التسوية سلبية
            transaction_data = cls._prepare_transaction_data(
                data,
                Transaction.TransactionType.ADJUSTMENT,
                source_warehouse_id=warehouse_id,
                adjustment_type=Transaction.AdjustmentType.NEGATIVE,
                created_by=user,
            )
            negative_transaction = Transaction.objects.create(**transaction_data)

            # ✅ استخدام الدالة الجديدة بدون إنشاء TransactionItems
            new_stock_balances = cls._create_new_stock_balances_for_adjustment(
                warehouse_id, products_with_stock
            )

            # ✅ تسجيل TransactionItems مع الفروقات (مرة واحدة فقط)
            cls._create_adjustment_transaction_items(
                None, negative_transaction, adjustment_items
            )

        elif positive_items and negative_items:
            # تسوية مختلطة - إنشاء معاملتين
            positive_data = cls._prepare_transaction_data(
                data,
                Transaction.TransactionType.ADJUSTMENT,
                target_warehouse_id=warehouse_id,
                adjustment_type=Transaction.AdjustmentType.POSITIVE,
                created_by=user,
            )
            positive_transaction = Transaction.objects.create(**positive_data)

            negative_data = cls._prepare_transaction_data(
                data,
                Transaction.TransactionType.ADJUSTMENT,
                source_warehouse_id=warehouse_id,
                adjustment_type=Transaction.AdjustmentType.NEGATIVE,
                created_by=user,
            )
            negative_transaction = Transaction.objects.create(**negative_data)

            # ✅ استخدام الدالة الجديدة بدون إنشاء TransactionItems
            new_stock_balances = cls._create_new_stock_balances_for_adjustment(
                warehouse_id, products_with_stock
            )

            # ✅ تسجيل TransactionItems للمعاملتين مع الفروقات (مرة واحدة فقط)
            cls._create_adjustment_transaction_items(
                positive_transaction, negative_transaction, adjustment_items
            )
        else:
            # لا يوجد تغيير (كل المنتجات بنفس الكمية أو صفر)
            if products_with_stock:
                transaction_data = cls._prepare_transaction_data(
                    data,
                    Transaction.TransactionType.ADJUSTMENT,
                    target_warehouse_id=warehouse_id,
                    adjustment_type=Transaction.AdjustmentType.POSITIVE,
                    created_by=user,
                )
                positive_transaction = Transaction.objects.create(**transaction_data)

                # ✅ استخدام الدالة الجديدة بدون إنشاء TransactionItems
                new_stock_balances = cls._create_new_stock_balances_for_adjustment(
                    warehouse_id, products_with_stock
                )

                # ✅ تسجيل TransactionItems (مرة واحدة فقط)
                cls._create_adjustment_transaction_items(
                    positive_transaction, None, adjustment_items
                )

        # ✅ تنظيف WarehouseProduct للمنتجات ذات الكمية صفر
        if products_zero_stock:
            cls._cleanup_empty_warehouse_products(
                warehouse_id, [item["id"] for item in products_zero_stock]
            )

        # ✅ جلب البيانات الجديدة من StockBalance
        new_stock_data = cls._get_current_stock_balances(warehouse_id, product_ids)

        return {
            "positive_transaction": positive_transaction,
            "negative_transaction": negative_transaction,
            "adjustments": adjustment_items,
            "new_stock_balances": new_stock_data,
            "summary": {
                "total_products": len(adjustment_items),
                "positive_adjustments": len(positive_items),
                "negative_adjustments": len(negative_items),
                "no_change": len(adjustment_items)
                - len(positive_items)
                - len(negative_items),
                "zero_stock": len(products_zero_stock),
            },
        }

    @classmethod
    @transaction.atomic
    def create_return_transaction(cls, **data):
        """
        إنشاء عملية إرجاع أدوات من التقني إلى المستودع
        """
        warehouse_id = data.get("warehouse_id")
        technician_id = data.get("technician_id")
        user = data.get("user")
        products = data.pop("items", [])

        # التحقق من البيانات الأساسية
        cls._validate_items_not_empty(products)

        # جلب بيانات المنتجات والمستودع مرة واحدة
        products_data = cls._fetch_and_validate_products(products, ProductType.TOOL)
        warehouse = cls._validate_warehouse(
            warehouse_id, WarehouseType.TOOLS, "warehouse_id"
        )
        technician = get_instance_or_raise(Technician, id=technician_id)

        # معالجة العناصر
        normalized_items = cls._normalize_items(products)

        # التحقق من توفر الكميات مع تمرير البيانات للرسائل
        cls._validate_borrowed_stock_availability(
            warehouse_id,
            warehouse.name,
            technician_id,
            technician.full_name,
            normalized_items,
            products_data,
        )

        # إنشاء العملية
        transaction_data = cls._prepare_transaction_data(
            data,
            Transaction.TransactionType.RETURN,
            target_warehouse_id=warehouse_id,
            technician_id=technician_id,
            created_by=user,
        )
        return_transaction = Transaction.objects.create(**transaction_data)

        # إرجاع الأدوات من الاستعارة إلى المخزون
        cls._return_borrowed_stock_to_warehouse(
            warehouse_id, technician_id, normalized_items, return_transaction
        )

        # إنشاء سجلات العملية
        cls._create_transaction_items(return_transaction.id, normalized_items)

        return return_transaction

    @classmethod
    @transaction.atomic
    def create_borrow_transaction(cls, **data):
        """
        إنشاء عملية استعارة أدوات من المستودع للتقني
        """
        source_warehouse_id = data.get("source_warehouse_id")
        technician_id = data.get("technician_id")
        user = data.get("user")
        products = data.pop("items", [])

        # التحقق من البيانات الأساسية
        cls._validate_items_not_empty(products)

        # جلب بيانات المنتجات والمستودع مرة واحدة
        products_data = cls._fetch_and_validate_products(products, ProductType.TOOL)
        warehouse = cls._validate_warehouse(
            source_warehouse_id, WarehouseType.TOOLS, "source_warehouse_id"
        )
        technician = get_instance_or_raise(Technician, id=technician_id)  # noqa

        # معالجة العناصر
        normalized_items = cls._normalize_items(products)

        # التحقق من توفر المخزون مع تمرير البيانات للرسائل
        cls._validate_stock_availability(
            source_warehouse_id, warehouse.name, normalized_items, products_data
        )

        # إنشاء العملية
        transaction_data = cls._prepare_transaction_data(
            data,
            Transaction.TransactionType.BORROW,
            source_warehouse_id=source_warehouse_id,
            technician_id=technician_id,
            created_by=user,
        )
        borrow_transaction = Transaction.objects.create(**transaction_data)

        # خصم المخزون وإنشاء سجلات الاستعارة
        cls._deduct_stock_and_create_borrowed_records(
            source_warehouse_id, normalized_items, borrow_transaction, technician_id
        )

        # إنشاء سجلات العملية
        cls._create_transaction_items(borrow_transaction.id, normalized_items)

        return borrow_transaction

    @classmethod
    @transaction.atomic
    def create_out_in_transaction(cls, **data):
        """
        إنشاء عملية نقل بين مستودعين (خروج ودخول)
        """
        source_warehouse_id = data.get("source_warehouse_id")
        target_warehouse_id = data.get("target_warehouse_id")
        user = data.get("user")
        products = data.pop("items", [])

        # التحقق من البيانات
        cls._validate_warehouses_different(source_warehouse_id, target_warehouse_id)
        cls._validate_items_not_empty(products)

        # جلب بيانات المنتجات والمستودعات مرة واحدة
        products_data = cls._fetch_and_validate_products(products, None)
        source_warehouse = get_instance_or_raise(Warehouse, id=source_warehouse_id)
        target_warehouse = get_instance_or_raise(Warehouse, id=target_warehouse_id)  # noqa

        # معالجة العناصر
        normalized_items = cls._normalize_items(products)

        # التحقق من توفر المخزون
        cls._validate_stock_availability(
            source_warehouse_id, source_warehouse.name, normalized_items, products_data
        )

        # إنشاء عمليتي الخروج والدخول
        out_data = cls._prepare_transaction_data(
            data,
            Transaction.TransactionType.OUT,
            source_warehouse_id=source_warehouse_id,
            target_warehouse_id=target_warehouse_id,
            created_by=user,
        )
        out_transaction = Transaction.objects.create(**out_data)

        in_data = cls._prepare_transaction_data(
            data,
            Transaction.TransactionType.IN,
            source_warehouse_id=source_warehouse_id,
            target_warehouse_id=target_warehouse_id,
            linked_transaction=out_transaction,
            created_by=user,
        )
        in_transaction = Transaction.objects.create(**in_data)

        # نقل المخزون
        cls._transfer_stock_between_warehouses(
            source_warehouse_id, target_warehouse_id, normalized_items
        )

        # تنظيف السجلات الفارغة
        cls._cleanup_empty_warehouse_products(
            source_warehouse_id, [item["id"] for item in normalized_items]
        )

        # إنشاء سجلات العملية
        cls._create_transaction_items(out_transaction.id, normalized_items)

        return out_transaction, in_transaction

    # ==================== Validation Methods ====================

    @classmethod
    def _validate_items_not_empty(cls, items):
        """التحقق من أن قائمة العناصر ليست فارغة"""
        if not items:
            raise ValidationError({"items": _("Items list cannot be empty.")})

    @classmethod
    def _fetch_and_validate_products(cls, products, product_type=None):
        """
        جلب بيانات المنتجات والتحقق من وجودها (Optimized)
        """
        product_ids = set([p["id"] if "id" in p else p["product_id"] for p in products])

        # جلب المنتجات مع كل البيانات المطلوبة في استعلام واحد
        query = Product.objects.filter(id__in=product_ids)

        if product_type:
            query = query.filter(product_type=product_type)

        # جلب البيانات المطلوبة فقط لتحسين الأداء
        existing_products = query.select_related("category").only(
            "id", "name", "product_type", "category__name"
        )

        # تحويل إلى dictionary للوصول السريع O(1)
        products_dict = {
            prod.id: {
                "id": prod.id,
                "name": prod.name,
                "object": prod,
            }
            for prod in existing_products
        }

        # التحقق من وجود جميع المنتجات
        if len(products_dict) != len(product_ids):
            missing_ids = product_ids - set(products_dict.keys())
            raise ValidationError(
                {
                    "items": _("Some products do not exist. Missing IDs: {ids}").format(
                        ids=", ".join(map(str, missing_ids))
                    )
                }
            )

        return products_dict

    @classmethod
    def _validate_warehouse(cls, warehouse_id, expected_type, field_name):
        """التحقق من نوع المستودع"""
        warehouse = get_instance_or_raise(Warehouse, id=warehouse_id)

        if warehouse.warehouse_type != expected_type:
            error_message = (
                _("Warehouse '{warehouse_name}' must be a tools warehouse.").format(
                    warehouse_name=warehouse.name
                )
                if field_name == "warehouse_id"
                else _(
                    "Source warehouse '{warehouse_name}' must be a tools warehouse."
                ).format(warehouse_name=warehouse.name)
            )
            raise ValidationError({field_name: error_message})

        return warehouse

    @classmethod
    def _validate_warehouses_different(cls, source_id, target_id):
        """التحقق من أن المستودعين مختلفين"""
        if source_id == target_id:
            raise ValidationError(
                {
                    "source_warehouse_id": _(
                        "Source and target warehouses cannot be the same."
                    )
                }
            )

    @classmethod
    def _validate_stock_availability(
        cls, warehouse_id, warehouse_name, items, products_data
    ):
        """
        التحقق من توفر الكميات المطلوبة في المخزون (Optimized)
        """
        # جلب جميع الكميات المتوفرة في استعلام واحد
        product_ids = [item["id"] for item in items]

        stock_quantities = (
            StockBalance.objects.filter(
                warehouse_id=warehouse_id, product_id__in=product_ids
            )
            .values("product_id")
            .annotate(
                total_quantity=Sum("quantity"),
                total_eu_quantity=Sum("eu_quantity_at_insert"),
            )
        )

        # تحويل إلى dictionary للوصول السريع
        stock_dict = {}
        for stock in stock_quantities:
            product_id = stock["product_id"]
            # حساب الكمية الإجمالية بالوحدة الأساسية
            if stock["total_eu_quantity"]:
                total = stock["total_quantity"] * stock["total_eu_quantity"]
            else:
                total = stock["total_quantity"] or 0
            stock_dict[product_id] = total

        # التحقق من كل منتج
        for item in items:
            product_id = item["id"]
            available = stock_dict.get(product_id, 0)
            required = item["total_required_quantity"]

            if available < required:
                product_name = products_data.get(product_id, {}).get(
                    "name", f"ID:{product_id}"
                )

                raise ValidationError(
                    {
                        "items": _(
                            "Not enough stock for product '{product_name}' in warehouse '{warehouse_name}'. "
                            "Required: {required}, Available: {available}"
                        ).format(
                            product_name=product_name,
                            warehouse_name=warehouse_name,
                            required=required,
                            available=available,
                        )
                    }
                )

    @classmethod
    def _validate_borrowed_stock_availability(
        cls,
        warehouse_id,
        warehouse_name,
        technician_id,
        technician_name,
        items,
        products_data,
    ):
        """
        التحقق من توفر الكميات المستعارة للإرجاع (Optimized)
        """
        # جلب جميع الكميات المستعارة في استعلام واحد
        product_ids = [item["id"] for item in items]

        borrowed_quantities = (
            BorrowStock.objects.filter(
                warehouse_id=warehouse_id,
                product_id__in=product_ids,
                technician_id=technician_id,
            )
            .values("product_id")
            .annotate(
                total_quantity=Sum("borrow_quantity"),
                total_eu_quantity=Sum("eu_quantity_at_borrow"),
            )
        )

        # تحويل إلى dictionary للوصول السريع
        borrowed_dict = {}
        for borrowed in borrowed_quantities:
            product_id = borrowed["product_id"]
            # حساب الكمية الإجمالية بالوحدة الأساسية
            if borrowed["total_eu_quantity"]:
                total = borrowed["total_quantity"] * borrowed["total_eu_quantity"]
            else:
                total = borrowed["total_quantity"] or 0
            borrowed_dict[product_id] = total

        # التحقق من كل منتج
        for item in items:
            product_id = item["id"]
            borrowed = borrowed_dict.get(product_id, 0)
            required = item["quantity"]

            if borrowed < required:
                product_name = products_data.get(product_id, {}).get(
                    "name", f"ID:{product_id}"
                )

                raise ValidationError(
                    {
                        "items": _(
                            "Not enough borrowed stock for product '{product_name}' "
                            "by technician '{technician_name}' in warehouse '{warehouse_name}'. "
                            "Required: {required}, Available: {available}"
                        ).format(
                            product_name=product_name,
                            technician_name=technician_name,
                            warehouse_name=warehouse_name,
                            required=required,
                            available=borrowed,
                        )
                    }
                )

    @classmethod
    def _calculate_avg_prices_before_deletion(cls, warehouse_id, product_ids):
        """
        حساب متوسط السعر و المورد لكل منتج قبل الحذف
        يرجع dict يحتوي على avg_price و supplier_id
        """
        prices_dict = {}

        # جلب آخر StockBalance لكل منتج في المستودع (FIFO: نأخذ أول سجل)
        for product_id in product_ids:
            last_stock = (
                StockBalance.objects.filter(
                    warehouse_id=warehouse_id, product_id=product_id
                )
                .order_by("created_at")  # FIFO: أول سجل
                .first()
            )

            if last_stock:
                # حساب avg_price من جميع سجلات المنتج في المستودع
                avg_price = StockBalance.objects.filter(
                    warehouse_id=warehouse_id, product_id=product_id
                ).aggregate(avg=Avg("avg_price"))["avg"] or Decimal("0")

                prices_dict[product_id] = {
                    "avg_price": avg_price,
                    "supplier_id": last_stock.supplier_id,
                }
            else:
                # إذا لم يكن هناك سجلات في المستودع، نأخذ من كل المخزون
                global_stock = (
                    StockBalance.objects.filter(product_id=product_id)
                    .order_by("created_at")
                    .first()
                )

                if global_stock:
                    global_avg = StockBalance.objects.filter(
                        product_id=product_id
                    ).aggregate(avg=Avg("avg_price"))["avg"] or Decimal("0")
                    prices_dict[product_id] = {
                        "avg_price": global_avg,
                        "supplier_id": global_stock.supplier_id,
                    }
                else:
                    prices_dict[product_id] = {
                        "avg_price": Decimal("0"),
                        "supplier_id": None,
                    }

        return prices_dict

    @classmethod
    def _create_new_stock_balances(cls, warehouse_id, items, transaction):
        """
        إنشاء StockBalance جديد بالكمية المدخلة
        """
        new_stock_balances = []
        new_warehouse_products = []
        transaction_items = []

        for item in items:
            # إنشاء StockBalance جديد بالكمية المدخلة (quantity وليس actual_quantity)
            stock_balance = StockBalance(
                product_id=item["id"],
                warehouse_id=warehouse_id,
                quantity=item["quantity"],  # ✅ الكمية المدخلة (عدد الوحدات/الصناديق)
                eu_quantity_at_insert=item.get(
                    "eu_quantity_at_insert"
                ),  # ✅ الوحدة الإضافية
                avg_price=item.get("avg_price", Decimal("0")),
                supplier_id=item.get(
                    "supplier_id"
                ),  # ✅ الحفاظ على المورد الأصلي (FIFO)
                extra_unit_id=None,  # يمكن إضافته لاحقاً إذا لزم
            )
            new_stock_balances.append(stock_balance)

            # إضافة WarehouseProduct
            warehouse_product = WarehouseProduct(
                warehouse_id=warehouse_id,
                product_id=item["id"],
            )
            new_warehouse_products.append(warehouse_product)

            # تسجيل TransactionItem بالكمية المدخلة
            transaction_items.append(
                TransactionItem(
                    transaction=transaction,
                    product_id=item["id"],
                    quantity=item["quantity"],  # ✅ الكمية المدخلة
                    eu_quantity_at_insert=item.get("eu_quantity_at_insert") or None,
                    extra_unit=None,
                )
            )

        # تنفيذ العمليات المجمعة
        if new_warehouse_products:
            WarehouseProduct.objects.bulk_create(
                new_warehouse_products, ignore_conflicts=True
            )

        if new_stock_balances:
            StockBalance.objects.bulk_create(new_stock_balances)

        if transaction_items:
            TransactionItem.objects.bulk_create(transaction_items)

        return new_stock_balances

    @classmethod
    def _create_new_stock_balances_for_adjustment(cls, warehouse_id, items):
        """
        إنشاء StockBalance جديد للتسوية - بدون إنشاء TransactionItems
        (TransactionItems يتم إنشاؤها في _create_adjustment_transaction_items)
        """
        new_stock_balances = []
        new_warehouse_products = []

        for item in items:
            # إنشاء StockBalance جديد بالكمية المدخلة
            stock_balance = StockBalance(
                product_id=item["id"],
                warehouse_id=warehouse_id,
                quantity=item["quantity"],
                eu_quantity_at_insert=item.get("eu_quantity_at_insert"),
                avg_price=item.get("avg_price", Decimal("0")),
                supplier_id=item.get("supplier_id"),
                extra_unit_id=None,
            )
            new_stock_balances.append(stock_balance)

            # إضافة WarehouseProduct
            warehouse_product = WarehouseProduct(
                warehouse_id=warehouse_id,
                product_id=item["id"],
            )
            new_warehouse_products.append(warehouse_product)

        # تنفيذ العمليات المجمعة
        if new_warehouse_products:
            WarehouseProduct.objects.bulk_create(
                new_warehouse_products, ignore_conflicts=True
            )

        if new_stock_balances:
            StockBalance.objects.bulk_create(new_stock_balances)

        return new_stock_balances

    @staticmethod
    def _create_adjustment_transaction_items(
        positive_transaction: Transaction | None,
        negative_transaction: Transaction | None,
        adjustment_items: list,
    ):
        """
        إنشاء TransactionItems لعمليات التسوية (موجبة وسالبة)
        مع حفظ صافي الفارق في adjustment_net_difference

        Args:
            positive_transaction: المعاملة الموجبة (إن وجدت)
            negative_transaction: المعاملة السالبة (إن وجدت)
            adjustment_items: قائمة بيانات التسويات تحتوي على:
                - id/product_id: معرف المنتج
                - extra_unit_id: معرف الوحدة الإضافية (اختياري)
                - quantity: الكمية الجديدة بعد الجرد
                - old_quantity: الرصيد القديم قبل التسوية
                - difference: الفارق (new - old)
                - eu_quantity_at_insert: كمية الوحدة الإضافية (اختياري)
        """
        transaction_items = []

        for item in adjustment_items:
            product_id = item.get("product_id") or item.get("id")
            extra_unit_id = item.get("extra_unit_id")
            new_quantity = item["quantity"]  # الكمية الجديدة بعد الجرد
            difference = item["difference"]  # الفارق المحسوب (new - old)
            eu_quantity = item.get("eu_quantity_at_insert")

            # حساب الفارق الفعلي مع extra unit
            if eu_quantity:
                actual_difference = difference * eu_quantity
            else:
                actual_difference = difference

            # اختيار المعاملة المناسبة حسب نوع الفارق
            if difference > 0:
                # تسوية موجبة - زيادة في المخزون
                if positive_transaction:
                    transaction_items.append(
                        TransactionItem(
                            transaction=positive_transaction,
                            product_id=product_id,
                            extra_unit_id=extra_unit_id,
                            quantity=new_quantity,
                            eu_quantity_at_insert=eu_quantity,
                            adjustment_net_difference=actual_difference,  # 🆕 موجب
                        )
                    )
            elif difference < 0:
                # تسوية سالبة - نقص في المخزون
                if negative_transaction:
                    transaction_items.append(
                        TransactionItem(
                            transaction=negative_transaction,
                            product_id=product_id,
                            extra_unit_id=extra_unit_id,
                            quantity=new_quantity,
                            eu_quantity_at_insert=eu_quantity,
                            adjustment_net_difference=actual_difference,  # 🆕 سالب
                        )
                    )
            # إذا difference == 0 لا نسجل TransactionItem

        # Bulk create
        if transaction_items:
            TransactionItem.objects.bulk_create(transaction_items)

    @classmethod
    def _get_current_stock_balances(cls, warehouse_id, product_ids):
        """
        جلب البيانات الحالية من StockBalance بعد التسوية
        """
        stock_balances = StockBalance.objects.filter(
            warehouse_id=warehouse_id, product_id__in=product_ids
        ).select_related("product", "extra_unit", "supplier")

        return [
            {
                "id": sb.id,
                "product_id": sb.product_id,
                "product_name": sb.product.name,
                "quantity": sb.quantity,
                "avg_price": str(sb.avg_price),
                "extra_unit_id": sb.extra_unit_id,
                "eu_quantity_at_insert": sb.eu_quantity_at_insert,
                "supplier_id": sb.supplier_id,
                "created_at": sb.created_at.isoformat(),
            }
            for sb in stock_balances
        ]

    # ==================== Adjustment Methods (Old - Not Used Anymore) ====================

    @classmethod
    def _calculate_system_quantity(cls, product_id, warehouse_id):
        """
        حساب الكمية الموجودة في النظام لمنتج معين مع مراعاة الواحدات الإضافية
        """
        stock_balances = StockBalance.objects.filter(
            product_id=product_id,
            warehouse_id=warehouse_id,
        )

        total_quantity = 0
        for stock_balance in stock_balances:
            if stock_balance.extra_unit and stock_balance.eu_quantity_at_insert:
                total_quantity += (
                    stock_balance.quantity * stock_balance.eu_quantity_at_insert
                )
            else:
                total_quantity += stock_balance.quantity

        return total_quantity

    @classmethod
    def _calculate_adjustments(cls, warehouse_id, products, products_data):
        """
        حساب الفروقات بين الكمية في النظام والكمية الفعلية
        يتم حساب actual_quantity بناءً على quantity و eu_quantity_at_insert
        """
        adjustments = []

        for product in products:
            product_id = product.get("product_id") or product.get("id")
            quantity = product.get("quantity")

            if quantity is None:
                raise ValidationError(
                    {"items": _("Quantity is required for all products.")}
                )

            if quantity < 0:
                raise ValidationError({"items": _("Quantity cannot be negative.")})

            # ✅ جلب eu_quantity_at_insert من أحدث StockBalance للمنتج
            latest_stock = (
                StockBalance.objects.filter(
                    warehouse_id=warehouse_id, product_id=product_id
                )
                .order_by("-created_at")
                .first()
            )

            # حساب actual_quantity بناءً على الوحدة الإضافية
            if latest_stock and latest_stock.eu_quantity_at_insert:
                actual_quantity = quantity * latest_stock.eu_quantity_at_insert
                eu_quantity_at_insert = latest_stock.eu_quantity_at_insert
            else:
                actual_quantity = quantity
                eu_quantity_at_insert = None

            system_quantity = cls._calculate_system_quantity(product_id, warehouse_id)
            difference = actual_quantity - system_quantity

            adjustments.append(
                {
                    "id": product_id,
                    "product_name": products_data[product_id]["name"],
                    "quantity": quantity,  # الكمية المدخلة
                    "eu_quantity_at_insert": eu_quantity_at_insert,  # الوحدة الإضافية
                    "actual_quantity": actual_quantity,  # الكمية الفعلية المحسوبة
                    "system_quantity": system_quantity,
                    "difference": difference,
                    "adjustment_type": "positive"
                    if difference > 0
                    else "negative"
                    if difference < 0
                    else "no_change",
                }
            )

        return adjustments

    # ==================== Item Processing Methods ====================

    @classmethod
    def _normalize_items(cls, items):
        """
        دمج العناصر المتشابهة وحساب الكميات الإجمالية
        """
        grouped = defaultdict(lambda: {"quantity": 0})

        for item in items:
            key = (item["id"], item.get("extra_unit_id"))
            grouped[key]["quantity"] += item["quantity"]
            grouped[key]["id"] = item["id"]
            grouped[key]["extra_unit_id"] = item.get("extra_unit_id")

        normalized = list(grouped.values())
        return cls._enrich_items_with_details(normalized)

    @classmethod
    def _enrich_items_with_details(cls, items):
        """
        إضافة تفاصيل إضافية للعناصر (الوحدات الإضافية والأسعار) - Optimized
        """
        extra_units_dict = cls._get_extra_unit_details(items)
        avg_prices = cls._get_average_prices(items)

        for item in items:
            extra_unit_quantity = extra_units_dict.get(item.get("extra_unit_id"))

            # حساب الكمية الإجمالية المطلوبة
            if extra_unit_quantity:
                total_required = item["quantity"] * extra_unit_quantity
            else:
                total_required = item["quantity"]

            item["_eu_quantity"] = extra_unit_quantity
            item["total_required_quantity"] = total_required
            item["avg_price"] = avg_prices.get(item["id"], Decimal("0"))

        return items

    @classmethod
    def _get_extra_unit_details(cls, items):
        """جلب تفاصيل الوحدات الإضافية في استعلام واحد"""
        extra_unit_ids = {
            item["extra_unit_id"] for item in items if item.get("extra_unit_id")
        }

        if not extra_unit_ids:
            return {}

        extra_units = ExtraUnit.objects.filter(id__in=extra_unit_ids).values(
            "id", "quantity"
        )

        return {unit["id"]: unit["quantity"] for unit in extra_units}

    @classmethod
    def _get_average_prices(cls, items):
        """حساب السعر الوسطي لكل منتج في استعلام واحد"""
        product_ids = {item["id"] for item in items}
        queryset = selectors.get_avg_price_for_each_product(product_ids=product_ids)
        prices = dict(queryset.values_list("product_id", "avg_price"))

        return {k: round(v, 2) if v else Decimal("0") for k, v in prices.items()}

    # ==================== Stock Transfer Methods ====================

    @classmethod
    def _transfer_stock_between_warehouses(cls, source_id, target_id, items):
        """
        نقل المخزون من مستودع إلى آخر
        """
        new_warehouse_products = []
        new_stock_balances = []
        records_to_delete = []
        records_to_update = []

        for item in items:
            product_id = item["id"]
            quantity = item["quantity"]
            extra_unit_id = item.get("extra_unit_id")
            eu_quantity = item.get("_eu_quantity")
            total_required = item["total_required_quantity"]

            # خصم من المستودع المصدر (FIFO: يرجع السعر من أول سجل)
            deduction_result = cls._deduct_from_stock(
                source_id,
                product_id,
                total_required,
                records_to_delete,
                records_to_update,
            )

            # إضافة إلى المستودع الهدف بنفس السعر (FIFO pricing)
            new_stock_item = StockBalance(
                warehouse_id=target_id,
                product_id=product_id,
                quantity=quantity,
                extra_unit_id=extra_unit_id,
                eu_quantity_at_insert=eu_quantity,
                avg_price=deduction_result["avg_price"],
                supplier_id=deduction_result["supplier_id"],
            )
            new_stock_balances.append(new_stock_item)

            new_warehouse_product = WarehouseProduct(
                warehouse_id=target_id, product_id=product_id
            )
            new_warehouse_products.append(new_warehouse_product)

        # تنفيذ العمليات المجمعة
        cls._execute_bulk_operations(
            warehouse_products=new_warehouse_products,
            stock_balances=new_stock_balances,
            records_to_delete=records_to_delete,
            records_to_update=records_to_update,
        )

        return new_stock_balances

    @classmethod
    def _deduct_from_stock(
        cls,
        warehouse_id,
        product_id,
        total_to_deduct,
        records_to_delete,
        records_to_update,
    ):
        """
        خصم كمية من المخزون (FIFO)
        Returns: dict with supplier_id, avg_price (from first record), and remaining
        """
        remaining = total_to_deduct
        supplier_id = None
        avg_price = None

        stock_records = (
            StockBalance.objects.filter(
                warehouse_id=warehouse_id, product_id=product_id
            )
            .select_for_update()
            .order_by("created_at")
        )

        for stock in stock_records:
            if remaining <= 0:
                break

            # حفظ المورد والسعر من أول سجل بسعر غير صفري (FIFO pricing)
            if supplier_id is None:
                supplier_id = stock.supplier_id
            if avg_price is None and stock.avg_price > 0:
                avg_price = stock.avg_price

            # حساب الكمية المتاحة
            if stock.eu_quantity_at_insert:
                available = stock.quantity * stock.eu_quantity_at_insert
            else:
                available = stock.quantity

            # خصم الكمية
            deduct = min(remaining, available)

            if deduct >= available:
                records_to_delete.append(stock.id)
            else:
                if stock.eu_quantity_at_insert:
                    new_base = available - deduct
                    stock.quantity = new_base // stock.eu_quantity_at_insert
                else:
                    stock.quantity -= deduct
                records_to_update.append(stock)

            remaining -= deduct

        return {
            "supplier_id": supplier_id,
            "avg_price": avg_price or Decimal("0"),
            "remaining": remaining,
        }

    # ==================== Borrow Stock Methods ====================

    @classmethod
    def _deduct_stock_and_create_borrowed_records(
        cls, warehouse_id, items, transaction, technician_id
    ):
        """
        خصم من المخزون وإنشاء سجلات الاستعارة
        """
        new_borrowed_stocks = []
        records_to_delete = []
        records_to_update = []

        for item in items:
            product_id = item["id"]
            quantity = item["quantity"]
            extra_unit_id = item.get("extra_unit_id")
            eu_quantity = item.get("_eu_quantity")
            total_required = item["total_required_quantity"]

            # خصم من المخزون (FIFO: يرجع السعر من أول سجل)
            deduction_result = cls._deduct_from_stock(
                warehouse_id,
                product_id,
                total_required,
                records_to_delete,
                records_to_update,
            )

            # إنشاء سجل الاستعارة بسعر FIFO
            borrowed_stock = BorrowStock(
                warehouse_id=warehouse_id,
                product_id=product_id,
                borrow_quantity=quantity,
                eu_quantity_at_borrow=eu_quantity if eu_quantity else 0,
                extra_unit_id=extra_unit_id,
                technician_id=technician_id,
                transaction=transaction,
                avg_price=deduction_result["avg_price"],
                supplier_id=deduction_result["supplier_id"],
            )
            new_borrowed_stocks.append(borrowed_stock)

        # تنفيذ العمليات المجمعة
        if new_borrowed_stocks:
            BorrowStock.objects.bulk_create(new_borrowed_stocks)

        if records_to_delete:
            StockBalance.objects.filter(id__in=records_to_delete).delete()

        if records_to_update:
            StockBalance.objects.bulk_update(records_to_update, ["quantity"])

        return new_borrowed_stocks

    @classmethod
    def _return_borrowed_stock_to_warehouse(
        cls, warehouse_id, technician_id, items, return_transaction
    ):
        """
        إرجاع المنتجات المستعارة إلى المخزون
        """
        new_stock_balances = []
        new_warehouse_products = []
        borrow_records_to_delete = []
        borrow_records_to_update = []

        for item in items:
            product_id = item["id"]
            quantity = item["quantity"]
            extra_unit_id = item.get("extra_unit_id")
            eu_quantity = item.get("_eu_quantity")
            total_required = item["total_required_quantity"]

            # خصم من سجلات الاستعارة
            return_result = cls._deduct_from_borrowed_stock(
                warehouse_id,
                product_id,
                technician_id,
                total_required,
                borrow_records_to_delete,
                borrow_records_to_update,
            )

            # إرجاع إلى المخزون
            new_stock_item = StockBalance(
                warehouse_id=warehouse_id,
                product_id=product_id,
                quantity=quantity,
                extra_unit_id=extra_unit_id,
                eu_quantity_at_insert=eu_quantity,
                avg_price=return_result["avg_price"],
                supplier_id=return_result["supplier_id"],
            )
            new_stock_balances.append(new_stock_item)

            new_warehouse_product = WarehouseProduct(
                warehouse_id=warehouse_id, product_id=product_id
            )
            new_warehouse_products.append(new_warehouse_product)

        # تنفيذ العمليات المجمعة
        if new_warehouse_products:
            WarehouseProduct.objects.bulk_create(
                new_warehouse_products, ignore_conflicts=True
            )

        if new_stock_balances:
            StockBalance.objects.bulk_create(new_stock_balances)

        if borrow_records_to_delete:
            BorrowStock.objects.filter(id__in=borrow_records_to_delete).delete()

        if borrow_records_to_update:
            BorrowStock.objects.bulk_update(
                borrow_records_to_update, ["borrow_quantity"]
            )

        return new_stock_balances

    @classmethod
    def _deduct_from_borrowed_stock(
        cls,
        warehouse_id,
        product_id,
        technician_id,
        total_to_return,
        records_to_delete,
        records_to_update,
    ):
        """
        خصم من سجلات الاستعارة عند الإرجاع
        """
        remaining = total_to_return
        avg_price = None
        supplier_id = None

        borrowed_records = (
            BorrowStock.objects.filter(
                warehouse_id=warehouse_id,
                product_id=product_id,
                technician_id=technician_id,
            )
            .select_for_update()
            .order_by("created_at")
        )

        for borrowed in borrowed_records:
            if remaining <= 0:
                break

            # حفظ السعر الوسطي والمورد من أول سجل بسعر غير صفري (FIFO)
            if avg_price is None and borrowed.avg_price > 0:
                avg_price = borrowed.avg_price
                supplier_id = borrowed.supplier_id

            # حساب الكمية المتاحة
            if borrowed.eu_quantity_at_borrow:
                available = borrowed.borrow_quantity * borrowed.eu_quantity_at_borrow
            else:
                available = borrowed.borrow_quantity

            # خصم الكمية
            return_amount = min(remaining, available)

            if return_amount >= available:
                records_to_delete.append(borrowed.id)
            else:
                if borrowed.eu_quantity_at_borrow:
                    new_base = available - return_amount
                    borrowed.borrow_quantity = (
                        new_base // borrowed.eu_quantity_at_borrow
                    )
                else:
                    borrowed.borrow_quantity -= return_amount
                records_to_update.append(borrowed)

            remaining -= return_amount

        return {
            "avg_price": avg_price or Decimal("0"),
            "supplier_id": supplier_id,
            "remaining": remaining,
        }

    # ==================== Helper Methods ====================

    @classmethod
    def _prepare_transaction_data(cls, data, transaction_type, **extra_fields):
        """
        تحضير البيانات لإنشاء Transaction بشكل آمن
        """
        transaction_data = {
            "transaction_type": transaction_type,
            "note": data.get("note", ""),
            "invoice_number": data.get("invoice_number"),
            "date": data.get("date"),
        }

        # إضافة الحقول الإضافية
        transaction_data.update(extra_fields)

        return transaction_data

    @classmethod
    def _create_transaction_items(cls, transaction_id, items):
        """
        إنشاء سجلات TransactionItem بشكل مجمع
        """
        transaction_items = [
            TransactionItem(
                transaction_id=transaction_id,
                product_id=item["id"],
                quantity=item["quantity"],
                eu_quantity_at_insert=item.get("_eu_quantity") or None,
                extra_unit_id=item.get("extra_unit_id"),
            )
            for item in items
        ]

        if transaction_items:
            TransactionItem.objects.bulk_create(transaction_items)

        return transaction_items

    @classmethod
    def _execute_bulk_operations(
        cls,
        warehouse_products=None,
        stock_balances=None,
        records_to_delete=None,
        records_to_update=None,
    ):
        """
        تنفيذ العمليات المجمعة على قاعدة البيانات
        """
        if warehouse_products:
            WarehouseProduct.objects.bulk_create(
                warehouse_products, ignore_conflicts=True
            )

        if stock_balances:
            StockBalance.objects.bulk_create(stock_balances)

        if records_to_delete:
            StockBalance.objects.filter(id__in=records_to_delete).delete()

        if records_to_update:
            StockBalance.objects.bulk_update(records_to_update, ["quantity"])

    @classmethod
    def _cleanup_empty_warehouse_products(cls, warehouse_id, product_ids):
        """
        حذف سجلات WarehouseProduct الفارغة (لا مخزون ولا استعارة)
        """
        empty_products = (
            WarehouseProduct.objects.filter(
                warehouse_id=warehouse_id, product_id__in=product_ids
            )
            .annotate(
                has_stock=Exists(
                    StockBalance.objects.filter(
                        warehouse_id=warehouse_id, product_id=OuterRef("product_id")
                    )
                ),
                has_borrow=Exists(
                    BorrowStock.objects.filter(
                        warehouse_id=warehouse_id, product_id=OuterRef("product_id")
                    )
                ),
            )
            .filter(has_stock=False, has_borrow=False)
        )

        empty_products.delete()
