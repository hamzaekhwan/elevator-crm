from django.db import models
from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel


class TeamQuerySet(models.QuerySet):
    def with_contract_values(self):
        """
        Annotate teams with total contract values.
        Includes contracts that have any phase in: STAGE_ONE, STAGE_TWO, STAGE_THREE, MAINTENANCE
        """
        return self.annotate(
            total_contract_value=Coalesce(
                Sum(
                    "members__sales_rep__clients__contracts__contract_value",
                    filter=Q(
                        members__sales_rep__clients__contracts__phases__phase__in=[
                            2,
                            3,
                            4,
                            5,
                        ]
                    ),
                    distinct=True,
                ),
                Value(0),
                output_field=DecimalField(max_digits=10, decimal_places=2),
            )
        )


class TeamManager(models.Manager):
    def get_queryset(self):
        return TeamQuerySet(self.model, using=self._db)


class Team(TimeStampedModel):
    name = models.CharField(
        _("name"),
        max_length=50,
        unique=True,
        error_messages={"unique": _("A team with this name already exists.")},
    )
    branch = models.ForeignKey(
        "authentication.Branch",
        on_delete=models.PROTECT,
        related_name="teams",
        verbose_name=_("branch"),
    )
    coordinator = models.OneToOneField(
        "authentication.SalesCoord",
        on_delete=models.PROTECT,
        related_name="team",
        verbose_name=_("coordinator"),
        error_messages={
            "unique": _("No coordinator is permitted to manage more than one team.")
        },
    )
    is_active = models.BooleanField(
        _("is active"),
        default=True,
        help_text=_("Designates whether this team is active."),
    )

    objects = TeamManager()

    class Meta:
        db_table = "teams"
        verbose_name = _("team")
        verbose_name_plural = _("teams")
        indexes = [models.Index(fields=["branch", "coordinator"])]

    def __str__(self) -> str:
        return self.name


class TeamMember(TimeStampedModel):
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name="members",
        verbose_name=_("team"),
    )
    sales_rep = models.OneToOneField(
        "authentication.SalesRep",
        on_delete=models.CASCADE,
        related_name="team_member",
        verbose_name=_("sales rep"),
        error_messages={
            "unique": _(
                "No sales rep is permitted to be assigned to more than one team."
            )
        },
    )

    class Meta:
        db_table = "team_members"
        verbose_name = _("team member")
        verbose_name_plural = _("team members")
        indexes = [models.Index(fields=["team", "sales_rep"])]

    def __str__(self) -> str:
        return f"{self.team} - {self.sales_rep}"
