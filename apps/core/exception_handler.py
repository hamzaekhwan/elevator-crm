# apps/core/exception_handler.py

from django.db.models import ProtectedError
from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)

    if response is None and isinstance(exc, ProtectedError):
        return Response(
            {"detail": "لا يمكن حذف هذا العنصر لأنه مرتبط ببيانات أخرى."},
            status=status.HTTP_409_CONFLICT,
        )

    return response
