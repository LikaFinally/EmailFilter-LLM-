from __future__ import annotations

import _bootstrap  # noqa: F401

import argparse
import json
from pathlib import Path

from app.core.database import SessionLocal, init_db
from app.services.classification_service import ClassificationService


def export_trace(email_id: int) -> dict:
    """Return the exported classification trace for one email."""
    service = ClassificationService()
    with SessionLocal() as db:
        return service.export_email_trace(db=db, email_id=email_id)


def main() -> None:
    """Export one email trace to stdout or a JSON file."""
    parser = argparse.ArgumentParser(description="Export the classification trace of one email.")
    parser.add_argument("email_id", type=int, help="Email id to export.")
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional JSON output path.",
    )
    args = parser.parse_args()

    init_db()
    trace = export_trace(email_id=args.email_id)
    rendered = json.dumps(trace, ensure_ascii=False, indent=2)

    if args.output_json is not None:
        args.output_json.write_text(rendered, encoding="utf-8")
        print(f"Trace exported to: {args.output_json}")
        return

    print(rendered)


if __name__ == "__main__":
    main()
