from django.apps import apps
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.core.serializers import (
    BranchSerializer,
    EmployeeSerializer,
    ExtraEmployeeInfoSerializer,
)
from apps.teams.models import Team, TeamMember


SalesRep = apps.get_model("authentication", "SalesRep")


class TeamMemberSerializer(serializers.ModelSerializer):
    sales_rep = ExtraEmployeeInfoSerializer(read_only=True)
    contract_value = serializers.SerializerMethodField()

    class Meta:
        model = TeamMember
        fields = ["id", "sales_rep", "contract_value"]

    def get_contract_value(self, obj):
        """Calculate total contract value for this sales rep"""
        from django.db.models import Sum

        from apps.contracts.models import Contract

        total = Contract.objects.filter(
            client__sales_rep=obj.sales_rep,
            phases__phase__in=[
                2,
                3,
                4,
                5,
            ],  # STAGE_ONE, STAGE_TWO, STAGE_THREE, MAINTENANCE
        ).aggregate(total=Sum("contract_value", distinct=True))["total"]

        return total or 0


class TeamMemberCreateSerializer(serializers.Serializer):
    sales_rep_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
    )

    def validate_sales_rep_ids(self, value: list[int]) -> list[int]:
        qs = SalesRep.objects.filter(id__in=value, is_active=True)
        if qs.count() != len(value):
            raise serializers.ValidationError(
                _("One or more sales reps do not exist or are inactive.")
            )
        return value

    @transaction.atomic
    def save(self, **kwargs) -> None:
        team_id = self.context["team_id"]
        team_members = [
            TeamMember(team_id=team_id, sales_rep_id=sales_rep_id)
            for sales_rep_id in self.validated_data["sales_rep_ids"]
        ]
        TeamMember.objects.bulk_create(team_members, ignore_conflicts=True)


class BaseTeamSerializer(serializers.ModelSerializer):
    class Meta:
        model = Team
        fields = [
            "id",
            "name",
            "coordinator",
            "branch",
        ]


class TeamCreateSerializer(BaseTeamSerializer):
    class Meta(BaseTeamSerializer.Meta):
        pass


class TeamListSerializer(BaseTeamSerializer):
    coordinator = EmployeeSerializer(read_only=True)
    branch = BranchSerializer(read_only=True)
    total_contract_value = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True, default=0
    )

    class Meta(BaseTeamSerializer.Meta):
        fields = [*BaseTeamSerializer.Meta.fields, "is_active", "total_contract_value"]


class TeamDetailSerializer(TeamListSerializer):
    members = TeamMemberSerializer(many=True, read_only=True)

    class Meta(TeamListSerializer.Meta):
        fields = [*TeamListSerializer.Meta.fields, "members"]


class TeamUpdateSerializer(BaseTeamSerializer):
    class Meta(BaseTeamSerializer.Meta):
        fields = [*BaseTeamSerializer.Meta.fields[:-1], "is_active"]
