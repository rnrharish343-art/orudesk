from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BusinessCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    business_type: str = Field(min_length=1, max_length=100)
    description: str | None = None

    @field_validator("name", "business_type")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be empty")
        return value


class BusinessResponse(BaseModel):
    id: UUID
    name: str
    business_type: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    role: str
