from typing import Any

from django.db.models import Model, QuerySet
from django_filters.rest_framework import FilterSet


class BaseSelector[T: Model]:
    model_class: type[T] = None
    filterset_class: type[FilterSet] | None = None

    @classmethod
    def get_model(cls) -> type[T]:
        if cls.model_class is None:
            raise NotImplementedError(f"{cls.__name__} must define a model attribute.")
        return cls.model_class

    @classmethod
    def get_filterset_class(cls) -> type[FilterSet] | None:
        return cls.filterset_class

    @classmethod
    def default_ordering(cls) -> list[str] | None:
        return cls.get_model()._meta.ordering or None

    @classmethod
    def get_queryset(
        cls,
        *,
        select_related: list[str] | None = None,
        prefetch_related: list[str] | None = None,
        default_ordering: bool = True,
        ordering: list[str] | None = None,
    ) -> QuerySet[T]:
        model = cls.get_model()
        qs = model.objects.all()
        if select_related:
            qs = qs.select_related(*select_related)
        if prefetch_related:
            qs = qs.prefetch_related(*prefetch_related)
        if ordering:
            qs = qs.order_by(*ordering)
        if default_ordering:
            qs = qs.order_by(*cls.default_ordering())
        return qs

    @classmethod
    def filter_queryset(
        cls,
        *,
        select_related: list[str] | None = None,
        prefetch_related: list[str] | None = None,
        default_ordering: bool = True,
        ordering: list[str] | None = None,
        **filters,
    ) -> QuerySet[T]:
        qs = cls.get_queryset(
            select_related=select_related,
            prefetch_related=prefetch_related,
            default_ordering=default_ordering,
            ordering=ordering,
        )
        if filterset_class := cls.get_filterset_class():
            filterset = filterset_class(filters, qs)
            return filterset.qs
        return qs.filter(**filters)

    @classmethod
    def get_all(
        cls,
        *,
        select_related: list[str] | None = None,
        prefetch_related: list[str] | None = None,
        default_ordering: bool = True,
        ordering: list[str] | None = None,
        **filters,
    ) -> QuerySet[T]:
        return cls.filter_queryset(
            select_related=select_related,
            prefetch_related=prefetch_related,
            default_ordering=default_ordering,
            ordering=ordering,
            **filters,
        )

    @classmethod
    def get_instance_or_none(
        cls,
        *,
        id: Any,
        select_related: list[str] | None = None,
        prefetch_related: list[str] | None = None,
        default_ordering: bool = True,
        ordering: list[str] | None = None,
        **filters,
    ) -> T | None:
        return cls.filter_queryset(
            select_related=select_related,
            prefetch_related=prefetch_related,
            default_ordering=default_ordering,
            ordering=ordering,
            **filters,
        ).first()

    @classmethod
    def first(
        cls,
        *,
        select_related: list[str] | None = None,
        prefetch_related: list[str] | None = None,
        default_ordering: bool = True,
        ordering: list[str] | None = None,
        **filters,
    ) -> T | None:
        return cls.filter_queryset(
            select_related=select_related,
            prefetch_related=prefetch_related,
            default_ordering=default_ordering,
            ordering=ordering,
            **filters,
        ).first()

    @classmethod
    def last(
        cls,
        *,
        select_related: list[str] | None = None,
        prefetch_related: list[str] | None = None,
        default_ordering: bool = True,
        ordering: list[str] | None = None,
        **filters,
    ) -> T | None:
        return cls.filter_queryset(
            select_related=select_related,
            prefetch_related=prefetch_related,
            default_ordering=default_ordering,
            ordering=ordering,
            **filters,
        ).last()

    @classmethod
    def exists(
        cls,
        *,
        select_related: list[str] | None = None,
        prefetch_related: list[str] | None = None,
        default_ordering: bool = True,
        ordering: list[str] | None = None,
        **filters,
    ) -> bool:
        return cls.filter_queryset(
            select_related=select_related,
            prefetch_related=prefetch_related,
            default_ordering=default_ordering,
            ordering=ordering,
            **filters,
        ).exists()
