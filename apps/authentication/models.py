import random
from datetime import timedelta

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_countries.fields import CountryField

from apps.core.constants import UserRole
from apps.core.models import TimeStampedModel


class UserManager(BaseUserManager):
    def _is_valid_email(self, email: str) -> bool:
        try:
            validate_email(email)
            return True
        except ValidationError:
            return False

    def _validate_email(self, email: str) -> str:
        if not email:
            raise ValueError("Email is required")
        if not self._is_valid_email(email):
            raise ValueError("Invalid email address")
        return self.normalize_email(email)

    def _is_valid_password(self, password: str) -> bool:
        try:
            validate_password(password)
            return True
        except ValidationError:
            return False

    def _validate_password(self, password: str) -> str:
        if not password:
            raise ValueError("Password is required")
        if not self._is_valid_password(password):
            raise ValueError("Invalid password")
        return password

    def create_user(self, email: str, password: str, **extra_fields):
        email = self._validate_email(email)
        password = self._validate_password(password)
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_admin(self, email: str, password: str, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault("role", UserRole.ADMIN)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Admin must have is_staff=True.")
        if extra_fields.get("role") != UserRole.ADMIN:
            raise ValueError("Admin must have role=ADMIN.")

        return self.create_user(email, password, **extra_fields)

    def create_superuser(self, email: str, password: str, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", UserRole.ADMIN)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        if extra_fields.get("role") != UserRole.ADMIN:
            raise ValueError("Superuser must have role=ADMIN.")

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None
    first_name = None
    last_name = None
    email = models.EmailField(
        _("email address"),
        unique=True,
        error_messages={"unique": _("An user with this email already exists.")},
    )
    full_name = models.CharField(_("full name"), max_length=150)
    phone_number = models.CharField(
        _("phone number"),
        max_length=15,
        # unique=True,
        error_messages={"unique": _("An user with this phone number already exists.")},
    )
    role = models.CharField(_("role"), max_length=50, choices=UserRole.choices)
    branch = models.ForeignKey(
        "Branch",
        on_delete=models.SET_NULL,
        null=True,
        related_name="users",
        verbose_name=_("branch"),
    )
    country = CountryField(_("country"))

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name", "phone_number", "country"]

    class Meta:
        db_table = "users"
        verbose_name = "user"
        verbose_name_plural = "users"

    def __str__(self) -> str:
        return self.full_name

    @property
    def is_admin(self) -> bool:
        return self.is_staff and self.role == UserRole.ADMIN

    @property
    def is_sales_rep(self) -> bool:
        return self.role == UserRole.SALES_REP

    @property
    def is_sales_coord(self) -> bool:
        return self.role == UserRole.SALES_COORD

    @property
    def is_accountant(self) -> bool:
        return self.role == UserRole.ACCOUNTANT

    @property
    def is_maintenance(self) -> bool:
        return self.role == UserRole.MAINTENANCE

    @property
    def is_sub_warehouse_manager(self) -> bool:
        return self.role == UserRole.SUB_WAREHOUSE_MANAGER


class Accountant(User):
    objects = User.objects.filter(role=UserRole.ACCOUNTANT)

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.role = UserRole.ACCOUNTANT
        super().save(*args, **kwargs)


class Admin(User):
    objects = User.objects.filter(role=UserRole.ADMIN)

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.role = UserRole.ADMIN
        super().save(*args, **kwargs)


class Maintenance(User):
    objects = User.objects.filter(role=UserRole.MAINTENANCE)

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.role = UserRole.MAINTENANCE
        super().save(*args, **kwargs)


class SalesCoord(User):
    objects = User.objects.filter(role=UserRole.SALES_COORD)

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.role = UserRole.SALES_COORD
        super().save(*args, **kwargs)


class SalesRep(User):
    objects = User.objects.filter(role=UserRole.SALES_REP)

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.role = UserRole.SALES_REP
        super().save(*args, **kwargs)


class Technician(User):
    objects = User.objects.filter(role=UserRole.TECHNICIAN)

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.role = UserRole.TECHNICIAN
        super().save(*args, **kwargs)


class SubWarehouseManager(User):
    objects = User.objects.filter(role=UserRole.SUB_WAREHOUSE_MANAGER)

    class Meta:
        proxy = True

    def save(self, *args, **kwargs):
        self.role = UserRole.SUB_WAREHOUSE_MANAGER
        super().save(*args, **kwargs)


class Branch(TimeStampedModel):
    name = models.CharField(
        _("name"),
        max_length=150,
        unique=True,
        error_messages={"unique": _("A branch with this name already exists.")},
    )

    class Meta:
        db_table = "branches"
        verbose_name = _("branch")
        verbose_name_plural = _("branches")

    def __str__(self) -> str:
        return self.name


class CodeManager(models.Manager):
    """Manager for codes."""

    def _generate_code(self) -> str:
        """Generate a unique code."""
        max_attempts = 50
        attempts = 0
        while attempts < max_attempts:
            code = random.randint(100000, 999999)
            if not self.filter(code=code).exists():
                return code
            attempts += 1
        raise ValueError("Failed to generate a unique code after 50 attempts.")

    def create(self, *args, **kwargs):
        kwargs["expires_at"] = timezone.now() + timedelta(minutes=15)
        kwargs["code"] = self._generate_code()
        return super().create(*args, **kwargs)


class Code(TimeStampedModel):
    """Base model for codes."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name=_("user"))
    code = models.CharField(
        _("code"),
        max_length=6,
        unique=True,
        error_messages={"unique": _("A code with this code already exists.")},
    )
    expires_at = models.DateTimeField(_("expires at"))
    is_used = models.BooleanField(_("is used"), default=False)

    objects = CodeManager()

    class Meta:
        abstract = True

    def __str__(self) -> str:
        return self.code

    @property
    def is_valid(self) -> bool:
        """Check if the code is valid."""
        return self.expires_at > timezone.now() and not self.is_used

    def mark_as_used(self) -> None:
        """Mark the code as used."""
        self.is_used = True
        self.save(update_fields=["is_used"])


class ResetCode(Code):
    class Meta:
        db_table = "reset_codes"
        verbose_name = _("reset code")
        verbose_name_plural = _("reset codes")
        indexes = [
            models.Index(fields=["user", "expires_at", "is_used"]),
        ]
