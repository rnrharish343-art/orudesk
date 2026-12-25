
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers.businesses import router as businesses_router
from app.routers.customers import router as customers_router
from app.routers.inventory import router as inventory_router
from app.routers.orders import router as orders_router
from app.routers.products import router as products_router
from app.security import get_neon_auth_urls


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.NEON_AUTH_BASE_URL is not None:
        get_neon_auth_urls(settings.NEON_AUTH_BASE_URL)
    yield


app = FastAPI(
    title="OruDesk API",
    description="Business management and AI communication platform",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)
app.include_router(businesses_router)
app.include_router(customers_router)
app.include_router(orders_router)
app.include_router(products_router)
app.include_router(inventory_router)


@app.get("/")
def home():
    return {
        "message": "Welcome to OruDesk",
        "status": "running"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}
