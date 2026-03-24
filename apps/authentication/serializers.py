from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.utils.http import urlsafe_base64_decode
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.authentication.email import send_reset_code_email
from apps.authentication.models import Branch, ResetCode
from apps.authentication.utils import generate_password_reset_link
from apps.core.constants import UserRole
from apps.core.utils import as_key_value


User = get_user_model()


class UserLoginSerializer(TokenObtainPairSerializer):
    def validate(self, attrs: dict[str, Any]) -> dict[str, str]:
        attrs = super().validate(attrs)
        attrs["full_name"] = self.user.full_name
        attrs["role"] = self.user.role
        return attrs


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "name"]


class BaseUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "phone_number",
            "role",
            "branch",
            "is_active",
            "country",
        ]


class UserRetrieveSerializer(BaseUserSerializer):
    branch = BranchSerializer(read_only=True)
    role = serializers.SerializerMethodField()
    phone_number = serializers.SerializerMethodField()

    class Meta(BaseUserSerializer.Meta):
        pass

    def get_role(self, user) -> dict[str, str]:
        return as_key_value(UserRole(user.role))

    def get_phone_number(self, user) -> str:
        return user.phone_number or ""


class UserCreateSerializer(BaseUserSerializer):
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all())
    password = serializers.CharField(style={"input_type": "password"}, write_only=True)

    class Meta(BaseUserSerializer.Meta):
        fields = [*BaseUserSerializer.Meta.fields, "password"]

    def validate_password(self, value: str) -> str:
        try:
            validate_password(value)
        except ValidationError as e:
            raise serializers.ValidationError(list(e.messages)) from e
        return value

    def create(self, validated_data):
        role = validated_data["role"]
        if role == UserRole.ADMIN:
            user = User.objects.create_admin(**validated_data)
        else:
            user = User.objects.create_user(**validated_data)
        return user


class UserUpdateSerializer(UserCreateSerializer):
    class Meta(UserCreateSerializer.Meta):
        fields = [*UserCreateSerializer.Meta.fields[:-1]]

    def update(self, instance, validated_data):
        if role := validated_data.get("role"):
            validated_data["is_staff"] = role == UserRole.ADMIN
        return super().update(instance, validated_data)


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "name"]


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        email = attrs.get("email")
        if user := User.objects.filter(email=email).first():
            attrs["user"] = user
            return attrs
        raise serializers.ValidationError(_("User with this email does not exist."))


class ResetCodeCreateSerializer(EmailSerializer):
    def save(self, **kwargs):
        user = self.validated_data["user"]
        reset_code = ResetCode.objects.create(user=user)
        send_reset_code_email(user, reset_code.code)
        return reset_code


class ResetCodeVerifySerializer(serializers.Serializer):
    code = serializers.CharField(required=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        code = attrs.get("code")
        reset_code = ResetCode.objects.filter(code=code).first()
        if not reset_code or not reset_code.is_valid:
            raise serializers.ValidationError(
                _("Reset code is either invalid or expired.")
            )
        attrs["reset_code"] = reset_code
        return attrs

    def save(self, **kwargs):
        reset_code = self.validated_data["reset_code"]
        user = reset_code.user
        link = generate_password_reset_link(user, self.context["request"])
        reset_code.mark_as_used()
        return link


class PasswordSerializer(serializers.Serializer):
    new_password = serializers.CharField(
        style={"input_type": "password"}, write_only=True
    )

    def validate_new_password(self, value: str):
        try:
            validate_password(value)
        except ValidationError as e:
            raise serializers.ValidationError(list(e.messages)) from e
        return value


class ChangePasswordSerializer(PasswordSerializer):
    current_password = serializers.CharField(
        style={"input_type": "password"}, write_only=True
    )
    user = serializers.HiddenField(default=serializers.CurrentUserDefault())

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        user = attrs.get("user")
        current_password = attrs.get("current_password")
        if not user.check_password(current_password):
            raise serializers.ValidationError(_("Current password is incorrect."))
        return attrs

    def save(self, **kwargs):
        user = self.validated_data["user"]
        new_password = self.validated_data["new_password"]
        user.set_password(new_password)
        user.save(update_fields=["password"])
        return user


class ResetPasswordSerializer(PasswordSerializer):
    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        uid64 = self.context.get("uid64")
        token = self.context.get("token")

        if not uid64 or not token:
            raise serializers.ValidationError(_("Invalid reset link."))

        try:
            uid = urlsafe_base64_decode(uid64).decode()
            user = User.objects.get(pk=uid)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist) as e:
            raise serializers.ValidationError(_("Invalid user ID.")) from e

        if not default_token_generator.check_token(user, token):
            raise serializers.ValidationError(_("Invalid reset token."))

        attrs["user"] = user

        return attrs

    def save(self, **kwargs):
        user = self.validated_data["user"]
        new_password = self.validated_data["new_password"]
        user.set_password(new_password)
        user.save(update_fields=["password"])
        return user
