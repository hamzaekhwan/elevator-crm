from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _

from apps.authentication import models
from apps.authentication.forms import UserChangeForm, UserCreationForm


@admin.register(models.Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "created_at", "updated_at"]


@admin.register(models.User)
class UserAdmin(BaseUserAdmin):
    form = UserChangeForm
    add_form = UserCreationForm

    list_display = (
        "id",
        "email",
        "full_name",
        "phone_number",
        "role",
        "is_staff",
        "is_active",
        "branch",
    )
    list_filter = ("role", "is_staff", "is_active", "country", "branch")
    search_fields = ("email", "full_name", "phone_number")
    ordering = ("email",)
    list_per_page = 25

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            _("Personal info"),
            {"fields": ("full_name", "phone_number", "country", "branch")},
        ),
        (
            _("Permissions"),
            {
                "fields": (
                    "role",
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (_("Important dates"), {"fields": ("last_login", "date_joined")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "full_name",
                    "phone_number",
                    "country",
                    "branch",
                    "role",
                    "password1",
                    "password2",
                    "is_staff",
                    "is_active",
                ),
            },
        ),
    )

    readonly_fields = ("last_login", "date_joined")
    filter_horizontal = ("groups", "user_permissions")
