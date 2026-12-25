
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    DATABASE_URL_UNPOOLED: str | None = None
    NEON_AUTH_BASE_URL: str | None = None
    APP_ENV: Literal["development", "test", "production"] = "production"
    JWT_NBF_DIAGNOSTICS_ENABLED: bool = False
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @field_validator("CORS_ORIGINS")
    @classmethod
    def reject_wildcard_cors_origins(cls, origins: list[str]) -> list[str]:
        if "*" in origins:
            raise ValueError("CORS_ORIGINS must contain explicit origins")
        return origins

    @model_validator(mode="after")
    def restrict_jwt_nbf_diagnostics_to_development(self) -> "Settings":
        if self.JWT_NBF_DIAGNOSTICS_ENABLED and self.APP_ENV != "development":
            raise ValueError(
                "JWT_NBF_DIAGNOSTICS_ENABLED can only be enabled in development"
            )
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8"
    )


settings = Settings()
