from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import ActiveSoftDeleteModel


class Supplier(ActiveSoftDeleteModel):
    name = models.CharField(_("name"), max_length=255)
    phone_number = models.CharField(
        _("phone number"),
        max_length=15,
        unique=True,
        error_messages={
            "unique": _("A supplier with this phone number already exists.")
        },
    )

    class Meta:
        db_table = "suppliers"
        verbose_name = _("supplier")
        verbose_name_plural = _("suppliers")
        ordering = ["name", "-created_at"]
