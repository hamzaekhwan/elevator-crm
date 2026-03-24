from ast import TypeVar

from django.db.models import Model
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import NotFound


T = TypeVar("T", bound=Model)


def get_instance_or_raise(model_class: type[T], **filters) -> T:
    try:
        return model_class.objects.get(**filters)
    except model_class.DoesNotExist:
        model_name = model_class._meta.verbose_name.title()
        raise NotFound(
            _("{model_name} not found.").format(model_name=model_name)
        ) from None
