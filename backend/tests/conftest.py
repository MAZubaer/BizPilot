"""Shared test setup.

The Neon integration tests (marked `neon`) need DATABASE_URL / DATABASE_URL_DIRECT. Only those
two names are copied from the repo-root .env (if present) into the environment; LLM and
embedding keys are NOT loaded, so no test can make a real LLM or embedding call by accident.
Values are never printed.
"""

import os
from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

if ENV_FILE.exists():
    values = dotenv_values(ENV_FILE)
    for name in ("DATABASE_URL", "DATABASE_URL_DIRECT"):
        if values.get(name) and not os.environ.get(name):
            os.environ[name] = values[name]


import pytest  # noqa: E402

from app import config  # noqa: E402


@pytest.fixture(autouse=True)
def _in_process_pacer(monkeypatch):
    """Unit tests use the in-process token pacer; the Neon pacer test switches the shared one on."""
    monkeypatch.setattr(config, "PACER_SHARED", False)
