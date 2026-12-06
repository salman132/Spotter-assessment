"""Signal listeners: the only place the dataset version reaches Redis (04 §9.2)."""

from typing import Any

from django.dispatch import receiver

from apps.fuel_stations.repositories import DatasetVersionRepository
from apps.fuel_stations.signals import fuel_dataset_imported
from apps.fuel_stations.version_store import DatasetVersionStore
from apps.route_plans.domain.dto import DatasetVersion


@receiver(fuel_dataset_imported)
def mirror_dataset_version(sender: object, version: DatasetVersion, **kwargs: Any) -> None:
    DatasetVersionStore(DatasetVersionRepository()).mirror(version)
