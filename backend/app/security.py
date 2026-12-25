from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
import logging
import math
import re
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient, PyJWKClientConnectionError, PyJWKClientError
from jwt.exceptions import InvalidSubjectError

from app.config import settings


logger = logging.getLogger(__name__)

ALLOWED_JWT_ALGORITHMS = ("EdDSA",)
# Removed signing keys can remain in the cached JWKS set for at most five minutes.
JWKS_CACHE_LIFESPAN_SECONDS = 300
# Keep PyJWT's normal cooldown between forced refreshes for unknown key IDs.
JWKS_UNKNOWN_KEY_REFRESH_COOLDOWN_SECONDS = 30
# Restrict correlation IDs to short safe tokens to prevent log injection.
CORRELATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
bearer_scheme = HTTPBearer(auto_error=False)

AUTH_FAILURE_MESSAGES: dict[str, str] = {
    "malformed_jwt": "JWT is malformed.",
    "missing_or_unknown_signing_key": "Signing key matching the token key ID was not found.",
    "signature_verification_failed": "JWT signature verification failed.",
    "unsupported_algorithm": "JWT uses an unsupported signing algorithm.",
    "invalid_issuer": "JWT issuer validation failed.",
    "invalid_audience": "JWT audience validation failed.",
    "expired_token": "JWT has expired.",
    "invalid_not_before": "JWT is not valid yet.",
    "missing_required_claims": "JWT is missing one or more required claims.",
    "invalid_subject_uuid": "JWT subject claim is not a valid UUID.",
    "jwks_unavailable": "JWKS signing key endpoint could not be reached.",
    "auth_not_configured": "Authentication service is not configured.",
}


@dataclass(frozen=True)
class CurrentUser:
    user_id: UUID


class InvalidAuthToken(Exception):
    def __init__(
        self,
        category: str = "malformed_jwt",
        *,
        verification_time: datetime | None = None,
    ) -> None:
        self.category = (
            category if category in AUTH_FAILURE_MESSAGES else "malformed_jwt"
        )
        self.verification_time = verification_time
        super().__init__(AUTH_FAILURE_MESSAGES[self.category])


class NeonAuthUnavailable(Exception):
    category = "jwks_unavailable"


class NeonAuthConfigurationError(Exception):
    category = "auth_not_configured"


def _extract_correlation_id(request: Request | None) -> str | None:
    if request is None:
        return None
    raw_value = (
        request.headers.get("x-request-id")
        or request.headers.get("x-correlation-id")
    )
    if not raw_value:
        return None
    candidate = raw_value.strip()
    if not CORRELATION_ID_PATTERN.fullmatch(candidate):
        return None
    return candidate


def _log_auth_failure(
    category: str,
    status_code: int,
    request: Request | None = None,
) -> None:
    safe_category = (
        category if category in AUTH_FAILURE_MESSAGES else "malformed_jwt"
    )
    message = AUTH_FAILURE_MESSAGES[safe_category]
    correlation_id = _extract_correlation_id(request)
    if correlation_id is not None:
        logger.warning(
            "JWT validation failed category=%s status=%d request_id=%s detail=%s",
            safe_category,
            status_code,
            correlation_id,
            message,
        )
    else:
        logger.warning(
            "JWT validation failed category=%s status=%d detail=%s",
            safe_category,
            status_code,
            message,
        )


def _utc_iso8601(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _numeric_claim_datetime(value: Any) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        if not math.isfinite(value):
            return None
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _log_unverified_nbf_timestamps(
    token: str,
    verification_time: datetime,
    request: Request | None,
) -> None:
    """Log timestamp-only diagnostics; these decoded claims are never trusted."""
    correlation_id = _extract_correlation_id(request) or "none"
    try:
        claims = jwt.decode(
            token,
            options={
                "verify_signature": False,
                "verify_exp": False,
                "verify_nbf": False,
                "verify_iat": False,
                "verify_aud": False,
                "verify_iss": False,
            },
        )
        if not isinstance(claims, dict):
            raise ValueError("JWT payload is not an object")
        iat = _numeric_claim_datetime(claims.get("iat"))
        nbf = _numeric_claim_datetime(claims.get("nbf"))
        exp = _numeric_claim_datetime(claims.get("exp"))
        if iat is None or nbf is None or exp is None:
            raise ValueError("one or more timestamps are unavailable")
    except Exception:
        logger.warning(
            "JWT nbf diagnostic unverified_token_claims=true request_id=%s "
            "backend_utc=%s timestamp_data=unavailable",
            correlation_id,
            _utc_iso8601(verification_time),
        )
        return

    logger.warning(
        "JWT nbf diagnostic unverified_token_claims=true request_id=%s "
        "backend_utc=%s iat_utc=%s nbf_utc=%s exp_utc=%s "
        "nbf_minus_backend_seconds=%.3f backend_minus_iat_seconds=%.3f",
        correlation_id,
        _utc_iso8601(verification_time),
        _utc_iso8601(iat),
        _utc_iso8601(nbf),
        _utc_iso8601(exp),
        nbf.timestamp() - verification_time.timestamp(),
        verification_time.timestamp() - iat.timestamp(),
    )


def classify_jwt_error(error: jwt.PyJWTError) -> str:
    if isinstance(error, jwt.InvalidSignatureError):
        return "signature_verification_failed"
    if isinstance(error, jwt.InvalidAlgorithmError):
        return "unsupported_algorithm"
    if isinstance(error, jwt.ExpiredSignatureError):
        return "expired_token"
    if isinstance(error, jwt.ImmatureSignatureError):
        return "invalid_not_before"
    if isinstance(error, jwt.InvalidIssuerError):
        return "invalid_issuer"
    if isinstance(error, jwt.InvalidAudienceError):
        return "invalid_audience"
    if isinstance(error, jwt.MissingRequiredClaimError):
        return "missing_required_claims"
    if isinstance(error, InvalidSubjectError):
        return "invalid_subject_uuid"
    if isinstance(error, PyJWKClientError):
        return "missing_or_unknown_signing_key"
    if isinstance(error, jwt.DecodeError):
        return "malformed_jwt"
    return "malformed_jwt"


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

    return (
        PyJWKClient(
            jwks_url,
            cache_keys=False,
            cache_jwk_set=True,
            lifespan=JWKS_CACHE_LIFESPAN_SECONDS,
            cooldown_duration=JWKS_UNKNOWN_KEY_REFRESH_COOLDOWN_SECONDS,
            timeout=5,
        ),
        issuer,
    )


def verify_neon_auth_token(token: str) -> dict[str, Any]:
    jwks_client, issuer = get_jwks_client()

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as error:
        raise InvalidAuthToken(classify_jwt_error(error)) from error

    algorithm = header.get("alg")
    if not isinstance(algorithm, str) or algorithm not in ALLOWED_JWT_ALGORITHMS:
        raise InvalidAuthToken("unsupported_algorithm")

    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
    except PyJWKClientConnectionError as error:
        raise NeonAuthUnavailable from error
    except (jwt.PyJWTError, PyJWKClientError) as error:
        raise InvalidAuthToken(classify_jwt_error(error)) from error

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
        category = classify_jwt_error(error)
        verification_time = (
            datetime.now(timezone.utc)
            if isinstance(error, jwt.ImmatureSignatureError)
            else None
        )
        raise InvalidAuthToken(
            category,
            verification_time=verification_time,
        ) from error


def get_current_user(
    request: Request,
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
        if (
            error.category == "invalid_not_before"
            and error.verification_time is not None
            and settings.APP_ENV == "development"
            and settings.JWT_NBF_DIAGNOSTICS_ENABLED
        ):
            _log_unverified_nbf_timestamps(
                credentials.credentials,
                error.verification_time,
                request,
            )
        _log_auth_failure(error.category, status.HTTP_401_UNAUTHORIZED, request)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except NeonAuthUnavailable as error:
        _log_auth_failure(
            error.category,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            request,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is unavailable",
        ) from error
    except NeonAuthConfigurationError as error:
        _log_auth_failure(
            error.category,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            request,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured",
        ) from error

    subject = claims.get("sub")
    if not isinstance(subject, str):
        _log_auth_failure(
            "invalid_subject_uuid",
            status.HTTP_401_UNAUTHORIZED,
            request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token subject",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = UUID(subject)
    except ValueError as error:
        _log_auth_failure(
            "invalid_subject_uuid",
            status.HTTP_401_UNAUTHORIZED,
            request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token subject",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error

    return CurrentUser(user_id=user_id)
