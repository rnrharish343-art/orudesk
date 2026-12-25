import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import app


def test_localhost_origin_is_allowed_and_public_routes_work():
    with TestClient(app) as client:
        root_response = client.get(
            "/",
            headers={"Origin": "http://localhost:5173"},
        )
        health_response = client.get(
            "/health",
            headers={"Origin": "http://localhost:5173"},
        )

    assert root_response.status_code == 200
    assert root_response.json() == {
        "message": "Welcome to OruDesk",
        "status": "running",
    }
    assert root_response.headers["access-control-allow-origin"] == (
        "http://localhost:5173"
    )
    assert health_response.status_code == 200
    assert health_response.json() == {"status": "healthy"}
    assert health_response.headers["access-control-allow-origin"] == (
        "http://localhost:5173"
    )


def test_authorization_header_is_allowed_by_preflight():
    with TestClient(app) as client:
        response = client.options(
            "/",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == (
        "http://localhost:5173"
    )
    assert "authorization" in response.headers[
        "access-control-allow-headers"
    ].lower()
    assert response.headers.get("access-control-allow-credentials") != "true"


def test_unconfigured_origin_is_not_allowed():
    with TestClient(app) as client:
        response = client.get(
            "/",
            headers={"Origin": "https://unconfigured.example"},
        )

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_cors_origins_can_be_configured_as_json_environment_list(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", '["https://frontend.example"]')

    configured_settings = Settings(
        DATABASE_URL="postgresql://unused",
        _env_file=None,
    )

    assert configured_settings.CORS_ORIGINS == ["https://frontend.example"]


def test_wildcard_cors_origin_is_rejected():
    with pytest.raises(ValidationError):
        Settings(
            DATABASE_URL="postgresql://unused",
            CORS_ORIGINS=["*"],
            _env_file=None,
        )


def test_development_origins_are_the_default(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    configured_settings = Settings(
        DATABASE_URL="postgresql://unused",
        _env_file=None,
    )

    assert configured_settings.CORS_ORIGINS == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
