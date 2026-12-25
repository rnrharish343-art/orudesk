"""Safety checks shared by opt-in PostgreSQL integration test fixtures."""

from sqlalchemy.engine import URL, make_url


TEST_POSTGRES_URL_ENV = "ORUDESK_TEST_POSTGRES_URL"
TEST_DATABASE_NAME = "orudesk_test"
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def validate_test_postgres_url(raw_url: str | None) -> URL:
    """Validate the explicitly supplied URL without exposing credentials."""
    if not raw_url:
        raise ValueError(
            f"{TEST_POSTGRES_URL_ENV} is required when PostgreSQL tests are enabled"
        )

    try:
        url = make_url(raw_url)
    except Exception:
        raise ValueError(f"{TEST_POSTGRES_URL_ENV} is not a valid database URL") from None

    if url.get_backend_name() != "postgresql":
        raise ValueError(f"{TEST_POSTGRES_URL_ENV} must use PostgreSQL")
    if url.drivername not in {"postgresql+psycopg", "postgresql"}:
        raise ValueError(
            f"{TEST_POSTGRES_URL_ENV} must use the installed synchronous psycopg driver"
        )
    if url.query:
        raise ValueError(f"{TEST_POSTGRES_URL_ENV} must not contain URL query options")

    host = (url.host or "").casefold()
    if host not in _LOCAL_HOSTS:
        raise ValueError(f"{TEST_POSTGRES_URL_ENV} must use a local database host")

    database = (url.database or "").casefold()
    if database != TEST_DATABASE_NAME:
        raise ValueError(
            f"{TEST_POSTGRES_URL_ENV} must target the dedicated {TEST_DATABASE_NAME} database"
        )

    return url


def validate_postgres_test_environment() -> URL:
    """Read only the test-specific variable; never consult production settings."""
    import os

    return validate_test_postgres_url(os.environ.get(TEST_POSTGRES_URL_ENV))
