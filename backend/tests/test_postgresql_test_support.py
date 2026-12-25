import pytest

from postgresql_test_support import validate_test_postgres_url


def test_postgresql_test_url_accepts_local_postgresql_test_database():
    url = validate_test_postgres_url(
        "postgresql+psycopg://tester:secret@localhost:5432/orudesk_test"
    )

    assert url.get_backend_name() == "postgresql"
    assert url.database == "orudesk_test"


@pytest.mark.parametrize(
    "raw_url",
    [
        None,
        "sqlite+pysqlite:///:memory:",
        "postgresql+psycopg://tester:secret@db.example.test:5432/orudesk_test",
        "postgresql+psycopg://tester:secret@127.0.0.1:5432/orudesk",
        "postgresql+psycopg://tester:secret@127.0.0.1:5432/orudesk_test?host=db.example.test",
        "not a URL containing secret",
    ],
)
def test_postgresql_test_url_rejects_unsafe_configuration_without_echoing_secret(
    raw_url,
):
    with pytest.raises(ValueError) as error:
        validate_test_postgres_url(raw_url)

    assert "secret" not in str(error.value)
