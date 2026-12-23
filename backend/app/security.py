from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient, PyJWKClientConnectionError, PyJWKClientError

from app.config import settings


ALLOWED_JWT_ALGORITHMS = ("EdDSA",)
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    user_id: UUID


class InvalidAuthToken(Exception):
    pass


class NeonAuthUnavailable(Exception):
    pass


class NeonAuthConfigurationError(Exception):
    pass


def get_neon_auth_urls(base_url: str | None) -> tuple[str, str]:
    if not base_url:
        raise NeonAuthConfigurationError("NEON_AUTH_BASE_URL is not configured")

    try:
        parsed_url = urlsplit(base_url)
        hostname = parsed_url.hostname
        parsed_port = parsed_url.port
    except ValueError as error:
        raise NeonAuthConfigurationError(
            "NEON_AUTH_BASE_URL is invalid"
        ) from error

    if (
        parsed_url.scheme != "https"
        or not hostname
        or parsed_url.username is not None
        or parsed_url.password is not None
        or parsed_url.query
        or parsed_url.fragment
        or (parsed_port is not None and not 1 <= parsed_port <= 65535)
    ):
        raise NeonAuthConfigurationError("NEON_AUTH_BASE_URL is invalid")

    issuer = f"{parsed_url.scheme}://{parsed_url.netloc}"
    jwks_url = f"{base_url.rstrip('/')}/.well-known/jwks.json"
    return jwks_url, issuer


@lru_cache(maxsize=1)
def get_jwks_client() -> tuple[PyJWKClient, str]:
    try:
        jwks_url, issuer = get_neon_auth_urls(settings.NEON_AUTH_BASE_URL)
    except NeonAuthConfigurationError:
        raise

    return PyJWKClient(jwks_url, cache_keys=True, timeout=5), issuer


def verify_neon_auth_token(token: str) -> dict[str, Any]:
    jwks_client, issuer = get_jwks_client()

    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
    except PyJWKClientConnectionError as error:
        raise NeonAuthUnavailable from error
    except (jwt.PyJWTError, PyJWKClientError) as error:
        raise InvalidAuthToken from error

    try:
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=ALLOWED_JWT_ALGORITHMS,
            issuer=issuer,
            audience=issuer,
            options={
                "require": ["sub", "exp", "iss", "aud"],
                "verify_exp": True,
                "verify_nbf": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except jwt.PyJWTError as error:
        raise InvalidAuthToken from error


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> CurrentUser:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        claims = verify_neon_auth_token(credentials.credentials)
    except InvalidAuthToken as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except NeonAuthUnavailable as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is unavailable",
        ) from error
    except NeonAuthConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured",
        ) from error

    subject = claims.get("sub")
    if not isinstance(subject, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token subject",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = UUID(subject)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token subject",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error

    return CurrentUser(user_id=user_id)
