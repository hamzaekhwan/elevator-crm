from abc import ABCMeta, abstractmethod
from typing import Self

from django.db import models

from apps.core.constants import UserRole


class ActiveQuerySet(models.QuerySet):
    def active(self) -> Self:
        return self.filter(is_active=True)

    def inactive(self) -> Self:
        return self.filter(is_active=False)


class ActiveSoftDeleteQuerySet(models.QuerySet):
    def active(self) -> Self:
        return self.filter(is_active=True, is_deleted=False)

    def inactive(self) -> Self:
        return self.filter(is_active=False)

    def not_deleted(self) -> Self:
        return self.filter(is_deleted=False)

    def deleted(self) -> Self:
        return self.filter(is_deleted=True)


class RoleBasedQuerySet(models.QuerySet, metaclass=ABCMeta):
    """
    This class will be used to add common methods to all querysets
    """

    def order_with_default(self, *fields) -> Self:
        meta_ordering = getattr(self.model._meta, "ordering", [])
        return self.order_by(*fields, *meta_ordering)

    def for_user(self, user) -> Self:
        if not getattr(user, "is_authenticated", False):
            return self.none()

        role_methods = {
            UserRole.ADMIN: lambda: self.for_admin(),
            UserRole.ACCOUNTANT: lambda: self.for_accountant(),
            UserRole.SALES_COORD: lambda: self.for_sales_coord(user),
            UserRole.SALES_REP: lambda: self.for_sales_rep(user),
            UserRole.MAINTENANCE: lambda: self.for_maintenance(),
            UserRole.WAREHOUSE_KEEPER: lambda: self.for_warehouse_keeper(),
            UserRole.FACTORY_MANAGER: lambda: self.for_factory_manager(),
            UserRole.SUB_WAREHOUSE_MANAGER: lambda: self.for_sub_warehouse_manager(user),
        }

        handler = role_methods.get(user.role, self.none)
        return handler()

    @abstractmethod
    def for_admin(self) -> Self:
        """Returns all relevant objects for an admin."""
        pass

    @abstractmethod
    def for_accountant(self) -> Self:
        """Returns all relevant objects for an accountant."""
        pass

    @abstractmethod
    def for_sales_coord(self, sales_coord) -> Self:
        """Returns objects visible to a specific sales coordinator."""
        pass

    @abstractmethod
    def for_sales_rep(self, sales_rep) -> Self:
        """Returns objects visible to a specific sales representative."""
        pass

    @abstractmethod
    def for_maintenance(self) -> Self:
        """Returns objects visible to a maintenance user."""
        pass

    @abstractmethod
    def for_warehouse_keeper(self) -> Self:
        """Returns objects visible to a warehouse keeper."""
        pass

    @abstractmethod
    def for_factory_manager(self) -> Self:
        """Returns objects visible to a factory manager."""
        pass

    @abstractmethod
    def for_sub_warehouse_manager(self, user) -> Self:
        """Returns objects visible to a sub-warehouse manager."""
        pass
