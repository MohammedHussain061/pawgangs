"""Router for in-dashboard owner notifications."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db import get_db
from app.modules.auth.security import TokenData, get_current_user
from app.modules.notifications.schemas import (
    NotificationReadResponse,
    NotificationResponse,
    NotificationUnreadCountResponse,
)
from app.modules.notifications.services import (
    get_owner_unread_count,
    list_owner_notifications,
    mark_notification_as_read,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get(
    "",
    response_model=list[NotificationResponse],
    summary="List authenticated owner notifications",
)
async def get_notifications(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationResponse]:
    """Retrieve owner notifications ordered from newest to oldest with pagination support."""
    return await list_owner_notifications(
        db,
        owner_id=current_user.user_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/unread-count",
    response_model=NotificationUnreadCountResponse,
    summary="Get unread notification count for badge display",
)
async def get_unread_count(
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationUnreadCountResponse:
    """Return count of unread notifications for dashboard polling."""
    return await get_owner_unread_count(
        db,
        owner_id=current_user.user_id,
    )


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationReadResponse,
    summary="Mark a notification as read",
)
async def patch_notification_read(
    notification_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationReadResponse:
    """Mark a notification as read by the owner."""
    return await mark_notification_as_read(
        db,
        notification_id=notification_id,
        owner_id=current_user.user_id,
    )


@router.post(
    "/{notification_id}/read",
    response_model=NotificationReadResponse,
    summary="Mark a notification as read (POST alias)",
)
async def post_notification_read(
    notification_id: uuid.UUID,
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationReadResponse:
    """Mark a notification as read by the owner (POST compatibility)."""
    return await mark_notification_as_read(
        db,
        notification_id=notification_id,
        owner_id=current_user.user_id,
    )
