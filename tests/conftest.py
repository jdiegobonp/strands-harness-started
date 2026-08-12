"""Shared fixtures for harness smoke/integration tests.

harness/config.py is env-driven and read once at import time, so tests mutate
the already-imported `harness.config` module directly (rather than
os.environ, which config.py would no longer be watching) and rely on
monkeypatch to undo it after each test. This keeps tests deterministic
regardless of whatever the developer's local .env happens to contain, and
means MODEL_PROVIDER is always "ollama" here so building a graph never
requires real AWS/Bedrock credentials (OllamaModel's constructor makes no
network call -- it only stores config).
"""

from __future__ import annotations

import pytest

from harness import config


@pytest.fixture(autouse=True)
def _isolated_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MODEL_PROVIDER", "ollama")
    monkeypatch.setattr(config, "BEDROCK_MODEL_ID", "test.bedrock.model-id")
    monkeypatch.setattr(config, "OLLAMA_HOST", "http://localhost:11434")
    monkeypatch.setattr(config, "OLLAMA_MODEL_ID", "test-model")
    monkeypatch.setattr(config, "DEMO_BUCKET", "test-bucket")
    monkeypatch.setattr(config, "SESSIONS_BUCKET", "test-bucket")
    monkeypatch.setattr(config, "SESSIONS_PREFIX", "sessions/")
    monkeypatch.setattr(config, "PROTECTED_PREFIXES", ["protected/", "prod-backups/"])
    monkeypatch.setattr(config, "MAX_OBJECT_SIZE_MB", 50)
    monkeypatch.setattr(config, "DRY_RUN", True)
