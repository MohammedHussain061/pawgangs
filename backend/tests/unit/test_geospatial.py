"""Unit tests for geospatial generalization and coarse privacy preservation."""

from datetime import UTC

import pytest

from app.modules.finder.geospatial import (
    MIN_UNCERTAINTY_RADIUS_METERS,
    generalize_coordinates,
    haversine_distance_meters,
    reverse_geocode_coarse_area,
)


class TestGeospatialGeneralization:
    def test_haversine_distance_zero_for_same_point(self) -> None:
        dist = haversine_distance_meters(19.0760, 72.8777, 19.0760, 72.8777)
        assert dist == pytest.approx(0.0, abs=1e-3)

    def test_haversine_distance_known_points(self) -> None:
        # Distance between Mumbai (19.0760, 72.8777) and Pune (18.5204, 73.8567) is approx 118-120 km
        dist = haversine_distance_meters(19.0760, 72.8777, 18.5204, 73.8567)
        assert 115000 <= dist <= 125000

    def test_generalize_coordinates_minimum_uncertainty_radius(self) -> None:
        raw_lat = 19.0760
        raw_lon = 72.8777
        _gen_lat, _gen_lon, radius = generalize_coordinates(raw_lat, raw_lon)

        # Minimum uncertainty radius must be at least 5,000 meters
        assert radius >= MIN_UNCERTAINTY_RADIUS_METERS
        assert radius >= 5000

    def test_generalize_coordinates_strictly_covers_raw_position(self) -> None:
        raw_lat = 28.6139
        raw_lon = 77.2090
        device_acc = 50.0  # 50 meters GPS accuracy

        gen_lat, gen_lon, radius = generalize_coordinates(raw_lat, raw_lon, device_acc)

        # Distance from raw coordinate to generalized coordinate
        actual_dist = haversine_distance_meters(raw_lat, raw_lon, gen_lat, gen_lon)

        # The uncertainty radius MUST strictly cover the distance + device accuracy
        assert radius >= actual_dist + device_acc
        assert radius >= 5000

    def test_generalize_coordinates_with_large_accuracy_expands_radius(self) -> None:
        raw_lat = 47.6062
        raw_lon = -122.3321
        large_acc = 8000.0  # 8 km device uncertainty

        _gen_lat, _gen_lon, radius = generalize_coordinates(raw_lat, raw_lon, large_acc)
        assert radius >= 8000

    def test_generalize_coordinates_invalid_bounds_raises(self) -> None:
        with pytest.raises(ValueError, match="Invalid geographic coordinates"):
            generalize_coordinates(95.0, 72.0)

        with pytest.raises(ValueError, match="Invalid geographic coordinates"):
            generalize_coordinates(19.0, 195.0)


class TestReverseGeocoding:
    @pytest.mark.asyncio
    async def test_reverse_geocode_without_api_key_returns_safe_fallback(self) -> None:
        coarse = await reverse_geocode_coarse_area(19.05, 72.85, api_key=None)
        assert "Approximate area near" in coarse
        assert "5 km" in coarse
        # Must NEVER contain street numbers or exact addresses
        assert "Street" not in coarse
        assert "Avenue" not in coarse


class TestMathematicalGeospatialPrivacyGuarantees:
    """Formal mathematical and property-based verification of privacy guarantees."""

    def test_property_uncertainty_circle_covers_finder_location_across_global_sample(self) -> None:
        """Property: For any (lat, lon) on Earth and any device accuracy,
        the uncertainty circle R centered at (gen_lat, gen_lon) mathematically
        covers the ball B(raw, acc), and R >= 5000m.
        """
        import random
        rng = random.Random(42)  # Deterministic seed for reproducible property testing

        # Test across 300 globally distributed sample points
        for _ in range(300):
            raw_lat = rng.uniform(-89.0, 89.0)
            raw_lon = rng.uniform(-179.0, 179.0)
            device_acc = rng.choice([0.0, 5.0, 15.0, 65.0, 250.0, 1200.0, 8500.0, 25000.0])

            gen_lat, gen_lon, radius = generalize_coordinates(raw_lat, raw_lon, device_acc)

            # Invariant 1: Enforce minimum 5,000 meters uncertainty radius
            assert radius >= MIN_UNCERTAINTY_RADIUS_METERS, (
                f"Radius {radius} violated minimum 5000m at ({raw_lat}, {raw_lon})"
            )
            assert radius >= 5000

            # Invariant 2: Great circle distance from raw to generalized center
            distance_to_center = haversine_distance_meters(raw_lat, raw_lon, gen_lat, gen_lon)

            # Invariant 3: By triangle inequality, circle of radius R must fully contain
            # any point within device_acc of the raw location.
            # distance_to_center + device_acc <= radius
            assert radius >= distance_to_center + device_acc, (
                f"Uncertainty circle failed coverage at ({raw_lat}, {raw_lon}): "
                f"radius={radius}, dist={distance_to_center}, acc={device_acc}"
            )

            # Invariant 4: Coordinate bounds preserved
            assert -90.0 <= gen_lat <= 90.0
            assert -180.0 <= gen_lon <= 180.0

    def test_haversine_antipodal_points_never_raises_domain_error(self) -> None:
        """Haversine computation on antipodal points must not trigger math domain errors."""
        # True antipodal points: (0, 0) and (0, 180)
        dist = haversine_distance_meters(0.0, 0.0, 0.0, 180.0)
        assert 20000000 <= dist <= 20037500  # approx half Earth circumference

        # (45, 90) and (-45, -90)
        dist2 = haversine_distance_meters(45.0, 90.0, -45.0, -90.0)
        assert 20000000 <= dist2 <= 20037500

        # Poles: (90, 0) and (-90, 0)
        dist_poles = haversine_distance_meters(90.0, 0.0, -90.0, 0.0)
        assert 20000000 <= dist_poles <= 20037500

    def test_international_date_line_wraparound_coverage(self) -> None:
        """Coordinates near the International Date Line (+/-180 deg) must generalize correctly."""
        raw_lat = 10.0
        raw_lon = 179.95
        gen_lat, gen_lon, radius = generalize_coordinates(raw_lat, raw_lon, device_accuracy_meters=100.0)

        assert radius >= 5000
        dist = haversine_distance_meters(raw_lat, raw_lon, gen_lat, gen_lon)
        assert radius >= dist + 100.0

    def test_raw_coordinates_and_ip_never_persisted_in_schema(self) -> None:
        """Verify the database schema contains no columns for raw GPS coordinates or raw IP addresses."""
        from app.modules.finder.models import ScanEvent

        column_names = {c.name for c in ScanEvent.__table__.columns}

        # Forbidden columns that would violate user and finder privacy
        forbidden_columns = {
            "latitude",
            "longitude",
            "raw_latitude",
            "raw_longitude",
            "raw_lat",
            "raw_lon",
            "ip_address",
            "client_ip",
            "raw_ip",
        }
        intersection = column_names.intersection(forbidden_columns)
        assert len(intersection) == 0, f"Schema contains forbidden privacy-violating columns: {intersection}"

        # Allowed privacy-preserving columns only
        assert "generalized_latitude" in column_names
        assert "generalized_longitude" in column_names
        assert "uncertainty_radius_meters" in column_names
        assert "ip_hash" in column_names  # Keyed HMAC only

    @pytest.mark.asyncio
    async def test_denied_location_scan_never_exposes_earlier_scan_coordinates(self) -> None:
        """A scan with denied location must NEVER reveal coordinates from a previous scan."""
        import uuid
        from datetime import datetime
        from unittest.mock import AsyncMock, MagicMock

        from app.modules.finder.models import ScanEvent
        from app.modules.pets.models import Pet
        from app.modules.pets.services import (
            get_pet_last_scan,
            get_pet_last_scan_detail,
        )

        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        pet = Pet(id=pet_id, owner_id=owner_id, name="Charlie", species="Dog")

        # Later scan with location denied
        t_late = datetime(2026, 11, 10, 12, 0, 0, tzinfo=UTC)

        denied_latest_scan = ScanEvent(
            id=uuid.uuid4(),
            tag_id=uuid.uuid4(),
            pet_id=pet_id,
            location_provenance="none",
            coarse_area="Location not shared",
            generalized_latitude=None,
            generalized_longitude=None,
            uncertainty_radius_meters=None,
            location_consent_status="denied",
            created_at=t_late,
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()

        # Mock pet ownership check and last scan query returning the denied scan
        r_pet = MagicMock(); r_pet.scalar_one_or_none.return_value = pet
        r_scan = MagicMock(); r_scan.scalar_one_or_none.return_value = denied_latest_scan
        mock_db.execute.side_effect = [r_pet, r_scan]

        detail = await get_pet_last_scan_detail(mock_db, pet_id=pet_id, owner_id=owner_id)

        assert detail.location_shared is False
        assert detail.location_unavailable is True
        assert detail.generalized_latitude is None
        assert detail.generalized_longitude is None
        assert detail.uncertainty_radius_meters is None
        assert detail.coarse_area == "Location not shared"
        assert detail.scanned_at == t_late

        # Also verify get_pet_last_scan summary
        r_scan_summary = MagicMock(); r_scan_summary.scalar_one_or_none.return_value = denied_latest_scan
        mock_db.execute.side_effect = [r_scan_summary]
        last_at, last_loc = await get_pet_last_scan(mock_db, pet_id)
        assert last_at == t_late
        assert last_loc == "Location not shared"

