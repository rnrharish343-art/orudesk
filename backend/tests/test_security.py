from datetime import datetime, timedelta, timezone
import logging
import time
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from jwt import PyJWKClient, PyJWKClientConnectionError, PyJWKClientError

from app import security
from app.config import Settings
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
    key_id: str = "test-key",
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

    return jwt.encode(claims, private_key, algorithm="EdDSA", headers={"kid": key_id})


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


def jwks_payload(*keys):
    return {
        "keys": [
            {
                **jwt.algorithms.OKPAlgorithm.to_jwk(key.public_key(), as_dict=True),
                "kid": key_id,
                "use": "sig",
                "alg": "EdDSA",
            }
            for key_id, key in keys
        ]
    }


def set_mock_jwks_response(monkeypatch, response):
    monkeypatch.setattr(
        security.settings,
        "NEON_AUTH_BASE_URL",
        "https://auth.example.test",
    )
    security.get_jwks_client.cache_clear()
    monkeypatch.setattr(PyJWKClient, "fetch_data", lambda self: response())
    return security.get_jwks_client()[0]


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


def test_jwks_client_uses_five_minute_set_cache_without_key_cache(monkeypatch):
    client = set_mock_jwks_response(monkeypatch, lambda: {"keys": []})

    assert security.JWKS_CACHE_LIFESPAN_SECONDS == 300
    assert client.jwk_set_cache is not None
    assert client.jwk_set_cache.lifespan == 300
    assert client.cooldown_duration == 30
    assert not hasattr(client.get_signing_key, "cache_info")


def test_jwt_verification_accepts_rotated_key_from_refreshed_jwks(
    monkeypatch, signing_keys, auth_app
):
    first_key, second_key = signing_keys
    current_jwks = {"value": jwks_payload(("first-key", first_key))}
    fetches = []

    def fetch_response():
        fetches.append(True)
        return current_jwks["value"]

    client = set_mock_jwks_response(monkeypatch, fetch_response)
    first_token = make_token(first_key, key_id="first-key")
    second_token = make_token(second_key, key_id="second-key")

    first_response = TestClient(auth_app).get(
        "/protected", headers={"Authorization": f"Bearer {first_token}"}
    )
    # Model a rotation after PyJWT's normal unknown-key refresh cooldown.
    client._last_successful_fetch = time.monotonic() - 31
    current_jwks["value"] = jwks_payload(
        ("first-key", first_key), ("second-key", second_key)
    )
    second_response = TestClient(auth_app).get(
        "/protected", headers={"Authorization": f"Bearer {second_token}"}
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert len(fetches) == 2
    assert client.cooldown_duration == 30


def test_removed_signing_key_is_rejected_after_jwks_cache_refresh(
    monkeypatch, signing_keys, auth_app
):
    revoked_key, replacement_key = signing_keys
    current_jwks = {"value": jwks_payload(("revoked-key", revoked_key))}
    fetches = []

    def fetch_response():
        fetches.append(True)
        return current_jwks["value"]

    client = set_mock_jwks_response(monkeypatch, fetch_response)
    revoked_token = make_token(revoked_key, key_id="revoked-key")
    accepted = TestClient(auth_app).get(
        "/protected", headers={"Authorization": f"Bearer {revoked_token}"}
    )
    assert accepted.status_code == 200

    current_jwks["value"] = jwks_payload(("replacement-key", replacement_key))
    # Simulate the configured five-minute set cache reaching its expiry.
    assert client.jwk_set_cache is not None
    assert client.jwk_set_cache.jwk_set_with_timestamp is not None
    client.jwk_set_cache.jwk_set_with_timestamp.timestamp -= 301
    revoked_response = TestClient(auth_app).get(
        "/protected", headers={"Authorization": f"Bearer {revoked_token}"}
    )

    assert revoked_response.status_code == 401
    assert len(fetches) >= 2
    with pytest.raises(PyJWKClientError):
        client.get_signing_key("revoked-key")


def test_missing_neon_auth_configuration_returns_service_unavailable(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    private_key, _ = signing_keys
    monkeypatch.setattr(security.settings, "NEON_AUTH_BASE_URL", None)
    security.get_jwks_client.cache_clear()
    token = make_token(private_key)

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication is not configured"
    assert "category=auth_not_configured" in caplog.text
    assert "status=503" in caplog.text
    assert token not in caplog.text


def _make_raw_token_without_claim(
    private_key: Ed25519PrivateKey,
    missing_claim: str,
) -> str:
    claims = {
        "sub": str(USER_ID),
        "iss": ISSUER,
        "aud": ISSUER,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    claims.pop(missing_claim)
    return jwt.encode(claims, private_key, algorithm="EdDSA", headers={"kid": "test-key"})


def _assert_no_sensitive_log_data(
    log_text: str,
    *,
    token: str | None = None,
    forbidden_values: tuple[str, ...] = (),
) -> None:
    lowered = log_text.lower()
    assert "bearer " not in lowered
    assert "authorization" not in lowered
    assert str(USER_ID) not in log_text
    assert ISSUER not in log_text
    if token:
        assert token not in log_text
        for segment in token.split("."):
            if len(segment) >= 12:
                assert segment not in log_text
    for value in forbidden_values:
        assert value not in log_text


def test_valid_jwt_emits_no_failure_diagnostic_logs(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    token = make_token(private_key)

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 200
    assert response.json() == {"user_id": str(USER_ID)}
    assert caplog.records == []


@pytest.mark.parametrize(
    ("token_factory", "expected_category", "expected_detail", "forbidden"),
    [
        (
            lambda key: "not-a-jwt",
            "malformed_jwt",
            "Invalid or expired bearer token",
            ("not-a-jwt",),
        ),
        (
            lambda key: jwt.encode(
                {
                    "sub": str(USER_ID),
                    "iss": ISSUER,
                    "aud": ISSUER,
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
                },
                "a-very-long-symmetric-secret-key-32b",
                algorithm="HS256",
                headers={"kid": "hs-kid"},
            ),
            "unsupported_algorithm",
            "Invalid or expired bearer token",
            ("hs-kid", "a-very-long-symmetric-secret-key-32b"),
        ),
        (
            lambda key: jwt.encode(
                {
                    "sub": str(USER_ID),
                    "iss": ISSUER,
                    "aud": ISSUER,
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
                },
                None,
                algorithm="none",
            ),
            "unsupported_algorithm",
            "Invalid or expired bearer token",
            (),
        ),
        (
            lambda key: make_token(Ed25519PrivateKey.generate()),
            "signature_verification_failed",
            "Invalid or expired bearer token",
            ("test-key",),
        ),
        (
            lambda key: make_token(
                key,
                issuer="https://wrong-issuer.example.test",
            ),
            "invalid_issuer",
            "Invalid or expired bearer token",
            ("https://wrong-issuer.example.test",),
        ),
        (
            lambda key: make_token(
                key,
                audience="https://wrong-audience.example.test",
            ),
            "invalid_audience",
            "Invalid or expired bearer token",
            ("https://wrong-audience.example.test",),
        ),
        (
            lambda key: make_token(
                key,
                expires_at=datetime.now(timezone.utc) - timedelta(minutes=2),
            ),
            "expired_token",
            "Invalid or expired bearer token",
            (),
        ),
        (
            lambda key: make_token(
                key,
                not_before=datetime.now(timezone.utc) + timedelta(minutes=5),
            ),
            "invalid_not_before",
            "Invalid or expired bearer token",
            (),
        ),
        (
            lambda key: _make_raw_token_without_claim(key, "sub"),
            "missing_required_claims",
            "Invalid or expired bearer token",
            (),
        ),
        (
            lambda key: _make_raw_token_without_claim(key, "exp"),
            "missing_required_claims",
            "Invalid or expired bearer token",
            (),
        ),
        (
            lambda key: _make_raw_token_without_claim(key, "iss"),
            "missing_required_claims",
            "Invalid or expired bearer token",
            (),
        ),
        (
            lambda key: _make_raw_token_without_claim(key, "aud"),
            "missing_required_claims",
            "Invalid or expired bearer token",
            (),
        ),
        (
            lambda key: make_token(key, subject="not-a-uuid-value"),
            "invalid_subject_uuid",
            "Invalid bearer token subject",
            ("not-a-uuid-value",),
        ),
        (
            lambda key: jwt.encode(
                {
                    "sub": 987654321,
                    "iss": ISSUER,
                    "aud": ISSUER,
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
                },
                key,
                algorithm="EdDSA",
                headers={"kid": "test-key"},
            ),
            "invalid_subject_uuid",
            "Invalid or expired bearer token",
            ("987654321",),
        ),
    ],
)
def test_jwt_failure_categories_log_safely_with_generic_401(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
    token_factory,
    expected_category,
    expected_detail,
    forbidden,
):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    token = token_factory(private_key)
    request_id = "req-diag-123"

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Request-ID": request_id,
            },
        )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": expected_detail}
    assert expected_category not in response.json()["detail"]

    assert f"category={expected_category}" in caplog.text
    assert "status=401" in caplog.text
    assert f"request_id={request_id}" in caplog.text
    assert f"detail={security.AUTH_FAILURE_MESSAGES[expected_category]}" in caplog.text
    _assert_no_sensitive_log_data(caplog.text, token=token, forbidden_values=forbidden)


def test_missing_or_unknown_signing_key_is_classified_and_logged_safely(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    private_key, _ = signing_keys

    class UnknownKeyJwksClient:
        def get_signing_key_from_jwt(self, token):
            raise PyJWKClientError('Unable to find a signing key that matches: "secret-kid"')

    monkeypatch.setattr(
        security,
        "get_jwks_client",
        lambda: (UnknownKeyJwksClient(), ISSUER),
    )
    token = make_token(private_key, key_id="secret-kid")

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired bearer token"}
    assert "category=missing_or_unknown_signing_key" in caplog.text
    assert "status=401" in caplog.text
    _assert_no_sensitive_log_data(
        caplog.text,
        token=token,
        forbidden_values=("secret-kid",),
    )


def test_decode_invalid_algorithm_error_is_classified_as_unsupported_algorithm(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    monkeypatch.setattr(
        security.jwt,
        "decode",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            jwt.InvalidAlgorithmError("bad alg")
        ),
    )
    token = make_token(private_key)

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired bearer token"}
    assert "category=unsupported_algorithm" in caplog.text
    assert "bad alg" not in caplog.text
    _assert_no_sensitive_log_data(caplog.text, token=token)


def test_jwks_unavailable_logs_safely_and_returns_503(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    private_key, _ = signing_keys

    class UnavailableJwksClient:
        def get_signing_key_from_jwt(self, token):
            raise PyJWKClientConnectionError(f"failed reaching {ISSUER}/jwks")

    monkeypatch.setattr(
        security,
        "get_jwks_client",
        lambda: (UnavailableJwksClient(), ISSUER),
    )
    token = make_token(private_key)

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication service is unavailable"}
    assert "category=jwks_unavailable" in caplog.text
    assert "status=503" in caplog.text
    _assert_no_sensitive_log_data(caplog.text, token=token)


def test_malformed_payload_with_valid_eddsa_header_logs_malformed_jwt(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    import base64

    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    header_b64 = (
        base64.urlsafe_b64encode(b'{"alg":"EdDSA","typ":"JWT","kid":"test-key"}')
        .rstrip(b"=")
        .decode("ascii")
    )
    payload_b64 = (
        base64.urlsafe_b64encode(b"not-valid-json")
        .rstrip(b"=")
        .decode("ascii")
    )
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig_b64 = (
        base64.urlsafe_b64encode(private_key.sign(signing_input))
        .rstrip(b"=")
        .decode("ascii")
    )
    bad_token = f"{header_b64}.{payload_b64}.{sig_b64}"

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {bad_token}"},
        )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired bearer token"}
    assert "category=malformed_jwt" in caplog.text
    _assert_no_sensitive_log_data(caplog.text, token=bad_token)


def test_unsafe_correlation_id_is_not_logged(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    token = make_token(private_key, expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Correlation-ID": "bad value with spaces or " + ("a" * 80),
            },
        )

    assert response.status_code == 401
    assert "category=expired_token" in caplog.text
    assert "request_id=" not in caplog.text
    assert "bad value" not in caplog.text
    _assert_no_sensitive_log_data(caplog.text, token=token)


def _diagnostic_token(private_key, *, claims=None):
    payload = {
        "sub": str(USER_ID),
        "iss": ISSUER,
        "aud": ISSUER,
        "iat": datetime(2030, 1, 1, 0, 0, 7, tzinfo=timezone.utc),
        "nbf": datetime(2030, 1, 1, 0, 0, 20, tzinfo=timezone.utc),
        "exp": datetime(2030, 1, 1, 0, 5, 0, tzinfo=timezone.utc),
        "email": "private-user@example.test",
    }
    if claims is not None:
        payload.update(claims)
    return jwt.encode(
        payload,
        private_key,
        algorithm="EdDSA",
        headers={"kid": "diagnostic-key"},
    )


def _force_immature_signature_on_verified_decode(monkeypatch):
    real_decode = jwt.decode

    def decode_with_immature_signature(token, *args, **kwargs):
        options = kwargs.get("options", {})
        if options.get("verify_signature") is False:
            return real_decode(token, *args, **kwargs)
        raise jwt.ImmatureSignatureError("synthetic future nbf")

    monkeypatch.setattr(security.jwt, "decode", decode_with_immature_signature)


def _freeze_security_clock(monkeypatch):
    fixed_time = datetime(2030, 1, 1, 0, 0, 10, tzinfo=timezone.utc)
    real_datetime = datetime

    class FrozenDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_time if tz is not None else fixed_time.replace(tzinfo=None)

    monkeypatch.setattr(security, "datetime", FrozenDateTime)
    return fixed_time


def test_nbf_diagnostics_are_disabled_by_default(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("JWT_NBF_DIAGNOSTICS_ENABLED", raising=False)

    configured = Settings(DATABASE_URL="sqlite+pysqlite:///:memory:", _env_file=None)

    assert configured.APP_ENV == "production"
    assert configured.JWT_NBF_DIAGNOSTICS_ENABLED is False


def test_nbf_diagnostics_can_be_enabled_only_in_development():
    configured = Settings(
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        APP_ENV="development",
        JWT_NBF_DIAGNOSTICS_ENABLED=True,
        _env_file=None,
    )

    assert configured.JWT_NBF_DIAGNOSTICS_ENABLED is True


@pytest.mark.parametrize("app_env", ["test", "production"])
def test_nbf_diagnostics_are_rejected_outside_development(app_env):
    with pytest.raises(ValueError, match="only be enabled in development"):
        Settings(
            DATABASE_URL="sqlite+pysqlite:///:memory:",
            APP_ENV=app_env,
            JWT_NBF_DIAGNOSTICS_ENABLED=True,
            _env_file=None,
        )


def test_nbf_diagnostic_logs_controlled_utc_timestamps_and_delta(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    monkeypatch.setattr(security.settings, "APP_ENV", "development")
    monkeypatch.setattr(security.settings, "JWT_NBF_DIAGNOSTICS_ENABLED", True)
    fixed_time = _freeze_security_clock(monkeypatch)
    _force_immature_signature_on_verified_decode(monkeypatch)
    token = _diagnostic_token(private_key)
    request_id = "nbf-diag-123"

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Request-ID": request_id,
            },
        )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired bearer token"}
    assert "unverified_token_claims=true" in caplog.text
    assert f"request_id={request_id}" in caplog.text
    assert "backend_utc=2030-01-01T00:00:10Z" in caplog.text
    assert "iat_utc=2030-01-01T00:00:07Z" in caplog.text
    assert "nbf_utc=2030-01-01T00:00:20Z" in caplog.text
    assert "exp_utc=2030-01-01T00:05:00Z" in caplog.text
    assert "nbf_minus_backend_seconds=10.000" in caplog.text
    assert "backend_minus_iat_seconds=3.000" in caplog.text
    assert fixed_time.isoformat() not in caplog.text
    _assert_no_sensitive_log_data(
        caplog.text,
        token=token,
        forbidden_values=("private-user@example.test", "diagnostic-key"),
    )


@pytest.mark.parametrize("missing_claim", ["iat", "exp"])
def test_nbf_diagnostic_handles_missing_timestamp_claims_safely(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
    missing_claim,
):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    monkeypatch.setattr(security.settings, "APP_ENV", "development")
    monkeypatch.setattr(security.settings, "JWT_NBF_DIAGNOSTICS_ENABLED", True)
    _freeze_security_clock(monkeypatch)
    _force_immature_signature_on_verified_decode(monkeypatch)
    token = _diagnostic_token(private_key, claims={missing_claim: None})

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired bearer token"}
    assert "unverified_token_claims=true" in caplog.text
    assert "timestamp_data=unavailable" in caplog.text
    _assert_no_sensitive_log_data(caplog.text, token=token)


@pytest.mark.parametrize(
    ("claim_name", "claim_value"),
    [
        ("nbf", None),
        ("nbf", "2030-01-01T00:00:20Z"),
        ("iat", float("nan")),
        ("exp", float("inf")),
        ("exp", 1e300),
    ],
)
def test_nbf_diagnostic_handles_invalid_timestamp_values_safely(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
    claim_name,
    claim_value,
):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    monkeypatch.setattr(security.settings, "APP_ENV", "development")
    monkeypatch.setattr(security.settings, "JWT_NBF_DIAGNOSTICS_ENABLED", True)
    _freeze_security_clock(monkeypatch)
    _force_immature_signature_on_verified_decode(monkeypatch)
    token = _diagnostic_token(private_key, claims={claim_name: claim_value})

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 401
    assert "timestamp_data=unavailable" in caplog.text
    _assert_no_sensitive_log_data(caplog.text, token=token)


def test_nbf_diagnostic_handles_malformed_payload_safely(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    import base64

    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    monkeypatch.setattr(security.settings, "APP_ENV", "development")
    monkeypatch.setattr(security.settings, "JWT_NBF_DIAGNOSTICS_ENABLED", True)
    _freeze_security_clock(monkeypatch)
    _force_immature_signature_on_verified_decode(monkeypatch)
    header = base64.urlsafe_b64encode(
        b'{"alg":"EdDSA","typ":"JWT","kid":"diagnostic-key"}'
    ).rstrip(b"=").decode("ascii")
    payload = base64.urlsafe_b64encode(b"not-json").rstrip(b"=").decode("ascii")
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = base64.urlsafe_b64encode(private_key.sign(signing_input))
    token = f"{header}.{payload}.{signature.rstrip(b'=').decode('ascii')}"

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired bearer token"}
    assert "timestamp_data=unavailable" in caplog.text
    _assert_no_sensitive_log_data(caplog.text, token=token)


def test_future_nbf_rejection_is_unchanged_when_diagnostics_are_disabled(
    monkeypatch,
    signing_keys,
    auth_app,
    caplog,
):
    private_key, _ = signing_keys
    set_jwks_client(monkeypatch, private_key.public_key())
    monkeypatch.setattr(security.settings, "APP_ENV", "production")
    monkeypatch.setattr(security.settings, "JWT_NBF_DIAGNOSTICS_ENABLED", False)
    token = make_token(
        private_key,
        not_before=datetime.now(timezone.utc) + timedelta(minutes=5),
    )

    with caplog.at_level(logging.WARNING, logger="app.security"):
        response = TestClient(auth_app).get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Invalid or expired bearer token"}
    assert "category=invalid_not_before" in caplog.text
    assert "JWT nbf diagnostic" not in caplog.text
    _assert_no_sensitive_log_data(caplog.text, token=token)
