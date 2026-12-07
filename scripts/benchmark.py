"""Measure cold, warm (cache hit) and 304 latencies against a running stack.

Usage: uv run python scripts/benchmark.py --base-url http://localhost:8000 [--warm 200]

Cold requests nudge each coordinate pair by a few metres on every run, so they miss every
cache (one routing call each); each line shows the measured routing time from
Server-Timing. Warm requests repeat one query; revalidations send its ETag.
"""

import argparse
import random
import re
import statistics
import time

import httpx

PATH = "/api/v1/route-plans/"
COLD_TRIPS = [
    ("41.8781,-87.6298", "39.7392,-104.9903"),  # Chicago → Denver
    ("34.0522,-118.2437", "33.4484,-112.0740"),  # Los Angeles → Phoenix
    ("29.7604,-95.3698", "32.7767,-96.7970"),  # Houston → Dallas
    ("47.6062,-122.3321", "45.5152,-122.6784"),  # Seattle → Portland
    ("40.7128,-74.0060", "38.9072,-77.0369"),  # New York → Washington
    ("33.7490,-84.3880", "27.9506,-82.4572"),  # Atlanta → Tampa
    ("44.9778,-93.2650", "41.2565,-95.9345"),  # Minneapolis → Omaha
    ("37.7749,-122.4194", "40.7128,-74.0060"),  # San Francisco → New York
]


def nudge(point: str) -> str:
    """Shift a coordinate by up to ~100 m so the route cache key is new on every run."""
    lat, lng = (float(part) for part in point.split(","))
    shift = random.uniform(-0.001, 0.001)  # noqa: S311  # not cryptographic
    return f"{lat + shift:.5f},{lng - shift:.5f}"


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(fraction * (len(ordered) - 1)))]


def report(label: str, values: list[float]) -> None:
    print(
        f"{label:<22} n={len(values):<4} p50={statistics.median(values):7.1f} ms  "
        f"p95={percentile(values, 0.95):7.1f} ms  max={max(values):7.1f} ms"
    )


def timed(
    client: httpx.Client, params: dict[str, str], headers: dict[str, str] | None = None
) -> tuple[float, httpx.Response]:
    started = time.perf_counter()
    response = client.get(PATH, params=params, headers=headers or {})
    return (time.perf_counter() - started) * 1000, response


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--warm", type=int, default=200)
    args = parser.parse_args()

    with httpx.Client(base_url=args.base_url, timeout=30) as client:
        cold: list[float] = []
        for start, finish in COLD_TRIPS:
            params = {"start": nudge(start), "finish": nudge(finish)}
            elapsed, response = timed(client, params)
            response.raise_for_status()
            cold.append(elapsed)
            summary = response.json()["data"]["summary"]
            routing = re.search(r"routing;dur=([\d.]+)", response.headers.get("Server-Timing", ""))
            print(
                f"  cold {start} → {finish}: {elapsed:7.1f} ms "
                f"(routing {routing.group(1) if routing else '-'} ms), "
                f"X-Cache={response.headers['X-Cache']}, stops={summary['stops']}, "
                f"cost=${summary['total_fuel_cost']}"
            )

        params = {"start": COLD_TRIPS[0][0], "finish": COLD_TRIPS[0][1]}
        _, first = timed(client, params)
        etag = first.headers["ETag"]
        warm = [timed(client, params)[0] for _ in range(args.warm)]
        revalidated = []
        for _ in range(args.warm):
            elapsed, response = timed(client, params, {"If-None-Match": etag})
            if response.status_code != 304:
                raise SystemExit(f"expected 304, got {response.status_code}")
            revalidated.append(elapsed)

    print()
    report("cold (routing call)", cold)
    report("warm (cache hit)", warm)
    report("304 revalidation", revalidated)


if __name__ == "__main__":
    main()
