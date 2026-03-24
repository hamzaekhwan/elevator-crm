from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel


class Elevator(TimeStampedModel):
    elevator_no = models.CharField(
        _("elevator number"),
        max_length=255,
        # unique=True,
        error_messages={"unique": _("This elevator number already exists")},
    )
    note = models.TextField(_("note"), blank=True)
    contract = models.ForeignKey(
        "contracts.Contract",
        on_delete=models.CASCADE,
        related_name="elevators",
        null=True,  # للسماح بالمصاعد الخارجية
        blank=True,
    )
    elevator_spec = models.JSONField(
        _("elevator spec"), default=dict, blank=True, null=True
    )
    room_spec = models.JSONField(_("room spec"), default=dict, blank=True, null=True)

    class Meta:
        db_table = "elevators"
        verbose_name = _("elevator")
        verbose_name_plural = _("elevators")

    def __str__(self) -> str:
        return self.elevator_no

    def save(self, *args, **kwargs):
        # للمصاعد المرتبطة بعقد تركيب فقط
        if self.elevator_no and self.contract:
            if "/" in self.elevator_no:
                _, no = self.elevator_no.split("/")
                self.elevator_no = f"{self.contract.contract_number}/{no}"
        super().save(*args, **kwargs)
