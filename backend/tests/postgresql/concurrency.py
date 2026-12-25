"""Independent-session worker helpers for real PostgreSQL lock tests."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.orm import Session, sessionmaker


@dataclass
class TransactionWorker:
    name: str
    started: threading.Event = field(default_factory=threading.Event)
    finished: threading.Event = field(default_factory=threading.Event)
    backend_pid: int | None = None
    result: Any = None
    error: BaseException | None = None
    thread: threading.Thread | None = None

    def join(self, timeout: float = 10) -> Any:
        if self.thread is None:
            raise RuntimeError("transaction worker has not been started")
        self.thread.join(timeout)
        if self.thread.is_alive():
            raise TimeoutError(f"transaction worker {self.name!r} did not finish")
        if self.error is not None:
            raise self.error
        return self.result


@dataclass
class LockGate:
    statement_fragment: str
    timeout: float
    acquired: threading.Event = field(default_factory=threading.Event)
    release: threading.Event = field(default_factory=threading.Event)

    def wait_for_release(self) -> None:
        if not self.release.wait(self.timeout):
            raise TimeoutError("timed out waiting to release the held PostgreSQL lock")


def wait_for_event(
    event: threading.Event,
    description: str,
    *,
    timeout: float = 5,
) -> None:
    if not event.wait(timeout):
        raise TimeoutError(f"timed out waiting for {description}")


class ConcurrentTransactions:
    """Run each callback in its own thread-owned SQLAlchemy Session."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        lock_timeout: str = "10s",
        statement_timeout: str = "15s",
    ) -> None:
        self.session_factory = session_factory
        self.lock_timeout = lock_timeout
        self.statement_timeout = statement_timeout
        self.workers: list[TransactionWorker] = []
        bind = session_factory.kw.get("bind")
        if bind is None:
            raise ValueError("PostgreSQL session factory must be bound to an Engine")
        self.engine = bind
        self._gates: list[LockGate] = []
        self._listener = self._after_cursor_execute
        event.listen(self.engine, "after_cursor_execute", self._listener)

    def pause_after_statement(
        self,
        session: Session,
        statement_fragment: str,
        *,
        timeout: float = 10,
    ) -> LockGate:
        """Hold a transaction after a matching statement has acquired its locks."""
        gate = LockGate(statement_fragment.casefold(), timeout)
        connection = session.connection()
        if connection.info.get("orudesk_pgtest_lock_gate") is not None:
            raise RuntimeError("a lock gate is already armed for this connection")
        connection.info["orudesk_pgtest_lock_gate"] = gate
        self._gates.append(gate)
        return gate

    @staticmethod
    def _after_cursor_execute(
        connection,
        _cursor,
        statement: str,
        _parameters,
        _context,
        _executemany,
    ) -> None:
        gate = connection.info.get("orudesk_pgtest_lock_gate")
        if gate is None or gate.statement_fragment not in statement.casefold():
            return
        connection.info.pop("orudesk_pgtest_lock_gate", None)
        gate.acquired.set()
        gate.wait_for_release()

    def start(
        self,
        name: str,
        operation: Callable[[Session, TransactionWorker], Any],
    ) -> TransactionWorker:
        worker = TransactionWorker(name=name)

        def run() -> None:
            session = self.session_factory()
            try:
                session.execute(
                    text("SELECT set_config('application_name', :value, true)"),
                    {"value": f"orudesk-pgtest-{name}"},
                )
                session.execute(
                    text("SELECT set_config('lock_timeout', :value, true)"),
                    {"value": self.lock_timeout},
                )
                session.execute(
                    text("SELECT set_config('statement_timeout', :value, true)"),
                    {"value": self.statement_timeout},
                )
                worker.backend_pid = session.scalar(text("SELECT pg_backend_pid()"))
                worker.started.set()
                worker.result = operation(session, worker)
            except BaseException as error:
                worker.error = error
            finally:
                if session.in_transaction():
                    session.rollback()
                session.close()
                worker.finished.set()

        worker.thread = threading.Thread(
            target=run,
            name=f"orudesk-pgtest-{name}",
            daemon=False,
        )
        self.workers.append(worker)
        worker.thread.start()
        if not worker.started.wait(5):
            raise TimeoutError(f"transaction worker {name!r} did not start")
        return worker

    def wait_for_lock_contention(
        self,
        waiting_worker: TransactionWorker,
        *,
        timeout: float = 5,
    ) -> list[int]:
        """Return blockers only after PostgreSQL reports the worker is blocked."""
        if waiting_worker.backend_pid is None:
            raise RuntimeError("worker has no PostgreSQL backend PID")

        deadline = time.monotonic() + timeout
        with self.session_factory() as monitor:
            while time.monotonic() < deadline:
                blockers = monitor.scalar(
                    text("SELECT pg_blocking_pids(:pid)"),
                    {"pid": waiting_worker.backend_pid},
                )
                if blockers:
                    return list(blockers)
                if waiting_worker.finished.is_set():
                    raise AssertionError(
                        f"transaction {waiting_worker.name!r} finished before being blocked"
                    )
                # Polling is only a cadence; success is based on PostgreSQL's
                # pg_blocking_pids() result, not elapsed time.
                threading.Event().wait(0.01)

        raise TimeoutError(
            f"PostgreSQL did not report lock contention for {waiting_worker.name!r}"
        )

    def close(self, timeout: float = 10) -> None:
        """Wait for workers; each worker rolls back any open transaction."""
        for gate in self._gates:
            gate.release.set()
        for worker in self.workers:
            if worker.thread is not None:
                worker.thread.join(timeout)
                if worker.thread.is_alive():
                    raise TimeoutError(
                        f"transaction worker {worker.name!r} did not stop"
                    )
        event.remove(self.engine, "after_cursor_execute", self._listener)

    def __enter__(self) -> ConcurrentTransactions:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()
