from fastapi import APIRouter

from app.modules.auth.router import router as auth_router

router = APIRouter(prefix="/api/v1")

router.include_router(auth_router)

# Versioned application endpoints will be added here in later phases