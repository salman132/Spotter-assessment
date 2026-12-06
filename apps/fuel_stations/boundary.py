"""Convert the Census cartographic boundary KML to a GeoJSON MultiPolygon (spec §4.3)."""

import zipfile
from pathlib import Path
from typing import Final
from xml.etree import ElementTree

import httpx

BOUNDARY_SOURCE: Final = "cb_2024_us_nation_20m"
BOUNDARY_URL: Final = f"https://www2.census.gov/geo/tiger/GENZ2024/kml/{BOUNDARY_SOURCE}.zip"
COORDINATE_DECIMALS: Final = 5
_KML: Final = "{http://www.opengis.net/kml/2.2}"

Ring = list[list[float]]


def _ring(text: str) -> Ring:
    points = []
    for token in text.split():
        lng, lat = token.split(",")[:2]
        points.append(
            [round(float(lng), COORDINATE_DECIMALS), round(float(lat), COORDINATE_DECIMALS)]
        )
    return points


def kml_to_multipolygon(kml: str) -> dict[str, object]:
    # Trusted input: a public-domain Census file fetched over HTTPS from an allowlisted host.
    root = ElementTree.fromstring(kml)  # noqa: S314
    polygons: list[list[Ring]] = []
    for polygon in root.iter(f"{_KML}Polygon"):
        outer = polygon.find(f"{_KML}outerBoundaryIs/{_KML}LinearRing/{_KML}coordinates")
        if outer is None or not outer.text:
            continue
        rings = [_ring(outer.text)]
        for inner in polygon.iterfind(f"{_KML}innerBoundaryIs/{_KML}LinearRing/{_KML}coordinates"):
            if inner.text:
                rings.append(_ring(inner.text))
        polygons.append(rings)
    if not polygons:
        raise ValueError("no polygons found in the boundary KML")
    return {"type": "MultiPolygon", "coordinates": polygons}


def download_boundary_kml(directory: Path, client: httpx.Client) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / f"{BOUNDARY_SOURCE}.zip"
    if not archive.exists():
        response = client.get(BOUNDARY_URL)
        response.raise_for_status()
        archive.write_bytes(response.content)
    with zipfile.ZipFile(archive) as bundle:
        return bundle.read(f"{BOUNDARY_SOURCE}.kml").decode("utf-8")
