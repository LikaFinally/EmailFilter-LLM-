from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
import stat
from threading import RLock

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.models.base import Base

settings.data_dir.mkdir(parents=True, exist_ok=True)

_engine_lock = RLock()


def _set_sqlite_pragmas(dbapi_connection, _) -> None:
    """Reduce SQLite write contention during demo operations."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA query_only=OFF")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA journal_mode=DELETE")
    finally:
        cursor.close()


def _create_engine() -> Engine:
    """Create a SQLite engine with short-lived connections for demo stability."""
    new_engine = create_engine(
        settings.database_url,
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
    event.listen(new_engine, "connect", _set_sqlite_pragmas)
    return new_engine


engine = _create_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class DatabaseWriteUnavailableError(RuntimeError):
    """Raised when the current service process cannot write to SQLite."""


def rebuild_sqlite_engine() -> None:
    """Dispose and recreate the SQLAlchemy engine, then rebind SessionLocal.

    This is intentionally narrow: it does not change the database file or schema.
    It only refreshes the process-local SQLite connection state, which is useful
    after a demo database has been reset while Uvicorn was still running.
    """
    global engine

    with _engine_lock:
        try:
            engine.dispose()
        finally:
            engine = _create_engine()
            SessionLocal.configure(bind=engine)


def ensure_sqlite_writable(*, rebuild_if_needed: bool = True) -> None:
    """Verify that the current SQLAlchemy engine can write to the SQLite file.

    The probe temporarily changes `PRAGMA user_version` and restores it in the
    same transaction. This tests a real write without inserting demo data or
    modifying application tables.
    """
    if not settings.database_url.startswith("sqlite"):
        return

    try:
        _clear_readonly_attribute(_sqlite_db_path())
        _probe_engine_write()
        return
    except Exception as exc:  # noqa: BLE001
        first_error = exc

    if rebuild_if_needed:
        rebuild_sqlite_engine()
        try:
            _clear_readonly_attribute(_sqlite_db_path())
            _probe_engine_write()
            return
        except Exception as exc:  # noqa: BLE001
            raise DatabaseWriteUnavailableError(_format_write_error(exc)) from exc

    raise DatabaseWriteUnavailableError(_format_write_error(first_error)) from first_error


def _sqlite_db_path() -> Path:
    return settings.data_dir / settings.sqlite_filename


def _clear_readonly_attribute(path: Path) -> None:
    """Clear a stale Windows read-only file flag when possible.

    Some Windows environments deny chmod even when SQLite writes are allowed.
    In that case we continue to the real write probe instead of failing startup.
    """
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        return
    current_mode = path.stat().st_mode
    if current_mode & stat.S_IWRITE:
        return
    try:
        path.chmod(current_mode | stat.S_IREAD | stat.S_IWRITE)
    except PermissionError:
        return


def _probe_engine_write() -> None:
    with engine.begin() as connection:
        row = connection.exec_driver_sql("PRAGMA user_version").fetchone()
        current_version = int(row[0] if row is not None else 0)
        probe_version = 0 if current_version >= 2_147_483_647 else current_version + 1
        connection.exec_driver_sql(f"PRAGMA user_version = {probe_version}")
        connection.exec_driver_sql(f"PRAGMA user_version = {current_version}")


def _format_write_error(exc: BaseException) -> str:
    db_path = _sqlite_db_path()
    return (
        "SQLite database is not writable in the current service process. "
        f"Database path: {db_path}. "
        "If the database was reset while Uvicorn was running, please stop duplicate "
        f"server processes and restart the service. Original error: {exc}"
    )


def get_db() -> Generator[Session, None, None]:
    """Provide a database session for FastAPI dependencies."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables for the current stage."""
    import app.models  # noqa: F401

    try:
        Base.metadata.create_all(bind=engine)
    except SQLAlchemyError:
        rebuild_sqlite_engine()
        Base.metadata.create_all(bind=engine)
