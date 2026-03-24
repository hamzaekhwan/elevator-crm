from enum import Enum

from django.db import models
from django.utils.translation import gettext_lazy as _


class UserRole(models.TextChoices):
    ACCOUNTANT = "accountant", _("Accountant")
    ADMIN = "admin", _("Admin")
    MAINTENANCE = "maintenance", _("Maintenance")
    MAINTENANCE_MANAGER = "maintenance_manager", _("Maintenance Manager")
    SALES_COORD = "sales_coord", _("Sales Coord")
    SALES_REP = "sales_rep", _("Sales Rep")
    SUB_WAREHOUSE_MANAGER = "sub_warehouse_manager", _("Sub-warehouse Manager")
    TECHNICIAN = "technician", _("Technician")
    WAREHOUSE_KEEPER = "warehouse_keeper", _("Warehouse Keeper")
    FACTORY_MANAGER = "factory_manager", _("Factory Manager")


class UserPermission(Enum):
    IS_ADMIN = "is_admin"
    IS_ACCOUNTANT = "is_accountant"
    IS_MAINTENANCE = "is_maintenance"
    IS_MAINTENANCE_MANAGER = "is_maintenance_manager"
    IS_SALES_COORD = "is_sales_coord"
    IS_SALES_REP = "is_sales_rep"
    IS_SUB_WAREHOUSE_MANAGER = "is_sub_warehouse_manager"
    IS_TECHNICIAN = "is_technician"
    IS_WAREHOUSE_KEEPER = "is_warehouse_keeper"
    IS_FACTORY_MANAGER = "is_factory_manager"
