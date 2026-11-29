"""Repeatable, idempotent demo data seeder for Furever client demonstration.

Seeds:
- Demo Owner account: demo.owner@furever.test
- Two realistic pets:
  1. Bella (Golden Retriever, status: lost)
  2. Milo (Tabby Cat, status: normal)
- Two pre-provisioned physical tags with valid checksum serials:
  - FUR-8K2M4P9XX (assigned to Bella)
  - FUR-3N7Q9W2YF (assigned to Milo)
- Sample scan event for Bella with coarse geographic area (Seattle, WA).
"""

import asyncio
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db import AsyncSessionLocal
from app.modules.auth.models import User
from app.modules.auth.security import hash_password
from app.modules.finder.models import ScanEvent
from app.modules.pets.models import Pet, PetFieldVisibility
from app.modules.pets.services import ALLOW_LISTED_VISIBILITY_FIELDS
from app.modules.tags.models import Tag, TagAssignment, TagClaim
from app.modules.tags.security import (
    compute_tag_lookup_hmac,
    hash_activation_pin,
)

DEMO_OWNER_EMAIL = "demo.owner@furever.com"
DEMO_OWNER_PASSWORD = "DemoPassword1234!"

BELLA_SERIAL = "FUR-8K2M4P9XX"
MILO_SERIAL = "FUR-3N7Q9W2YF"


async def seed_demo_data(db: AsyncSession) -> dict[str, str]:
    """Execute idempotent demo seed."""
    now = datetime.now()

    # 1. Demo Owner
    stmt = select(User).where(User.email == DEMO_OWNER_EMAIL)
    res = await db.execute(stmt)
    owner = res.scalar_one_or_none()

    if not owner:
        owner = User(
            id=uuid.uuid4(),
            email=DEMO_OWNER_EMAIL,
            hashed_password=hash_password(DEMO_OWNER_PASSWORD),
            status="active",
            email_verified_at=now,
            phone_number="+15550192834",
            phone_verified_at=now,
            is_whatsapp_enabled=True,
            public_disclosure_acknowledged_at=now,
        )
        db.add(owner)
        await db.flush()
    else:
        if not owner.phone_verified_at:
            owner.phone_number = "+15550192834"
            owner.phone_verified_at = now
            owner.is_whatsapp_enabled = True
            owner.public_disclosure_acknowledged_at = now
            await db.flush()

    # 2. Demo Pets
    # Pet 1: Bella (Lost)
    p1_stmt = select(Pet).where(Pet.owner_id == owner.id, Pet.name == "Bella")
    p1_res = await db.execute(p1_stmt)
    bella = p1_res.scalar_one_or_none()

    if not bella:
        bella = Pet(
            id=uuid.uuid4(),
            owner_id=owner.id,
            name="Bella",
            species="dog",
            breed="Golden Retriever",
            age_display="3 years",
            gender="female",
            coat_colour="Golden",
            medical_information="Needs daily allergy medication (Apoquel 16mg). Do not administer unfamiliar drugs.",
            care_instructions="Very friendly with children and other dogs. Loves tennis balls.",
            temperament="Affectionate, outgoing, playful",
            feeding_warnings="Strictly no poultry or chicken meal (severe allergy).",
            collar_colour="Red nylon collar with quick-release buckle",
            distinguishing_features="Small white star marking on chest; black nose leather",
            responds_to_names="Bella, Bellie, Bells",
            status="lost",
            lost_message="Bella slipped out of her leash near Green Lake Park in Seattle! She is extremely friendly, microchipped, and loves people. Please call or WhatsApp our emergency number immediately if found.",
            photo_url="https://images.unsplash.com/photo-1552053831-71594a27632d?auto=format&fit=crop&q=80&w=800",
        )
        db.add(bella)
        await db.flush()

        # Set default visibility
        for k in ALLOW_LISTED_VISIBILITY_FIELDS:
            is_pub = k not in ("medical_information", "care_instructions", "feeding_warnings")
            db.add(PetFieldVisibility(pet_id=bella.id, field_key=k, is_public=is_pub))

    # Pet 2: Milo (Normal)
    p2_stmt = select(Pet).where(Pet.owner_id == owner.id, Pet.name == "Milo")
    p2_res = await db.execute(p2_stmt)
    milo = p2_res.scalar_one_or_none()

    if not milo:
        milo = Pet(
            id=uuid.uuid4(),
            owner_id=owner.id,
            name="Milo",
            species="cat",
            breed="Domestic Shorthair Tabby",
            age_display="2 years",
            gender="male",
            coat_colour="Brown Classic Tabby with white chest and paws",
            medical_information=None,
            care_instructions="Indoor-only cat. May be timid if frightened.",
            temperament="Gentle, curious, gentle purrer",
            feeding_warnings=None,
            collar_colour="Teal reflective collar with bell",
            distinguishing_features="White bib chest, four white paws, green eyes",
            responds_to_names="Milo, Mimi",
            status="normal",
            lost_message=None,
            photo_url="https://images.unsplash.com/photo-1514888286974-6c03e2ca1dba?auto=format&fit=crop&q=80&w=800",
        )
        db.add(milo)
        await db.flush()

        for k in ALLOW_LISTED_VISIBILITY_FIELDS:
            is_pub = k not in ("medical_information", "care_instructions", "feeding_warnings")
            db.add(PetFieldVisibility(pet_id=milo.id, field_key=k, is_public=is_pub))

    # Pet 3: Luna (Normal, No Scans recorded)
    p3_stmt = select(Pet).where(Pet.owner_id == owner.id, Pet.name == "Luna")
    p3_res = await db.execute(p3_stmt)
    luna = p3_res.scalar_one_or_none()

    if not luna:
        luna = Pet(
            id=uuid.uuid4(),
            owner_id=owner.id,
            name="Luna",
            species="dog",
            breed="French Bulldog",
            age_display="1 year",
            gender="female",
            coat_colour="Fawn",
            medical_information=None,
            care_instructions="Friendly puppy. Regular walks.",
            temperament="Playful, affectionate",
            feeding_warnings=None,
            collar_colour="Purple nylon collar",
            distinguishing_features="Bat ears, dark muzzle mask",
            responds_to_names="Luna, Lulu",
            status="normal",
            lost_message=None,
            photo_url="https://images.unsplash.com/photo-1583511655857-d19b40a7a54e?auto=format&fit=crop&q=80&w=800",
        )
        db.add(luna)
        await db.flush()

        for k in ALLOW_LISTED_VISIBILITY_FIELDS:
            is_pub = k not in ("medical_information", "care_instructions", "feeding_warnings")
            db.add(PetFieldVisibility(pet_id=luna.id, field_key=k, is_public=is_pub))

    # 3. Tags
    # Tag 1 for Bella
    t1_hmac = compute_tag_lookup_hmac(BELLA_SERIAL)
    t1_stmt = select(Tag).where(Tag.serial_lookup_hmac == t1_hmac)
    t1_res = await db.execute(t1_stmt)
    tag1 = t1_res.scalar_one_or_none()

    if not tag1:
        tag1 = Tag(
            id=uuid.uuid4(),
            serial_lookup_hmac=t1_hmac,
            display_serial=BELLA_SERIAL,
            activation_pin_hash=hash_activation_pin("1234"),
            state="claimed",
            pin_consumed_at=now,
        )
        db.add(tag1)
        await db.flush()

        db.add(TagClaim(tag_id=tag1.id, owner_user_id=owner.id, claim_status="current"))
        db.add(TagAssignment(tag_id=tag1.id, pet_id=bella.id, assigned_by_user_id=owner.id))

    # Tag 2 for Milo
    t2_hmac = compute_tag_lookup_hmac(MILO_SERIAL)
    t2_stmt = select(Tag).where(Tag.serial_lookup_hmac == t2_hmac)
    t2_res = await db.execute(t2_stmt)
    tag2 = t2_res.scalar_one_or_none()

    if not tag2:
        tag2 = Tag(
            id=uuid.uuid4(),
            serial_lookup_hmac=t2_hmac,
            display_serial=MILO_SERIAL,
            activation_pin_hash=hash_activation_pin("5678"),
            state="claimed",
            pin_consumed_at=now,
        )
        db.add(tag2)
        await db.flush()

        db.add(TagClaim(tag_id=tag2.id, owner_user_id=owner.id, claim_status="current"))
        db.add(TagAssignment(tag_id=tag2.id, pet_id=milo.id, assigned_by_user_id=owner.id))

    # 4. Sample Scan Events
    # 4a. Scan for Bella (Location Shared via GPS)
    scan_stmt = select(ScanEvent).where(ScanEvent.tag_id == tag1.id)
    scan_res = await db.execute(scan_stmt)
    existing_scan = scan_res.scalar_one_or_none()

    if not existing_scan:
        scan = ScanEvent(
            tag_id=tag1.id,
            pet_id=bella.id,
            location_provenance="gps",
            coarse_area="Green Lake Park area, Seattle, WA (approx. 5 km radius)",
            generalized_latitude=47.6800,
            generalized_longitude=-122.3300,
            uncertainty_radius_meters=5000,
            location_consent_status="granted",
            location_consent_at=now,
            idempotency_key="demo-scan-bella-001",
        )
        db.add(scan)
    else:
        # Ensure existing scan has coordinates and uncertainty radius populated
        if existing_scan.generalized_latitude is None:
            existing_scan.generalized_latitude = 47.6800
            existing_scan.generalized_longitude = -122.3300
            existing_scan.uncertainty_radius_meters = 5000
            existing_scan.location_provenance = "gps"
            existing_scan.location_consent_status = "granted"

    # 4b. Scan for Milo (Location Denied by finder)
    milo_scan_stmt = select(ScanEvent).where(ScanEvent.tag_id == tag2.id)
    milo_scan_res = await db.execute(milo_scan_stmt)
    existing_milo_scan = milo_scan_res.scalar_one_or_none()

    if not existing_milo_scan:
        milo_scan = ScanEvent(
            tag_id=tag2.id,
            pet_id=milo.id,
            location_provenance="none",
            coarse_area="Location not shared",
            location_consent_status="denied",
            location_consent_at=None,
            idempotency_key="demo-scan-milo-001",
        )
        db.add(milo_scan)

    await db.commit()

    return {
        "owner_email": DEMO_OWNER_EMAIL,
        "owner_password": DEMO_OWNER_PASSWORD,
        "bella_serial": BELLA_SERIAL,
        "bella_finder_url": f"http://localhost:8000/api/v1/finder/{BELLA_SERIAL}",
        "milo_serial": MILO_SERIAL,
        "milo_finder_url": f"http://localhost:8000/api/v1/finder/{MILO_SERIAL}",
    }


if __name__ == "__main__":
    async def main() -> None:
        async with AsyncSessionLocal() as session:
            info = await seed_demo_data(session)
            print("Demo data seeded successfully:")
            for k, v in info.items():
                print(f"  {k}: {v}")

    asyncio.run(main())
