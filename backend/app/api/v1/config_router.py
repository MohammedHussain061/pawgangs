"""Router for public, safe frontend client configuration."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings

router = APIRouter(prefix="/config", tags=["config"])


class FrontendMapsConfig(BaseModel):
    maps_browser_key: str | None


class FrontendOAuthConfig(BaseModel):
    google_enabled: bool
    google_client_id: str | None = None
    apple_enabled: bool


@router.get(
    "/maps",
    response_model=FrontendMapsConfig,
    summary="Get safe public Google Maps browser key",
)
async def get_maps_config() -> FrontendMapsConfig:
    """Return browser-restricted Google Maps API key for client-side rendering.

    Security rule: NEVER exposes server-side geocoding key or secrets.
    """
    return FrontendMapsConfig(maps_browser_key=settings.GOOGLE_MAPS_BROWSER_API_KEY)


@router.get(
    "/oauth",
    response_model=FrontendOAuthConfig,
    summary="Get public OAuth provider availability status",
)
async def get_oauth_config() -> FrontendOAuthConfig:
    """Return whether Google and Apple OAuth providers are configured and available.

    Security rule: NEVER exposes client secrets, private keys, or credentials.
    """
    google_available = bool(
        settings.GOOGLE_OAUTH_ENABLED
        and (settings.GOOGLE_CLIENT_ID or settings.GOOGLE_OAUTH_CLIENT_ID)
        and (settings.GOOGLE_CLIENT_SECRET or settings.GOOGLE_OAUTH_CLIENT_SECRET)
    )
    apple_available = bool(
        settings.APPLE_CLIENT_ID
        and settings.APPLE_TEAM_ID
        and settings.APPLE_KEY_ID
        and settings.APPLE_PRIVATE_KEY
    )
    return FrontendOAuthConfig(
        google_enabled=google_available,
        google_client_id=(settings.GOOGLE_CLIENT_ID or settings.GOOGLE_OAUTH_CLIENT_ID) if google_available else None,
        apple_enabled=apple_available,
    )
