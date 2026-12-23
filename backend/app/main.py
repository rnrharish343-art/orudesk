
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import settings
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


@app.get("/")
def home():
    return {
        "message": "Welcome to OruDesk",
        "status": "running"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}
