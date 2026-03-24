from .base import *  # noqa


ALLOWED_HOSTS = ["*"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}


INSTALLED_APPS = [
    *INSTALLED_APPS,  # noqa
    "debug_toolbar",
    "django_extensions",
    "drf_spectacular",
]


MIDDLEWARE = [*MIDDLEWARE, "debug_toolbar.middleware.DebugToolbarMiddleware"]  # noqa


INTERNAL_IPS = ["127.0.0.1"]


CORS_ALLOW_ALL_ORIGINS = True


REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}


SPECTACULAR_SETTINGS = {
    "TITLE": "Jood CRM API",
    "DESCRIPTION": "Jood CRM API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}


# Email Configuration for Development
# Use console backend to print emails instead of sending them
# EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
