import logging
from typing import Any, Protocol, Self, runtime_checkable

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sites.requests import RequestSite
from django.contrib.sites.shortcuts import get_current_site
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest
from django.urls import NoReverseMatch, reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


logger = logging.getLogger(__name__)


@runtime_checkable
class UserProtocol(Protocol):
    pk: int | str


class PasswordResetLinkGenerator:
    def __init__(
        self, token_generator: Self | None = None, url_name: str = "user-reset-password"
    ) -> None:
        self.token_generator = token_generator or default_token_generator
        self.url_name = url_name

    def generate_link(
        self, user: UserProtocol, request: HttpRequest, *, use_https: bool | None = None
    ) -> str:
        self._validate_user(user)
        self._validate_request(request)
        try:
            uid64 = self._generate_uid(user)
            token = self._generate_token(user)
            site = self._get_site(request)
            protocol = self._determine_protocol(request, use_https)
            reset_path = self._build_reset_path(uid64, token)
            full_url = f"{protocol}://{site.domain}{reset_path}"
            logger.info(
                "Generated password reset link",
                extra={"user_id": user.pk, "domain": site.domain, "protocol": protocol},
            )
            return full_url
        except Exception as e:
            logger.error(
                "Failed to generate password reset link",
                extra={
                    "user_id": getattr(user, "pk", "unknown"),
                    "error": str(e),
                },
                exc_info=True,
            )
            raise RuntimeError(f"Password reset link generation failed: {e}") from e

    def _validate_user(self, user: UserProtocol) -> None:
        if not user:
            raise ValueError("User instance is required")

        if not hasattr(user, "pk") or not user.pk:
            raise ValueError("User must have a valid primary key")

    def _validate_request(self, request: HttpRequest) -> None:
        if not request:
            raise ValueError("HttpRequest instance is required")

        if not hasattr(request, "META"):
            raise ValueError("Invalid HttpRequest object")

    def _generate_uid(self, user: UserProtocol) -> str:
        return urlsafe_base64_encode(force_bytes(user.pk))

    def _generate_token(self, user: UserProtocol) -> str:
        return self.token_generator.make_token(user)

    def _get_site(self, request: HttpRequest) -> Any | RequestSite:
        return get_current_site(request)

    def _determine_protocol(
        self, request: HttpRequest, use_https: bool | None = None
    ) -> str:
        if use_https is not None:
            return "https" if use_https else "http"

        if request.is_secure():
            return "https"

        if getattr(settings, "SECURE_SSL_REDIRECT", False):
            return "https"

        return "http"

    def _build_reset_path(self, uid: str, token: str) -> str:
        try:
            return reverse(self.url_name, kwargs={"uid64": uid, "token": token})
        except NoReverseMatch as e:
            raise ImproperlyConfigured(
                f"URL pattern '{self.url_name}' not found."
                "Ensure it's included in your URLconf."
            ) from e


def generate_password_reset_link(user: UserProtocol, request: HttpRequest) -> str:
    generator = PasswordResetLinkGenerator()
    return generator.generate_link(user, request)
