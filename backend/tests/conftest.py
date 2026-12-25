import os

import pytest

from postgresql_test_support import validate_test_postgres_url


os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["CORS_ORIGINS"] = (
    '["http://localhost:5173","http://127.0.0.1:5173"]'
)


def pytest_addoption(parser):
    parser.addoption(
        "--run-postgresql",
        action="store_true",
        default=False,
        help="run explicitly selected PostgreSQL integration tests",
    )


def pytest_collection_modifyitems(config, items):
    run_postgresql = config.getoption("--run-postgresql")
    if run_postgresql:
        try:
            validate_test_postgres_url(os.environ.get("ORUDESK_TEST_POSTGRES_URL"))
        except ValueError as error:
            raise pytest.UsageError(str(error)) from None
        return

    skip_postgresql = pytest.mark.skip(
        reason="use --run-postgresql to enable PostgreSQL integration tests"
    )
    for item in items:
        if item.get_closest_marker("postgresql") is not None:
            item.add_marker(skip_postgresql)
