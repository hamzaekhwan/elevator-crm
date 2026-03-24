from debug_toolbar.toolbar import debug_toolbar_urls
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.authentication.urls")),
    path("api/v1/", include("apps.clients.urls")),
    path("api/v1/", include("apps.dashboard.urls")),
    path("api/v1/", include("apps.contracts.urls")),
    path("api/v1/", include("apps.elevators.urls")),
    path("api/v1/", include("apps.export.urls")),
    path("api/v1/", include("apps.inventory.urls")),
    path("api/v1/", include("apps.payments.urls")),
    path("api/v1/", include("apps.purchasing.urls")),
    path("api/v1/", include("apps.quotes.urls")),
    path("api/v1/", include("apps.teams.urls")),
]


if settings.DEBUG:
    urlpatterns += [
        path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
        path(
            "api/v1/schema/swagger-ui/",
            SpectacularSwaggerView.as_view(url_name="schema"),
            name="swagger-ui",
        ),
    ]
    urlpatterns += debug_toolbar_urls()
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
