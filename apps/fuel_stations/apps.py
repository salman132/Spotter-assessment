from django.apps import AppConfig


class FuelStationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.fuel_stations"

    def ready(self) -> None:
        from apps.core.health import register_readiness_check
        from apps.fuel_stations import receivers  # noqa: F401  # connects signal listeners
        from apps.fuel_stations.repositories import (
            DatasetVersionRepository,
            ReferenceDataRepository,
        )
        from apps.fuel_stations.version_store import DatasetVersionStore

        def mirror_check() -> str:
            DatasetVersionStore(DatasetVersionRepository()).reconcile()
            return "ok"

        def reference_data_check() -> str:
            return "ok" if ReferenceDataRepository().is_loaded() else "missing"

        register_readiness_check("dataset_version_mirror", mirror_check)
        register_readiness_check("reference_data", reference_data_check)
