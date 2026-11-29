from fastapi import APIRouter

from app.api.routes import auth, contracts, health, public_config

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(public_config.router)
api_router.include_router(auth.router)
api_router.include_router(contracts.router)
