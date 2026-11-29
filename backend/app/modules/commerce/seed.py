"""Idempotent catalog seed/import for the 3 smart collars from the new frontend.

Preserves verified product names, slugs, taglines, descriptions, highlights,
sizes (XS, S, M, L), and INR pricing from `pawww-pet-care-market-clean/src/lib/catalog.ts`.

IMPORTANT:
- Production SKUs, stock quantities, and hosted product image URLs are NOT present
  in the frontend prototype and require client confirmation.
- Therefore, seeded products default to `is_published=False` and variants use
  `inventory_tracking_enabled=False, stock_quantity=None` with deterministic draft SKUs
  so incomplete commercial records are never exposed publicly until confirmed.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.commerce.models import Product, ProductVariant

VERIFIED_COLLAR_CATALOG: list[dict[str, Any]] = [
    {
        "slug": "powder-blue",
        "name": "Powder blue",
        "tagline": "Soft-touch webbing with a weather-sealed NFC tag.",
        "description": (
            "Our softest everyday collar. Breathable woven webbing, a quick-release buckle "
            "and the Furrever smart tag — ready for walks, naps and everything in between."
        ),
        "category": "smart_collar",
        "colour": "Powder blue",
        "price_minor_units": 249900,  # ₹2,499
        "currency": "INR",
        "highlights": [
            "Soft-touch woven webbing",
            "Quick-release safety buckle",
            "Weather-sealed NFC tag",
        ],
        "sizes": ["XS", "S", "M", "L"],
        "draft_sku_prefix": "DRAFT-SKY01",
    },
    {
        "slug": "blush-pink",
        "name": "Blush pink",
        "tagline": "A gentle everyday collar made for long adventures.",
        "description": (
            "Lightweight and gentle on fur, with a slim profile that suits cats and small dogs "
            "just as well as bigger adventurers."
        ),
        "category": "smart_collar",
        "colour": "Blush pink",
        "price_minor_units": 249900,  # ₹2,499
        "currency": "INR",
        "highlights": [
            "Lightweight slim profile",
            "Gentle on fur",
            "Weather-sealed NFC tag",
        ],
        "sizes": ["XS", "S", "M", "L"],
        "draft_sku_prefix": "DRAFT-ROSE02",
    },
    {
        "slug": "charcoal",
        "name": "Charcoal",
        "tagline": "Minimal, durable and quietly reflective after dark.",
        "description": (
            "Built for evening walks. Reflective stitching catches headlights and torchlight, "
            "while the tough webbing handles muddy parks and monsoon puddles."
        ),
        "category": "smart_collar",
        "colour": "Charcoal",
        "price_minor_units": 269900,  # ₹2,699
        "currency": "INR",
        "highlights": [
            "Reflective stitching",
            "Extra-durable webbing",
            "Weather-sealed NFC tag",
        ],
        "sizes": ["XS", "S", "M", "L"],
        "draft_sku_prefix": "DRAFT-INK03",
    },
]


async def seed_collar_catalog(
    db: AsyncSession, *, publish: bool = False
) -> dict[str, int]:
    """Idempotently seed the 3 verified collar products and their size variants.

    Returns counts of created/existing products and variants.
    """
    products_created = 0
    variants_created = 0

    for item in VERIFIED_COLLAR_CATALOG:
        stmt = select(Product).where(Product.slug == item["slug"])
        res = await db.execute(stmt)
        product = res.scalar_one_or_none()

        if not product:
            product = Product(
                slug=item["slug"],
                name=item["name"],
                tagline=item["tagline"],
                description=item["description"],
                category=item["category"],
                image_url=None,
                gallery_urls=[],
                highlights=list(item["highlights"]),
                is_active=True,
                is_published=publish,
            )
            db.add(product)
            await db.flush()
            products_created += 1

        for size in item["sizes"]:
            sku = f"{item['draft_sku_prefix']}-{size}"
            v_stmt = select(ProductVariant).where(ProductVariant.sku == sku)
            v_res = await db.execute(v_stmt)
            variant = v_res.scalar_one_or_none()
            if not variant:
                variant = ProductVariant(
                    product_id=product.id,
                    sku=sku,
                    size=size,
                    colour=item["colour"],
                    price_minor_units=item["price_minor_units"],
                    currency=item["currency"],
                    inventory_tracking_enabled=False,
                    stock_quantity=None,
                    is_active=True,
                )
                db.add(variant)
                variants_created += 1

    await db.commit()
    return {
        "products_created": products_created,
        "variants_created": variants_created,
    }
