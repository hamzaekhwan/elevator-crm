from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.common.constants import UserRole


class TeamValidationMixin:
    def validate_coordinator_branch(self, coordinator, branch) -> None:
        if coordinator and coordinator.role != UserRole.SALES_COORD:
            raise serializers.ValidationError(
                _("Coordinator must be a sales coordinator.")
            )

        # NOTE: coordinator branch must be the same as team branch
        if coordinator and branch != coordinator.branch:
            raise serializers.ValidationError(
                _("Coordinator must be from the same branch.")
            )
