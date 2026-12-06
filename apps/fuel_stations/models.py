"""Fuel stations, the dataset version store and the US boundary (spec §5.1).

Spatial columns (`fuel_stations.location`, `us_boundary.geom`) and their GiST indexes are
created by migration 0002 and are deliberately not mapped here (ADR 0001).
"""

from django.db import models


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class FuelStation(TimestampedModel):
    opis_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2, db_index=True)
    rack_id = models.IntegerField()
    retail_price = models.DecimalField(max_digits=7, decimal_places=4)
    price_observations = models.PositiveSmallIntegerField(default=1)
    latitude = models.FloatField()
    longitude = models.FloatField()
    location_source = models.CharField(max_length=16)
    location_precision = models.CharField(max_length=8, default="town")

    class Meta:
        db_table = "fuel_stations"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(retail_price__gt=0), name="fuel_stations_price_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(latitude__gte=-90, latitude__lte=90),
                name="fuel_stations_latitude_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(longitude__gte=-180, longitude__lte=180),
                name="fuel_stations_longitude_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.opis_id})"


class FuelDataset(TimestampedModel):
    """Singleton version store: `version` changes exactly when station data changes."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    version = models.IntegerField(default=0)
    source_sha256 = models.CharField(max_length=64, default="", blank=True)
    station_count = models.IntegerField(default=0)
    excluded_count = models.IntegerField(default=0)
    imported_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "fuel_dataset"
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="fuel_dataset_singleton")
        ]

    def __str__(self) -> str:
        return f"fuel dataset v{self.version}"


class UsBoundary(TimestampedModel):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    source = models.CharField(max_length=120)

    class Meta:
        db_table = "us_boundary"
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="us_boundary_singleton")
        ]

    def __str__(self) -> str:
        return self.source
