"""The boundary row is always written with a geometry; enforce it."""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("fuel_stations", "0002_spatial_columns")]

    operations = [
        migrations.RunSQL(
            "ALTER TABLE us_boundary ALTER COLUMN geom SET NOT NULL;",
            "ALTER TABLE us_boundary ALTER COLUMN geom DROP NOT NULL;",
        )
    ]
