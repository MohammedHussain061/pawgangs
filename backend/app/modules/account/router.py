"""Router for authenticated account self-service endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db import get_db
from app.modules.account.schemas import UserDataExportResponse
from app.modules.account.services import build_user_data_export
from app.modules.auth.security import TokenData, get_current_user

router = APIRouter(prefix="/account", tags=["account"])


@router.get(
    "/data-export",
    response_model=UserDataExportResponse,
    summary="Download a complete personal data export for the authenticated user",
    responses={
        200: {
            "description": "Downloadable JSON export of the authenticated user's personal data.",
            "content": {"application/json": {}},
        },
        401: {"description": "Authentication required."},
    },
)
async def export_user_data(
    current_user: TokenData = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export all personal data owned by the authenticated user as a downloadable JSON file.

    Identity is derived strictly from the authenticated token.
    Responses are marked `Cache-Control: no-store, private` and exclude all passwords,
    tokens, secrets, raw IP/UA hashes, and other users' records.
    """
    export_payload = await build_user_data_export(db, user_id=current_user.user_id)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    filename = f"furever-data-export-{timestamp}.json"

    return Response(
        content=export_payload.model_dump_json(indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store, private",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
        },
    )
