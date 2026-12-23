import pytest
from fastapi.testclient import TestClient

from app import main, security


def test_startup_validates_configured_neon_auth_url_without_fetching_jwks(
    monkeypatch,
):
    monkeypatch.setattr(
        main.settings,
        "NEON_AUTH_BASE_URL",
        "https://ep-example.neonauth.us-east-2.aws.neon.tech/neondb/auth",
    )

    def fail_if_jwks_is_requested():
        raise AssertionError("Startup must not create or access a JWKS client")

    monkeypatch.setattr(security, "get_jwks_client", fail_if_jwks_is_requested)

    with TestClient(main.app) as client:
        assert client.get("/health").json() == {"status": "healthy"}


def test_startup_rejects_invalid_configured_neon_auth_url(monkeypatch):
    monkeypatch.setattr(
        main.settings,
        "NEON_AUTH_BASE_URL",
        "http://auth.example.test",
    )

    with pytest.raises(security.NeonAuthConfigurationError):
        with TestClient(main.app):
            pass


def test_startup_allows_missing_neon_auth_url_and_keeps_public_responses(
    monkeypatch,
):
    monkeypatch.setattr(main.settings, "NEON_AUTH_BASE_URL", None)

    with TestClient(main.app) as client:
        assert client.get("/").json() == {
            "message": "Welcome to OruDesk",
            "status": "running",
        }
        assert client.get("/health").json() == {"status": "healthy"}
