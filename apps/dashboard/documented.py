from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response

from apps.dashboard.serializers import (
    GeneralQueryParamsSerializer,
    MetricsQueryParamsSerializer,
    TopFiveQueryParamsSerializer,
)
from apps.dashboard.views import MetricsApi, OverviewApi, TopFiveApi


@extend_schema(tags=["Admin Dashboard"])
class DocumentedOverviewApi(OverviewApi):
    @extend_schema(parameters=[GeneralQueryParamsSerializer])
    def get(self, request: Request) -> Response:
        return super().get(request)


@extend_schema(tags=["Admin Dashboard"])
class DocumentedMetricsApi(MetricsApi):
    @extend_schema(parameters=[MetricsQueryParamsSerializer])
    def get(self, request: Request) -> Response:
        return super().get(request)


@extend_schema(tags=["Admin Dashboard"])
class DocumentedTopFiveApi(TopFiveApi):
    @extend_schema(parameters=[TopFiveQueryParamsSerializer])
    def get(self, request: Request) -> Response:
        return super().get(request)
