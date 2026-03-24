from datetime import datetime
import logging

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets, status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.core.constants import UserRole
from apps.authentication.filters import UserFilter
from apps.authentication.models import (
    Branch,
    Maintenance,
    SalesCoord,
    SalesRep,
    SubWarehouseManager,
    Technician,
)
from apps.authentication.report_services import (
    ExcelUserExportGenerator,
    UserExportService,
)
from apps.authentication.serializers import (
    BranchSerializer,
    ChangePasswordSerializer,
    PasswordSerializer,
    ResetCodeCreateSerializer,
    ResetCodeVerifySerializer,
    ResetPasswordSerializer,
    UserCreateSerializer,
    UserRetrieveSerializer,
    UserUpdateSerializer,
)
from apps.core.permissions import IsAdminOrAccountant
from apps.core.serializers import EmployeeSerializer


User = get_user_model()
logger = logging.getLogger(__name__)


class UserViewSet(viewsets.ModelViewSet):
    # permission_classes = [IsAdminOrAccountant]
    queryset = User.objects.select_related("branch").all()
    filterset_class = UserFilter
    search_fields = ["full_name", "email", "phone_number"]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user

        if user.role == UserRole.MAINTENANCE_MANAGER:
            queryset = queryset.filter(role=UserRole.MAINTENANCE)

        return queryset

    def get_serializer_class(self):
        if self.action == "admin_reset_password":
            return PasswordSerializer
        if self.action == "change_password":
            return ChangePasswordSerializer
        if self.action == "send_reset_code":
            return ResetCodeCreateSerializer
        if self.action == "verify_reset_code":
            return ResetCodeVerifySerializer
        if self.action == "reset_password":
            return ResetPasswordSerializer
        if self.action == "create":
            return UserCreateSerializer
        if self.action in ["list", "retrieve"]:
            return UserRetrieveSerializer
        return UserUpdateSerializer

    @action(
        ["get"],
        detail=False,
        permission_classes=[IsAuthenticated],
        url_path="me",
    )
    def me(self, request: Request) -> Response:
        serializer = UserRetrieveSerializer(request.user)
        return Response(serializer.data)

    @action(
        ["post"],
        detail=False,
        permission_classes=[IsAuthenticated],
        url_path="change-password",
    )
    def change_password(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": _("Password changed successfully.")})

    @action(
        ["post"],
        detail=False,
        permission_classes=[AllowAny],
        url_path="send-reset-code",
    )
    def send_reset_code(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": _("Reset code sent successfully.")})

    @action(
        ["post"],
        detail=False,
        permission_classes=[AllowAny],
        url_path="verify-reset-code",
    )
    def verify_reset_code(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reset_link = serializer.save()
        return Response({"reset_link": reset_link})

    @action(
        ["post"],
        detail=False,
        permission_classes=[AllowAny],
        url_path="reset-password/(?P<uid64>[^/.]+)/(?P<token>[^/.]+)",
    )
    def reset_password(self, request: Request, *args, **kwargs):
        context = {"uid64": kwargs["uid64"], "token": kwargs["token"]}
        serializer = self.get_serializer(data=request.data, context=context)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": _("Password reset successfully.")})

    @action(
        ["post"],
        detail=True,
        url_path="admin-reset-password",
    )
    def admin_reset_password(self, request: Request, pk=None) -> Response:
        """
        Admin/Accountant action to reset a user's password.

        Allows admins and accountants to reset any user's password without
        requiring the old password. Logs the action for audit purposes.
        """
        # Get the user instance from URL
        user = self.get_object()

        # Validate new password
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Get new password from validated data
        new_password = serializer.validated_data["new_password"]

        # Update password
        user.set_password(new_password)
        user.save(update_fields=["password"])

        # Log for audit trail
        logger.info(f"Admin {request.user.email} reset password for user {user.email}")

        return Response({"message": _("Password reset successfully by admin.")})

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        """Soft delete: deactivate user instead of permanent deletion."""
        user = self.get_object()

        user.is_active = False
        user.save(update_fields=["is_active"])

        logger.info(f"Admin {request.user.email} deactivated user {user.email}")

        return Response(status=status.HTTP_204_NO_CONTENT)


class BranchViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Branch.objects.only("id", "name").all()
    serializer_class = BranchSerializer
    search_fields = ["name"]
    pagination_class = None


class EmployeeViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    model = None
    serializer_class = EmployeeSerializer
    pagination_class = None

    def get_queryset(self):
        assert self.model is not None
        return self.model.objects.filter(is_active=True)


class SalesCoordViewSet(EmployeeViewSet):
    model = SalesCoord


class SalesRepViewSet(EmployeeViewSet):
    model = SalesRep

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user

        if user.role == UserRole.SALES_COORD:
            # جلب الفريق الخاص بالـ coordinator
            team = getattr(user, "team", None)
            if team:
                queryset = queryset.filter(team_member__team=team)
            else:
                # إذا لم يكن لديه فريق، لا يرجع أي نتائج
                queryset = queryset.none()

        return queryset


class MaintenanceViewSet(EmployeeViewSet):
    model = Maintenance


class TechnicianViewSet(EmployeeViewSet):
    model = Technician


class SubWarehouseManagerViewSet(EmployeeViewSet):
    model = SubWarehouseManager


class UserExportView(APIView):
    """
    Excel export endpoint for users.
    Exports user data with role and branch information.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Users Export",
        description="Generate Excel export of users. Send user IDs in request body. Empty array exports all users.",
        tags=["Reports - Users"],
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "ids": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Array of user IDs to export. Empty array = export all users",
                        "example": [1, 2, 3],
                    }
                },
                "required": ["ids"],
            }
        },
        responses={
            200: {
                "description": "Excel file with users data",
                "content": {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            }
        },
    )
    def post(self, request: Request, *args, **kwargs) -> HttpResponse:
        """Export users to Excel based on provided IDs"""
        try:
            ids = request.data.get("ids", [])

            if not isinstance(ids, list):
                return HttpResponse(
                    "Invalid request: 'ids' must be an array",
                    status=400,
                    content_type="text/plain",
                )

            queryset = User.objects.all()

            if ids:
                queryset = queryset.filter(id__in=ids)

            report_data = UserExportService.get_users_export(queryset)
            generator = ExcelUserExportGenerator(report_data)
            excel_bytes = generator.generate()

            timestamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
            filename = f"users_export_{timestamp}.xlsx"

            response = HttpResponse(
                excel_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response

        except Exception as e:
            return HttpResponse(
                f"Error generating report: {e!s}",
                status=500,
                content_type="text/plain",
            )
