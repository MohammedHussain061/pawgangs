"""Router for public finder resolution and scan recording endpoints."""

import redis.asyncio as redis
from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.cloudflare import extract_client_ip
from app.infrastructure.db import get_db
from app.infrastructure.rate_limiter import check_rate_limit, hmac_identifier
from app.infrastructure.redis import get_redis
from app.modules.auth.security import TokenData, get_current_user
from app.modules.finder.schemas import (
    FinderPublicProfileResponse,
    FinderScanRecordRequest,
    FinderScanRecordResponse,
    OwnerScanEventResponse,
)
from app.modules.finder.services import (
    list_owner_scans,
    record_finder_scan,
    resolve_finder_profile,
)

router = APIRouter(tags=["finder"])


@router.post(
    "/finder/{serial}/resolve",
    response_model=FinderPublicProfileResponse,
    summary="Validate and resolve a tag serial, immediately registering a scan and notifying owner",
)
async def post_resolve_finder_profile(
    serial: str,
    http_request: Request,
    user_agent: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> FinderPublicProfileResponse:
    """Explicit mutative finder resolution endpoint.

    Validates serial, returns approved public recovery profile, immediately creates a
    persistent scan event, and dispatches owner notifications before location prompt.
    Rate limited to mitigate enumeration attacks.
    """
    client_ip = extract_client_ip(http_request)
    await check_rate_limit(
        redis_conn,
        key=f"rl:finder:ip:{hmac_identifier(client_ip)}",
        limit=20,
        window_seconds=600,
    )

    return await resolve_finder_profile(
        db,
        serial=serial,
        client_ip=client_ip,
        user_agent=user_agent,
        record_scan=True,
    )


@router.get(
    "/finder/{serial}",
    response_model=FinderPublicProfileResponse,
    summary="Resolve a tag serial to a public recovery profile",
)
async def get_finder_profile(
    serial: str,
    http_request: Request,
    user_agent: str | None = Header(default=None),
    immediate_scan: bool = False,
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> FinderPublicProfileResponse:
    """Public finder endpoint. Returns owner-approved public pet recovery information.

    Requires no login. Applies rate limiting to mitigate enumeration attacks.
    By default (immediate_scan=False), provides idempotent read-only profile lookup.
    Mutative scan registration and notification must be performed via POST /finder/{serial}/resolve.
    """
    client_ip = extract_client_ip(http_request)
    # Rate limit: 20 serial checks per IP per 10 minutes
    await check_rate_limit(
        redis_conn,
        key=f"rl:finder:ip:{hmac_identifier(client_ip)}",
        limit=20,
        window_seconds=600,
    )

    return await resolve_finder_profile(
        db,
        serial=serial,
        client_ip=client_ip,
        user_agent=user_agent,
        record_scan=immediate_scan,
    )


@router.post(
    "/finder/{serial}/scan",
    response_model=FinderScanRecordResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a finder scan event with optional coarse location consent",
)
async def post_finder_scan(
    serial: str,
    request: FinderScanRecordRequest,
    http_request: Request,
    user_agent: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
    redis_conn: redis.Redis = Depends(get_redis),
) -> FinderScanRecordResponse:
    """Record an audit scan event when a finder interacts with a pet's profile.

    Stores coarse area text only when consent is granted. Never stores raw GPS.
    """
    client_ip = extract_client_ip(http_request)
    # Rate limit: 10 scan records per IP per 10 minutes
    await check_rate_limit(
        redis_conn,
        key=f"rl:scan:ip:{hmac_identifier(client_ip)}",
        limit=10,
        window_seconds=600,
    )

    return await record_finder_scan(
        db,
        serial=serial,
        request=request,
        client_ip=client_ip,
        user_agent=user_agent,
    )


@router.get(
    "/scans",
    response_model=list[OwnerScanEventResponse],
    summary="List recent scan events for all owned pets",
)
async def get_owner_scans(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[OwnerScanEventResponse]:
    """Return historical scan events for pets owned by the authenticated user with pagination support."""
    return await list_owner_scans(db, owner_id=current_user.user_id, limit=limit, offset=offset)
