"""Geospatial utilities for privacy-preserving location generalization and geocoding.

Privacy rules:
1. Never persist raw GPS coordinates.
2. Snap raw coordinates to a geographic grid (~5 km cells).
3. Compute uncertainty radius covering the original position (minimum 5,000 m).
4. Reverse-geocode only generalized coordinates to broad administrative areas.
"""

import logging
import math
import urllib.parse
from collections import OrderedDict

import httpx

logger = logging.getLogger(__name__)

# Minimum privacy uncertainty radius in meters
MIN_UNCERTAINTY_RADIUS_METERS = 5000

# Earth radius in meters
EARTH_RADIUS_METERS = 6371000.0

# Bounded in-memory fallback cache (max 500 entries) when Redis is unreachable
_BOUNDED_LOCAL_CACHE: OrderedDict[tuple[float, float], str] = OrderedDict()
_LOCAL_CACHE_MAX_SIZE = 500


def haversine_distance_meters(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Calculate the great-circle distance between two points on Earth in meters."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    a = min(1.0, max(0.0, a))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_METERS * c


def generalize_coordinates(
    raw_lat: float,
    raw_lon: float,
    device_accuracy_meters: float = 0.0,
) -> tuple[float, float, int]:
    """Generalize raw GPS coordinates to a coarse geographic point and uncertainty circle.

    Guarantees:
    1. The raw coordinates are NEVER returned or stored.
    2. Snaps to a ~0.05 degree grid (~5.5 km).
    3. The resulting circle centered at (gen_lat, gen_lon) with radius R strictly covers
       the raw position plus any device accuracy uncertainty.
    4. Enforces a strict minimum radius of 5,000 meters.
    """
    if not (-90.0 <= raw_lat <= 90.0) or not (-180.0 <= raw_lon <= 180.0):
        raise ValueError(f"Invalid geographic coordinates: lat={raw_lat}, lon={raw_lon}")

    # Grid step: 0.05 degrees is approx 5.5 km of latitude
    grid_step_lat = 0.05
    cos_lat = max(0.1, math.cos(math.radians(raw_lat)))
    grid_step_lon = 0.05 / cos_lat

    # Snap to grid center
    gen_lat = round(round(raw_lat / grid_step_lat) * grid_step_lat, 4)
    gen_lon = round(round(raw_lon / grid_step_lon) * grid_step_lon, 4)

    # Clamp bounds
    gen_lat = max(-90.0, min(90.0, gen_lat))
    gen_lon = max(-180.0, min(180.0, gen_lon))

    # Distance from raw point to generalized grid point
    distance_to_center = haversine_distance_meters(raw_lat, raw_lon, gen_lat, gen_lon)

    # Effective uncertainty covers the distance to the grid center plus device accuracy
    acc = max(0.0, device_accuracy_meters)
    calculated_radius = math.ceil(distance_to_center + acc)

    # Enforce minimum 5,000 meters uncertainty radius
    uncertainty_radius = max(MIN_UNCERTAINTY_RADIUS_METERS, calculated_radius)

    return gen_lat, gen_lon, uncertainty_radius


async def reverse_geocode_coarse_area(
    gen_lat: float,
    gen_lon: float,
    api_key: str | None = None,
) -> str:
    """Resolve a generalized coordinate to a broad human-readable locality.

    Privacy rules:
    - Operates ONLY on generalized coordinates.
    - NEVER includes street numbers, building names, or route names.
    - Filters to locality, neighborhood, sublocality, or administrative area.
    - Cached in Redis (TTL 24h) with bounded in-memory LRU fallback.
    - Fails gracefully to a descriptive fallback string if Google Maps API key is unset or fails.
    """
    rounded_lat = round(gen_lat, 2)
    rounded_lon = round(gen_lon, 2)
    local_key = (rounded_lat, rounded_lon)
    redis_key = f"cache:geocode:{rounded_lat}:{rounded_lon}"

    # 1. Check Redis cache
    try:
        from app.infrastructure.redis import redis_client
        cached_val = await redis_client.get(redis_key)
        if cached_val:
            return cached_val.decode("utf-8") if isinstance(cached_val, bytes) else str(cached_val)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Redis geocode cache read bypassed: %s", exc)

    # 2. Check bounded local fallback cache
    if local_key in _BOUNDED_LOCAL_CACHE:
        _BOUNDED_LOCAL_CACHE.move_to_end(local_key)
        return _BOUNDED_LOCAL_CACHE[local_key]

    fallback = f"Approximate area near ({gen_lat:.2f}, {gen_lon:.2f}) [~5 km radius]"

    if not api_key:
        _cache_coarse_result(local_key, redis_key, fallback)
        return fallback

    # 3. Query Google Maps Geocoding API asynchronously with broad result types
    try:
        url = (
            "https://maps.googleapis.com/maps/api/geocode/json?"
            + urllib.parse.urlencode({
                "latlng": f"{gen_lat},{gen_lon}",
                "result_type": "locality|sublocality|administrative_area_level_2|administrative_area_level_1",
                "key": api_key,
            })
        )

        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=3.0)) as client:
            resp = await client.get(url, headers={"User-Agent": "Furrever-Backend/1.0"})
            if resp.status_code == 200:
                data = resp.json()
                if data.get("status") == "OK" and data.get("results"):
                    result = data["results"][0]
                    formatted = result.get("formatted_address")
                    if formatted:
                        coarse = f"{formatted} (approx. 5 km area)"
                        _cache_coarse_result(local_key, redis_key, coarse)
                        return coarse
    except Exception as exc:  # noqa: BLE001
        logger.warning("Google Geocoding API lookup failed gracefully: %s", exc)

    _cache_coarse_result(local_key, redis_key, fallback)
    return fallback


def _cache_coarse_result(local_key: tuple[float, float], redis_key: str, value: str) -> None:
    """Store geocoded coarse area in local bounded cache and fire-and-forget to Redis (24h TTL)."""
    # Local cache eviction
    if len(_BOUNDED_LOCAL_CACHE) >= _LOCAL_CACHE_MAX_SIZE:
        _BOUNDED_LOCAL_CACHE.popitem(last=False)
    _BOUNDED_LOCAL_CACHE[local_key] = value

    # Async Redis cache set (TTL: 86400s / 24h)
    import asyncio
    async def _set_redis() -> None:
        try:
            from app.infrastructure.redis import redis_client
            await redis_client.set(redis_key, value, ex=86400)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Redis geocode cache write skipped: %s", exc)
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(_set_redis())
    except RuntimeError:
        pass
