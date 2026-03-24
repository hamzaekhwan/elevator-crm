from django.apps import apps
from django.conf import settings


EXCLUDED_MODELS = ["resetcode"]


class LocalAppModelProvider:
    """Provides models from local apps defined in settings, excluding specified models."""

    def __init__(
        self,
        local_apps: list[str] | None = None,
        excluded_models: list[str] | None = None,
    ) -> None:
        self._local_apps = (
            local_apps
            if local_apps is not None
            else getattr(settings, "LOCAL_APPS", [])
        )
        self._excluded_models = excluded_models if excluded_models is not None else []

    def get_models(self) -> list[tuple[str, str]]:
        """Get a list of tuples of (app_label.model_name, model_name) for models in local apps excluding specified models."""
        models = []
        for app_config in self._get_local_app_configs():
            for model in app_config.get_models():
                if self._is_model_included(model):
                    models.append(
                        (
                            f"{model._meta.app_label}.{model._meta.model_name}",
                            model._meta.model_name,
                        )
                    )
        return models

    def _get_local_app_configs(self):
        """Yields app configurations that are in the local apps list."""
        for app_config in apps.get_app_configs():
            if app_config.name in self._local_apps:
                yield app_config

    def _is_model_included(self, model) -> bool:
        """Checks if a model should be included based on the exclusion list and not being a proxy model."""
        return (
            model._meta.model_name not in self._excluded_models
        ) and not model._meta.proxy


local_app_model_provider = LocalAppModelProvider(excluded_models=EXCLUDED_MODELS)
