"""Domain events of the fuel station dataset (04 §9.2)."""

from django.dispatch import Signal

# Sent after the import transaction commits; keyword argument `version: DatasetVersion`.
fuel_dataset_imported = Signal()
