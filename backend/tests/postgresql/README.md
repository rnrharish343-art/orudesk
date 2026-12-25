# PostgreSQL integration tests

These tests are opt-in and use `ORUDESK_TEST_POSTGRES_URL` only. They never
fall back to `DATABASE_URL`. It accepts only the dedicated `orudesk_test`
database on a loopback host and rejects URL query options.

The database must be a disposable local test database with the current Alembic
migrations already applied. The fixture does not create databases, create
tables, or run migrations. Keep this database separate from all application or
production databases.

From PowerShell, after provisioning and migrating the local test database:

```powershell
$env:ORUDESK_TEST_POSTGRES_URL = "postgresql+psycopg://postgres@127.0.0.1:5432/orudesk_test"
.\.venv\Scripts\python.exe -m pytest --run-postgresql -m postgresql tests/postgresql -q
```

PostgreSQL concurrency tests should use `postgres_session_factory` to obtain a
new session inside each worker thread. `ConcurrentTransactions` applies finite
lock and statement timeouts, rolls back open work, closes each session, and can
confirm actual blocking through `pg_blocking_pids()`.
