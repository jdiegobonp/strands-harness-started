"""Test doubles shared across the harness test suite."""

from __future__ import annotations

from typing import Any

from strands.session.session_manager import SessionManager


class FakeSessionManager(SessionManager):
    """No-op SessionManager for tests that only need to build a graph, not
    persist anything. The real S3SessionManager (harness/session.py) makes a
    real S3 GetObject call at construction time to check for an existing
    session -- this avoids that entirely so structural tests stay offline.
    """

    def redact_latest_message(self, redact_message: Any, agent: Any, **kwargs: Any) -> None:
        pass

    def append_message(self, message: Any, agent: Any, **kwargs: Any) -> None:
        pass

    def sync_agent(self, agent: Any, **kwargs: Any) -> None:
        pass

    def initialize(self, agent: Any, **kwargs: Any) -> None:
        pass

    def initialize_multi_agent(self, source: Any, **kwargs: Any) -> None:
        pass

    def sync_multi_agent(self, source: Any, **kwargs: Any) -> None:
        pass
