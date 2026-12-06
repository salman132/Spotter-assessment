"""The vehicle model fixed by the brief (spec §2, §6.3)."""

from typing import Final

VEHICLE_RANGE_MILES: Final = 500.0
VEHICLE_MPG: Final = 10.0
VEHICLE_TANK_GALLONS: Final = VEHICLE_RANGE_MILES / VEHICLE_MPG
