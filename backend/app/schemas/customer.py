import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


_EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
    r"(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
)


def _strip_required_name(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("name must not be empty")
    return value


def _strip_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _validate_email(value: str | None) -> str | None:
    value = _strip_optional_text(value)
    if value is not None and (
        len(value) > 255
        or len(value.partition("@")[0]) > 64
        or _EMAIL_PATTERN.fullmatch(value) is None
    ):
        raise ValueError("must be a valid email address")
    return value


class CustomerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        min_length=1,
        max_length=255,
        description="Customer's full name.",
    )
    phone: str | None = Field(
        default=None,
        max_length=50,
        description="Optional customer phone number.",
    )
    email: str | None = Field(
        default=None,
        max_length=255,
        description="Optional customer email address.",
    )

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if isinstance(value, str):
            return _strip_required_name(value)
        return value

    @field_validator("phone", "email", mode="before")
    @classmethod
    def strip_optional_fields(cls, value: object) -> object:
        if isinstance(value, str):
            return _strip_optional_text(value)
        return value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        return _validate_email(value)


class CustomerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Replacement customer name.",
    )
    phone: str | None = Field(
        default=None,
        max_length=50,
        description="Replacement phone number, or null to clear it.",
    )
    email: str | None = Field(
        default=None,
        max_length=255,
        description="Replacement email address, or null to clear it.",
    )

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        if value is None:
            raise ValueError("name cannot be null")
        if isinstance(value, str):
            return _strip_required_name(value)
        return value

    @field_validator("phone", "email", mode="before")
    @classmethod
    def strip_optional_fields(cls, value: object) -> object:
        if isinstance(value, str):
            return _strip_optional_text(value)
        return value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str | None) -> str | None:
        return _validate_email(value)

    @model_validator(mode="after")
    def require_update_fields(self) -> "CustomerUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one customer field must be provided")
        return self


class CustomerResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    business_id: UUID
    name: str
    phone: str | None
    email: str | None
    created_at: datetime
    updated_at: datetime
