from fastapi import APIRouter

from app.api.v1.config_router import router as config_router
from app.modules.account.router import router as account_router
from app.modules.auth.router import router as auth_router
from app.modules.commerce.router import router as commerce_router
from app.modules.finder.router import router as finder_router
from app.modules.notifications.router import router as notifications_router
from app.modules.notifications.webhook_router import router as webhook_router
from app.modules.pets.router import router as pets_router
from app.modules.tags.router import router as tags_router

router = APIRouter(prefix="/api/v1")

router.include_router(account_router)
router.include_router(auth_router)
router.include_router(commerce_router)
router.include_router(pets_router)
router.include_router(tags_router)
router.include_router(finder_router)
router.include_router(notifications_router)
router.include_router(webhook_router)
router.include_router(config_router)

