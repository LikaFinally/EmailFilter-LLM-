from __future__ import annotations

import _bootstrap  # noqa: F401

from pathlib import Path

from app.core.config import settings
from app.core.database import init_db


def reset_database() -> Path:
    """Delete the current SQLite database file and recreate empty tables."""
    db_path = settings.data_dir / settings.sqlite_filename
    if db_path.exists():
        db_path.unlink()
    init_db()
    return db_path


if __name__ == "__main__":
    path = reset_database()
    print(f"Database reset complete: {path}")
