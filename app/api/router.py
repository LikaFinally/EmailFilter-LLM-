from fastapi import APIRouter

from app.api.category_api import router as category_router
from app.api.classification_api import router as classification_router
from app.api.email_api import router as email_router
from app.api.log_api import router as log_router
from app.api.rule_api import router as rule_router

api_router = APIRouter()
api_router.include_router(category_router)
api_router.include_router(rule_router)
api_router.include_router(email_router)
api_router.include_router(classification_router)
api_router.include_router(log_router)
