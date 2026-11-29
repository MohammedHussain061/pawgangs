from app.modules.finder.schemas import (
    FinderPublicProfileResponse,
    FinderScanRecordRequest,
    FinderScanRecordResponse,
)


def test_finder_public_profile_response() -> None:
    profile = FinderPublicProfileResponse(
        valid=True,
        serial="FUR-8K2M4P9XX",
        pet_name="Bella",
        species="dog",
        breed="Golden Retriever",
        status="lost",
        lost_message="Lost in Central Park, please call!",
        primary_phone="+1 555-0199",
        whatsapp_url="https://wa.me/15550199",
        public_details={"collar_colour": "Red", "responds_to_names": "Bella, Bells"},
    )
    assert profile.valid is True
    assert profile.serial == "FUR-8K2M4P9XX"
    assert profile.pet_name == "Bella"
    assert profile.status == "lost"
    assert profile.whatsapp_url == "https://wa.me/15550199"
    assert profile.public_details["collar_colour"] == "Red"


def test_finder_scan_record_request() -> None:
    scan = FinderScanRecordRequest(
        location_consent="granted",
        approximate_area="Central Park, NY (approx 5km)",
        idempotency_key="unique-scan-12345",
    )
    assert scan.location_consent == "granted"
    assert scan.approximate_area == "Central Park, NY (approx 5km)"
    assert scan.idempotency_key == "unique-scan-12345"


def test_finder_scan_record_response() -> None:
    resp = FinderScanRecordResponse(
        recorded=True,
        message="Scan event logged successfully.",
    )
    assert resp.recorded is True
    assert resp.message == "Scan event logged successfully."
