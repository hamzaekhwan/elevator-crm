from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.query import ActiveQuerySet, ActiveSoftDeleteQuerySet


class TimeStampedModelMeta(models.base.ModelBase):
    """
    Metaclass that ensures all models inheriting from TimeStampedModel
    have proper ordering, custom manager, and are not abstract by default.
    """

    def __new__(mcs, name, bases, namespace, **kwargs):
        # Create the model class
        model_class = super().__new__(mcs, name, bases, namespace, **kwargs)

        # Skip processing for the base TimeStampedModel itself
        if name == "TimeStampedModel":
            return model_class

        # Check if this model inherits from TimeStampedModel
        inherits_from_timestamped = mcs._inherits_from_timestamped_model(bases)

        if inherits_from_timestamped:
            mcs._ensure_proper_configuration(model_class)

        return model_class

    @staticmethod
    def _inherits_from_timestamped_model(bases):
        """Check if any base class is TimeStampedModel"""
        for base in bases:
            if (
                hasattr(base, "__name__")
                and base.__name__ == "TimeStampedModel"
                and hasattr(base, "_meta")
                and getattr(base._meta, "abstract", False)
            ):
                return True
        return False

    @staticmethod
    def _ensure_proper_configuration(model_class):
        """Ensure the model has proper ordering, manager, and is not abstract"""
        meta = model_class._meta

        # Ensure the model is not abstract unless explicitly set to True
        if not hasattr(meta, "abstract") or meta.abstract is None:
            meta.abstract = False

        # Ensure ordering by created_at unless custom ordering is defined
        if not hasattr(meta, "ordering") or not meta.ordering:
            meta.ordering = ["-created_at"]


class TimeStampedModel(models.Model, metaclass=TimeStampedModelMeta):
    created_at = models.DateTimeField(_("created at"), auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        abstract = True


class ActiveManager(models.Manager):
    def get_queryset(self) -> ActiveQuerySet:
        return ActiveQuerySet(self.model, using=self._db)

    def active(self) -> ActiveQuerySet:
        return self.get_queryset().active()

    def inactive(self) -> ActiveQuerySet:
        return self.get_queryset().inactive()


class ActiveModel(TimeStampedModel):
    is_active = models.BooleanField(_("is active"), default=True)

    objects = ActiveManager()

    class Meta:
        abstract = True


class SoftDeleteModel(TimeStampedModel):
    deleted_at = models.DateTimeField(_("deleted at"), blank=True, null=True)
    is_deleted = models.BooleanField(_("is deleted"), default=False)

    class Meta:
        abstract = True

    def soft_delete(self, cascade: bool = False) -> None:
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=["is_deleted", "deleted_at"])

    def restore(self, cascade: bool = False) -> None:
        self.is_deleted = False
        self.deleted_at = None
        self.save(update_fields=["is_deleted", "deleted_at"])


class ActiveSoftDeleteManager(models.Manager):
    def get_queryset(self) -> ActiveSoftDeleteQuerySet:
        return ActiveSoftDeleteQuerySet(self.model, using=self._db)

    def active(self) -> ActiveSoftDeleteQuerySet:
        return self.get_queryset().active()

    def inactive(self) -> ActiveSoftDeleteQuerySet:
        return self.get_queryset().inactive()

    def not_deleted(self) -> ActiveSoftDeleteQuerySet:
        return self.get_queryset().not_deleted()

    def deleted(self) -> ActiveSoftDeleteQuerySet:
        return self.get_queryset().deleted()


class ActiveSoftDeleteModel(TimeStampedModel):
    is_active = models.BooleanField(_("is active"), default=True)
    is_deleted = models.BooleanField(_("is deleted"), default=False)
    deleted_at = models.DateTimeField(_("deleted at"), blank=True, null=True)

    objects = ActiveSoftDeleteManager()

    class Meta:
        abstract = True

    def soft_delete(self, cascade: bool = False) -> None:
        self.is_active = False
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=["is_active", "is_deleted", "deleted_at"])

    def restore(self, cascade: bool = False) -> None:
        self.is_active = True
        self.is_deleted = False
        self.deleted_at = None
        self.save(update_fields=["is_active", "is_deleted", "deleted_at"])


class ReferenceSequence(models.Model):
    sequence_type = models.CharField(max_length=100, unique=True)
    last_number = models.PositiveBigIntegerField(default=0)

    class Meta:
        db_table = "reference_sequences"
        verbose_name = "Reference Sequence"
        verbose_name_plural = "Reference Sequences"

    def __str__(self):
        return f"{self.sequence_type} - {self.last_number}"
