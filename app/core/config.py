from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


def _parse_bool(raw_value: str | None, default: bool = False) -> bool:
    """Parse a conventional environment-variable boolean value."""
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _load_env_file(env_file: Path, *, override: bool = False) -> None:
    """Load simple KEY=VALUE pairs from a project-level .env file."""
    if not env_file.exists():
        return

    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if line.startswith("export "):
            line = line[7:].strip()

        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue

        if value and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]

        if override or key not in os.environ:
            os.environ[key] = value


def load_project_env(env_file: Path | None = None, *, override: bool = False) -> Path:
    """Load the repository root .env file without overriding existing variables."""
    resolved_file = env_file or Path(__file__).resolve().parents[2] / ".env"
    _load_env_file(resolved_file, override=override)
    return resolved_file


@dataclass(slots=True)
class Settings:
    """Project settings kept intentionally simple for the first stage."""

    app_name: str = "Personal Email Classifier"
    app_version: str = "0.1.0"
    api_prefix: str = "/api"
    sqlite_filename: str = "email_classifier.db"
    rule_score_threshold: int = 6
    rule_score_diff_threshold: int = 3
    llm_clear_confidence_threshold: float = 0.7
    llm_body_summary_length: int = 600
    manual_review_category_name: str = "\u5f85\u4eba\u5de5\u5ba1\u6838"
    high_risk_conflict_pairs: tuple[tuple[str, str], ...] = (
        ("\u5783\u573e\u53ef\u7591", "\u94f6\u884c\u8d22\u52a1"),
        ("\u5783\u573e\u53ef\u7591", "\u5b66\u6821\u901a\u77e5"),
        ("\u5783\u573e\u53ef\u7591", "\u6c42\u804c\u62db\u8058"),
        ("\u5783\u573e\u53ef\u7591", "\u4e2a\u4eba\u4e8b\u52a1"),
    )
    pending_classification_statuses: tuple[str, ...] = ("IMPORTED", "REVIEW_REQUIRED", "NEW")

    @property
    def base_dir(self) -> Path:
        return Path(__file__).resolve().parents[2]

    @property
    def data_dir(self) -> Path:
        return self.base_dir / "data"

    @property
    def database_url(self) -> str:
        db_path = self.data_dir / self.sqlite_filename
        return f"sqlite:///{db_path.as_posix()}"

    @property
    def llm_enabled(self) -> bool:
        """Return whether real LLM mode is enabled by environment variable."""
        return _parse_bool(os.getenv("LLM_ENABLED"), default=False)

    @property
    def llm_base_url(self) -> str:
        return os.getenv("LLM_BASE_URL", "").strip()

    @property
    def llm_api_key(self) -> str:
        return os.getenv("LLM_API_KEY", "").strip()

    @property
    def llm_model(self) -> str:
        return os.getenv("LLM_MODEL", "").strip()

    @property
    def llm_timeout(self) -> float:
        raw_timeout = os.getenv("LLM_TIMEOUT", "30").strip()
        try:
            return max(float(raw_timeout), 1.0)
        except ValueError:
            return 30.0

    @property
    def email_address(self) -> str:
        return os.getenv("EMAIL_ADDRESS", "").strip()

    @property
    def imap_host(self) -> str:
        return os.getenv("IMAP_HOST", "").strip()

    @property
    def imap_port(self) -> int:
        raw_port = os.getenv("IMAP_PORT", "993").strip()
        try:
            return max(int(raw_port), 1)
        except ValueError:
            return 993

    @property
    def imap_user(self) -> str:
        return os.getenv("IMAP_USER", "").strip()

    @property
    def imap_password(self) -> str:
        return os.getenv("IMAP_PASSWORD", "").strip()

    @property
    def imap_mailbox(self) -> str:
        return os.getenv("IMAP_MAILBOX", "INBOX").strip() or "INBOX"

    @property
    def imap_use_ssl(self) -> bool:
        return _parse_bool(os.getenv("IMAP_USE_SSL"), default=True)

    @property
    def smtp_host(self) -> str:
        return os.getenv("SMTP_HOST", "").strip()

    @property
    def smtp_port(self) -> int:
        raw_port = os.getenv("SMTP_PORT", "465").strip()
        try:
            return max(int(raw_port), 1)
        except ValueError:
            return 465

    @property
    def smtp_user(self) -> str:
        return os.getenv("SMTP_USER", "").strip()

    @property
    def smtp_password(self) -> str:
        return os.getenv("SMTP_PASSWORD", "").strip()


load_project_env()
settings = Settings()
