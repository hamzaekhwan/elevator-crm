from typing import ClassVar, Literal

from rest_framework import permissions

from apps.core.constants import UserPermission


class AllowAnyReadOnly(permissions.BasePermission):
    """
    Allow any user (even unauthenticated) for safe methods (GET, HEAD, OPTIONS).
    Deny all write operations.
    """

    def has_permission(self, request, view):
        return request.method in permissions.SAFE_METHODS


class RoleBasedPermission(permissions.BasePermission):
    role: ClassVar[Literal[UserPermission]]

    def has_permission(self, request, view):
        if self.role is None:
            raise NotImplementedError("Subclasses must define a role attribute.")

        user = request.user
        if not user.is_authenticated:
            return False

        return bool(getattr(user, self.role.value, False))


class IsMaintenanceUser(RoleBasedPermission):
    role = UserPermission.IS_MAINTENANCE


class IsAdminOrAccountant(permissions.BasePermission):
    """Allow access only to Admin or Accountant users."""

    def has_permission(self, request, view):
        from apps.core.constants import UserRole

        user = request.user
        if not user.is_authenticated:
            return False

        return user.role in [UserRole.ADMIN, UserRole.ACCOUNTANT]


class ClientRelatedPermission(permissions.BasePermission):
    """
    Permission for Client and related models based on user role.

    - Safe methods (GET, HEAD, OPTIONS): Allowed for all authenticated users
    - ADMIN, ACCOUNTANT: Full write access to all clients
    - SALES_REP: Can write only their own clients (client.sales_rep == user)
    - SALES_COORD: Can write only clients from their team members
    """

    def has_permission(self, request, view):
        """View-level permission check (for list, create actions)."""
        from apps.core.constants import UserRole

        user = request.user
        if not user.is_authenticated:
            return False

        # Safe methods: Allow all authenticated users
        if request.method in permissions.SAFE_METHODS:
            return True

        # Write operations: Allow ADMIN, ACCOUNTANT, SALES_REP, SALES_COORD
        return user.role in [
            UserRole.ADMIN,
            UserRole.ACCOUNTANT,
            UserRole.SALES_REP,
            UserRole.SALES_COORD,
        ]

    def has_object_permission(self, request, view, obj):
        """Object-level permission check (for retrieve, update, delete actions)."""
        from apps.core.constants import UserRole

        user = request.user

        # Safe methods: Allow all authenticated users
        if request.method in permissions.SAFE_METHODS:
            return True

        # ADMIN, ACCOUNTANT: Full write access (even if client has no sales_rep)
        if user.role in [
            UserRole.ADMIN,
            UserRole.ACCOUNTANT,
            UserRole.FACTORY_MANAGER,
        ]:
            return True

        # Get client from object (handle Client model and related models)
        client = self._get_client(obj)
        if not client:
            return False

        # For SALES_REP and SALES_COORD, sales_rep is required for write operations
        if not client.sales_rep:
            return False

        # SALES_REP: Only their own clients
        if user.role == UserRole.SALES_REP:
            return client.sales_rep == user

        # SALES_COORD: Only clients from their team members
        if user.role == UserRole.SALES_COORD:
            return (
                hasattr(client.sales_rep, "team_member")
                and hasattr(client.sales_rep.team_member, "team")
                and client.sales_rep.team_member.team.coordinator == user
            )

        return False

    def _get_client(self, obj):
        """Get the client from the object (supports Client and related models)."""
        # Import here to avoid circular imports
        from apps.clients.models import Client

        if isinstance(obj, Client):
            return obj
        if hasattr(obj, "client"):
            return obj.client
        return None


class SalesTeamFilterPermission(permissions.BasePermission):
    """
    Simplified permission that filters data only for SALES_REP and SALES_COORD.
    All other roles have full access to everything.

    - SALES_REP: Can only access their own clients and related data
    - SALES_COORD: Can only access clients from their team members and related data
    - All other roles: Full access to read and write everything
    """

    def has_permission(self, request, view):
        """View-level permission check."""
        user = request.user
        if not user.is_authenticated:
            return False

        # All authenticated users can access
        return True

    def has_object_permission(self, request, view, obj):
        """Object-level permission check - only restrict SALES_REP and SALES_COORD."""
        from apps.core.constants import UserRole

        user = request.user

        # All roles except SALES_REP and SALES_COORD have full access
        if user.role not in [UserRole.SALES_REP, UserRole.SALES_COORD]:
            return True

        # Get client from object (handle Client model and related models)
        client = self._get_client(obj)
        if not client:
            # If no client relationship, allow access
            return True

        # If client has no sales_rep, deny access for SALES_REP and SALES_COORD
        if not client.sales_rep:
            return False

        # SALES_REP: Only their own clients
        if user.role == UserRole.SALES_REP:
            return client.sales_rep == user

        # SALES_COORD: Only clients from their team members
        if user.role == UserRole.SALES_COORD:
            return (
                hasattr(client.sales_rep, "team_member")
                and hasattr(client.sales_rep.team_member, "team")
                and client.sales_rep.team_member.team.coordinator == user
            )

        return True

    def _get_client(self, obj):
        """Get the client from the object (supports Client and related models)."""
        # Import here to avoid circular imports
        from apps.clients.models import Client

        if isinstance(obj, Client):
            return obj
        if hasattr(obj, "client"):
            return obj.client
        return None
