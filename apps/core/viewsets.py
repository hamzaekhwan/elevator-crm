from rest_framework import viewsets
from rest_framework.mixins import (
    CreateModelMixin,
    ListModelMixin,
    RetrieveModelMixin,
    UpdateModelMixin,
)

from apps.core.mixins import SoftDestroyModelMixin


class SoftDestroyModelViewSet(
    ListModelMixin,
    CreateModelMixin,
    RetrieveModelMixin,
    UpdateModelMixin,
    SoftDestroyModelMixin,
    viewsets.GenericViewSet,
):
    pass
