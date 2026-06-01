"""Shared test package setup."""

from __future__ import annotations

import os


# Keep unit tests deterministic even when the local .env enables external LLM access.
os.environ["LLM_ENABLED"] = "false"
