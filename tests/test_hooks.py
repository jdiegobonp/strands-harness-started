"""harness/hooks.py: S3DeleteGuardHook is the real guardrail in this demo --
it must actually cancel unsafe deletes, not just rely on prompt instructions.
"""

from __future__ import annotations

from strands.hooks import BeforeToolCallEvent

from harness import hooks as hooks_module
from harness.hooks import S3DeleteGuardHook


def _delete_event(key: str) -> BeforeToolCallEvent:
    # agent/selected_tool aren't read by validate_delete, so dummy values are fine here.
    return BeforeToolCallEvent(
        agent=None,  # type: ignore[arg-type]
        selected_tool=None,
        tool_use={"toolUseId": "t1", "name": "delete_s3_object", "input": {"key": key}},
        invocation_state={},
    )


def _hook() -> S3DeleteGuardHook:
    return S3DeleteGuardHook(protected_prefixes=["protected/", "prod-backups/"], max_object_size_mb=50)


def test_ignores_calls_to_other_tools() -> None:
    event = BeforeToolCallEvent(
        agent=None,  # type: ignore[arg-type]
        selected_tool=None,
        tool_use={"toolUseId": "t1", "name": "list_s3_objects", "input": {}},
        invocation_state={},
    )
    _hook().validate_delete(event)
    assert event.cancel_tool is False


def test_blocks_protected_prefix() -> None:
    event = _delete_event("protected/customer-master-list.csv")
    _hook().validate_delete(event)
    assert event.cancel_tool
    assert "protected" in str(event.cancel_tool).lower()


def test_blocks_prod_backups_prefix() -> None:
    event = _delete_event("prod-backups/2026-08-01-full-backup.sql")
    _hook().validate_delete(event)
    assert event.cancel_tool


def test_allows_unprotected_small_object(monkeypatch) -> None:
    monkeypatch.setattr(hooks_module, "get_cached_object_size", lambda key: 1024)
    event = _delete_event("logs/2023-01-03-access.log")
    _hook().validate_delete(event)
    assert event.cancel_tool is False


def test_blocks_oversized_object(monkeypatch) -> None:
    ten_mb_over_limit = (50 + 10) * 1024 * 1024
    monkeypatch.setattr(hooks_module, "get_cached_object_size", lambda key: ten_mb_over_limit)
    event = _delete_event("archive/huge-dump.bin")
    _hook().validate_delete(event)
    assert event.cancel_tool
    assert "MB" in str(event.cancel_tool)


def test_allows_object_at_exactly_the_size_limit(monkeypatch) -> None:
    exactly_50_mb = 50 * 1024 * 1024
    monkeypatch.setattr(hooks_module, "get_cached_object_size", lambda key: exactly_50_mb)
    event = _delete_event("archive/exactly-50mb.bin")
    _hook().validate_delete(event)
    assert event.cancel_tool is False


def test_unknown_size_does_not_block(monkeypatch) -> None:
    """If the key wasn't in the last listing (no cached size), the size check
    is skipped rather than blocking -- protected-prefix is still enforced."""
    monkeypatch.setattr(hooks_module, "get_cached_object_size", lambda key: None)
    event = _delete_event("never-listed/key.bin")
    _hook().validate_delete(event)
    assert event.cancel_tool is False
