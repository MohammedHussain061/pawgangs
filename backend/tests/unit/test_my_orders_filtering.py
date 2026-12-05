"""Regression tests for strict AND filtering on My Orders (`GET /api/v1/orders`)."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.dialects import sqlite

from app.infrastructure.db import get_db
from app.main import app
from app.modules.auth.security import get_current_user
from app.modules.commerce.models import Order
from app.modules.commerce.services import list_orders


def _make_order(
    *,
    user_id: uuid.UUID,
    code: str,
    order_status: str,
    payment_status: str,
    created_at: datetime,
) -> Order:
    order_id = uuid.uuid4()
    return Order(
        id=order_id,
        user_id=user_id,
        guest_email=None,
        guest_phone=None,
        guest_access_token_hash=None,
        order_number=f"FUR-{code}",
        order_status=order_status,
        payment_status=payment_status,
        subtotal_minor_units=249900,
        shipping_minor_units=0,
        discount_minor_units=0,
        tax_minor_units=0,
        total_minor_units=249900,
        currency="INR",
        shipping_address_snapshot={
            "full_name": "Ananya Rao",
            "address_line1": "12 Besant Ave",
            "city": "Chennai",
            "state": "Tamil Nadu",
            "postal_code": "600020",
            "country": "IN",
        },
        items=[],
        payments=[],
        created_at=created_at,
        updated_at=created_at,
    )


class _SqliteOrderDb:
    """Executes real compiled SQLAlchemy queries from `list_orders` against SQLite."""

    def __init__(self, orders: list[Order]) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        col_defs = ", ".join(
            f"{col.name} TEXT PRIMARY KEY" if col.name == "id" else f"{col.name} TEXT"
            for col in Order.__table__.columns
        )
        self.conn.execute(f"CREATE TABLE orders ({col_defs})")
        self._orders_by_id: dict[str, Order] = {}
        for o in orders:
            oid = o.id.hex
            uid = o.user_id.hex if o.user_id is not None else None
            self._orders_by_id[oid] = o
            self.conn.execute(
                "INSERT INTO orders (id, user_id, order_number, order_status, payment_status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (oid, uid, o.order_number, o.order_status, o.payment_status, o.created_at.isoformat()),
            )
        self.conn.commit()
        self.compiled_sqls: list[str] = []

    async def execute(self, stmt: Any) -> MagicMock:
        compiled = str(
            stmt.compile(
                dialect=sqlite.dialect(),
                compile_kwargs={"literal_binds": True},
            )
        )
        self.compiled_sqls.append(compiled)
        # SQLite stores ISO timestamps; normalize naive/aware formatting if needed
        rows = self.conn.execute(compiled).fetchall()

        res = MagicMock()
        if "count(" in compiled.lower():
            res.scalar.return_value = int(rows[0][0]) if rows else 0
        else:
            matched = [self._orders_by_id[row["id"]] for row in rows]
            res.scalars.return_value.all.return_value = matched
        return res


def _seed_seven_conflicting_orders(user_id: uuid.UUID, other_user_id: uuid.UUID) -> list[Order]:
    base = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    specs = [
        ("A", user_id, "pending", "failed", 0),
        ("B", user_id, "pending", "captured", 1),
        ("C", user_id, "pending", "cancelled", 2),
        ("D", user_id, "confirmed", "failed", 3),
        ("E", user_id, "confirmed", "captured", 4),
        ("F", user_id, "processing", "failed", 5),
        ("G", user_id, "cancelled", "failed", 6),
        ("OTHER", other_user_id, "pending", "failed", 7),
    ]
    return [
        _make_order(
            user_id=uid,
            code=code,
            order_status=order_status,
            payment_status=payment_status,
            created_at=base + timedelta(minutes=offset_min),
        )
        for code, uid, order_status, payment_status, offset_min in specs
    ]


@pytest.mark.asyncio
async def test_list_orders_strict_and_logic_across_seven_conflicting_orders() -> None:
    user_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    db = _SqliteOrderDb(_seed_seven_conflicting_orders(user_id, other_user_id))

    # 1. Pending + Failed -> only A
    items, total = await list_orders(db, user_id=user_id, order_status="pending", payment_status="failed")
    assert total == 1
    assert [o.order_number for o in items] == ["FUR-A"]

    # 2. Pending + Captured -> only B
    items, total = await list_orders(db, user_id=user_id, order_status="pending", payment_status="captured")
    assert total == 1
    assert [o.order_number for o in items] == ["FUR-B"]

    # 3. Pending + All (None) -> A, B, C (newest first)
    items, total = await list_orders(db, user_id=user_id, order_status="pending", payment_status=None)
    assert total == 3
    assert {o.order_number for o in items} == {"FUR-A", "FUR-B", "FUR-C"}

    # 4. All (None) + Failed -> A, D, F, G
    items, total = await list_orders(db, user_id=user_id, order_status=None, payment_status="failed")
    assert total == 4
    assert {o.order_number for o in items} == {"FUR-A", "FUR-D", "FUR-F", "FUR-G"}

    # 5. Confirmed + Failed -> only D
    items, total = await list_orders(db, user_id=user_id, order_status="confirmed", payment_status="failed")
    assert total == 1
    assert [o.order_number for o in items] == ["FUR-D"]

    # 6. All + All -> all 7 orders for user_id (never OTHER user's order)
    items, total = await list_orders(db, user_id=user_id, order_status=None, payment_status=None)
    assert total == 7
    assert {o.order_number for o in items} == {
        "FUR-A",
        "FUR-B",
        "FUR-C",
        "FUR-D",
        "FUR-E",
        "FUR-F",
        "FUR-G",
    }

    # 7. Processing + Pending -> 0 (F is processing+failed, must NOT match)
    items, total = await list_orders(db, user_id=user_id, order_status="processing", payment_status="pending")
    assert total == 0
    assert items == []

    # 8. Pagination preserves filtered total while slicing items
    items, total = await list_orders(
        db,
        user_id=user_id,
        order_status=None,
        payment_status="failed",
        limit=2,
        offset=0,
    )
    assert total == 4
    assert len(items) == 2

    # 9. Whitespace/case normalization works; invalid statuses raise 422
    items, total = await list_orders(
        db,
        user_id=user_id,
        order_status="  CONFIRMED ",
        payment_status=" Failed ",
    )
    assert total == 1
    assert [o.order_number for o in items] == ["FUR-D"]

    with pytest.raises(HTTPException) as exc_bad_order:
        await list_orders(db, user_id=user_id, order_status="all")
    assert exc_bad_order.value.status_code == 422

    with pytest.raises(HTTPException) as exc_bad_payment:
        await list_orders(db, user_id=user_id, payment_status="invalid")
    assert exc_bad_payment.value.status_code == 422


@pytest.mark.asyncio
async def test_get_orders_endpoint_applies_strict_and_query_filters() -> None:
    user_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    db = _SqliteOrderDb(_seed_seven_conflicting_orders(user_id, other_user_id))

    fake_user = MagicMock()
    fake_user.user_id = user_id

    async def _override_db():
        yield db

    async def _override_user():
        return fake_user

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get(
                "/api/v1/orders",
                params={"limit": 10, "offset": 0, "order_status": "pending", "payment_status": "failed"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["total"] == 1
            assert [o["order_number"] for o in body["items"]] == ["FUR-A"]

            res_all_failed = await client.get(
                "/api/v1/orders",
                params={"limit": 10, "offset": 0, "payment_status": "failed"},
            )
            assert res_all_failed.status_code == 200
            assert res_all_failed.json()["total"] == 4

            res_all = await client.get("/api/v1/orders", params={"limit": 10, "offset": 0})
            assert res_all.status_code == 200
            assert res_all.json()["total"] == 7
    finally:
        app.dependency_overrides.clear()
