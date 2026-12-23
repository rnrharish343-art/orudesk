from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from jwt import PyJWKClientConnectionError

from app import security
from app.main import app as main_app
from app.security import CurrentUser, get_current_user


ISSUER = "https://auth.example.test"
USER_ID = uuid4()


class FakeSigningKey:
    def __init__(self, key):
        self.key = key


class FakeJwksClient:
    def __init__(self, public_key):
        self.public_key = public_key

    def get_signing_key_from_jwt(self, token):
        return FakeSigningKey(self.public_key)


def make_token(
    private_key: Ed25519PrivateKey,
    *,
    subject: str | None = str(USER_ID),
    issuer: str = ISSUER,
    audience: str = ISSUER,
    expires_at: datetime | None = None,
    not_before: datetime | None = None,
) -> str:
    claims = {
        "iss": issuer,
        "aud": audience,
        "exp": expires_at or datetime.now(timezone.utc) + timedelta(minutes=5),
        "iat": datetime.now(timezone.utc),
    }
    if subject is not None:
        claims["sub"] = subject
    if not_before is not None:
        claims["nbf"] = not_before

    return jwt.encode(claims, private_key, algorithm="EdDSA", headers={"kid": "test-key"})


@pytest.fixture
def signing_keys():
    return Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()


@pytest.fixture
def auth_app():
    app = FastAPI()

    @app.get("/protected")
    def protected(current_user: CurrentUser = Depends(get_current_user)):
        return {"user_id": str(current_user.user_id)}

    return app


def set_jwks_client(monkeypatch, public_key):
    monkeypatch.setattr(
        security,
        "get_jwks_client",
        lambda: (FakeJwksClient(public_key), ISSUER),
    )


def test_neon_auth_urls_are_derived_from_configured_base_url():
    jwks_url, issuer = security.get_neon_auth_urls(
        "https://ep-example.neonauth.us-east-2.aws.neon.tech/neondb/auth"
    )

    assert jwks_url == (
        "https://ep-example.neonauth.us-east-2.aws.neon.tech/"
        "neondb/auth/.well-known/jwks.json"
    )
    assert issuer == "https://ep-example.neonauth.us-east-2.aws.neon.tech"


def test_neon_auth_url_must_be_https():
    with pytest.raises(security.NeonAuthConfigurationError):
        security.get_neon_auth_urls("http://auth.example.test")


def test_valid_jwt_extracts_verified_subject(monkeypatch, signing_keys, auth_app):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    token = make_token(private_key)

    response = TestClient(auth_app).get(
        "/protected",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"user_id": str(USER_ID)}


def test_invalid_signature_is_unauthorized(monkeypatch, signing_keys, auth_app):
    _, trusted_key = signing_keys
    untrusted_key = Ed25519PrivateKey.generate()
    set_jwks_client(monkeypatch, trusted_key.public_key())
    token = make_token(untrusted_key)

    response = TestClient(auth_app).get(
        "/protected",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "token_options",
    [
        {"expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)},
        {"issuer": "https://wrong-issuer.example.test"},
        {"audience": "https://wrong-audience.example.test"},
        {"subject": None},
        {"subject": "not-a-uuid"},
        {"not_before": datetime.now(timezone.utc) + timedelta(minutes=5)},
    ],
)
def test_invalid_claims_are_unauthorized(
    monkeypatch,
    signing_keys,
    auth_app,
    token_options,
):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    token = make_token(private_key, **token_options)

    response = TestClient(auth_app).get(
        "/protected",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_missing_bearer_token_is_unauthorized(auth_app):
    response = TestClient(auth_app).get("/protected")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("path", ["/", "/health"])
def test_existing_public_endpoints_remain_public(path):
    response = TestClient(main_app).get(path)

    assert response.status_code == 200


def test_jwks_service_failure_returns_service_unavailable(
    monkeypatch,
    signing_keys,
    auth_app,
):
    private_key, _ = signing_keys

    class UnavailableJwksClient:
        def get_signing_key_from_jwt(self, token):
            raise PyJWKClientConnectionError("unavailable")

    monkeypatch.setattr(
        security,
        "get_jwks_client",
        lambda: (UnavailableJwksClient(), ISSUER),
    )
    token = make_token(private_key)

    response = TestClient(auth_app).get(
        "/protected",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 503


def test_missing_neon_auth_configuration_returns_service_unavailable(
    monkeypatch,
    signing_keys,
    auth_app,
):
    private_key, _ = signing_keys
    monkeypatch.setattr(security.settings, "NEON_AUTH_BASE_URL", None)
    security.get_jwks_client.cache_clear()
    token = make_token(private_key)

    response = TestClient(auth_app).get(
        "/protected",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication is not configured"
