from django.db import transaction
from django.db.models import Model


class BaseService:
    model_class: type[Model] = None

    @classmethod
    def get_model(cls) -> type[Model]:
        if cls.model_class is None:
            raise NotImplementedError(f"{cls.__name__} must define a model attribute.")
        return cls.model_class

    @classmethod
    @transaction.atomic
    def create(cls, **kwargs) -> Model:
        cls._pre_create(**kwargs)
        instance = cls.get_model().objects.create(**kwargs)
        cls._post_create(instance, **kwargs)
        return instance

    @classmethod
    @transaction.atomic
    def delete(cls, instance: Model) -> None:
        cls._pre_delete(instance)
        instance.delete()
        cls._post_delete(instance)

    @classmethod
    @transaction.atomic
    def update(cls, instance: Model, **kwargs) -> Model:
        cls._pre_update(instance, **kwargs)
        instance = instance.update(**kwargs)
        cls._post_update(instance, **kwargs)
        return instance

    @classmethod
    def _pre_create(cls, **kwargs) -> None:
        cls._validate_create(**kwargs)

    @classmethod
    def _post_create(cls, instance: Model, **kwargs) -> None:
        pass

    @classmethod
    def _validate_create(cls, **kwargs) -> None:
        pass

    @classmethod
    def _pre_delete(cls, instance: Model) -> None:
        cls._validate_delete(instance)

    @classmethod
    def _post_delete(cls, instance: Model) -> None:
        pass

    @classmethod
    def _validate_delete(cls, instance: Model) -> None:
        pass

    @classmethod
    def _pre_update(cls, instance: Model, **kwargs) -> None:
        cls._validate_update(instance, **kwargs)

    @classmethod
    def _post_update(cls, instance: Model, **kwargs) -> None:
        pass

    @classmethod
    def _validate_update(cls, instance: Model, **kwargs) -> None:
        pass
