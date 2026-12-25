import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from postgresql_test_support import validate_postgres_test_environment


@pytest.fixture(scope="session")
def postgres_engine(pytestconfig):
    if not pytestconfig.getoption("--run-postgresql"):
        pytest.skip("use --run-postgresql to enable PostgreSQL integration tests")

    url = validate_postgres_test_environment()
    engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
    )
    try:
        # Connect only after the explicit opt-in and URL safety checks.
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
    except SQLAlchemyError:
        engine.dispose()
        pytest.fail(
            "Could not connect to the configured local PostgreSQL test database; "
            "credentials are omitted",
            pytrace=False,
        )

    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def postgres_session_factory(postgres_engine):
    return sessionmaker(
        bind=postgres_engine,
        class_=Session,
        autoflush=False,
        expire_on_commit=False,
    )


@pytest.fixture
def postgres_session(postgres_session_factory):
    """One isolated session per test; always roll back and close it."""
    session = postgres_session_factory()
    try:
        yield session
    finally:
        if session.in_transaction():
            session.rollback()
        session.close()
