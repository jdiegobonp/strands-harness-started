"""harness/tools.py: list_s3_objects and delete_s3_object.

No real AWS calls: list_s3_objects's boto3 client is monkeypatched out via
harness.tools._client, and delete_s3_object's dry-run path never constructs
a client at all (config.DRY_RUN is forced True by the autouse fixture).
"""

from __future__ import annotations

from datetime import datetime, timezone

from harness import config
from harness import tools as tools_module
from harness.tools import delete_s3_object, get_cached_object_size, get_last_listing, list_s3_objects


class _FakePaginator:
    def __init__(self, pages: list[dict]) -> None:
        self._pages = pages

    def paginate(self, Bucket: str):  # noqa: N803 - matches boto3's argument casing
        return iter(self._pages)


class _FakeS3Client:
    def __init__(self, contents: list[dict], tags: dict[str, list[dict]]) -> None:
        self._contents = contents
        self._tags = tags

    def get_paginator(self, name: str) -> _FakePaginator:
        assert name == "list_objects_v2"
        return _FakePaginator([{"Contents": self._contents}])

    def get_object_tagging(self, Bucket: str, Key: str):  # noqa: N803
        return {"TagSet": self._tags.get(Key, [])}


def test_dry_run_delete_does_not_touch_the_client(monkeypatch) -> None:
    def _fail_if_called() -> None:
        raise AssertionError("delete_s3_object should not construct a client in dry-run mode")

    monkeypatch.setattr(tools_module, "_client", _fail_if_called)
    message = delete_s3_object(bucket="test-bucket", key="logs/old.log")
    assert message == "[DRY-RUN] would delete s3://test-bucket/logs/old.log"


def test_live_delete_calls_the_client(monkeypatch) -> None:
    monkeypatch.setattr(config, "DRY_RUN", False)
    calls: list[tuple[str, str]] = []

    class _FakeDeleteClient:
        def delete_object(self, Bucket: str, Key: str) -> None:  # noqa: N803
            calls.append((Bucket, Key))

    monkeypatch.setattr(tools_module, "_client", lambda: _FakeDeleteClient())
    message = delete_s3_object(bucket="test-bucket", key="logs/old.log")
    assert calls == [("test-bucket", "logs/old.log")]
    assert message == "Deleted s3://test-bucket/logs/old.log"


def test_list_s3_objects_returns_key_metadata_and_tags(monkeypatch) -> None:
    contents = [
        {
            "Key": "foo/bar.txt",
            "Size": 123,
            "LastModified": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "StorageClass": "STANDARD",
        }
    ]
    tags = {"foo/bar.txt": [{"Key": "retention", "Value": "protected"}]}
    monkeypatch.setattr(tools_module, "_client", lambda: _FakeS3Client(contents, tags))

    result = list_s3_objects(bucket="test-bucket")

    assert '"key": "foo/bar.txt"' in result
    assert '"size_bytes": 123' in result
    assert '"retention": "protected"' in result


def test_list_s3_objects_populates_the_cache_for_the_guard_hook(monkeypatch) -> None:
    contents = [
        {
            "Key": "big/object.bin",
            "Size": 999,
            "LastModified": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "StorageClass": "STANDARD",
        }
    ]
    monkeypatch.setattr(tools_module, "_client", lambda: _FakeS3Client(contents, {}))

    list_s3_objects(bucket="test-bucket")

    assert get_cached_object_size("big/object.bin") == 999
    assert get_last_listing()["big/object.bin"]["storage_class"] == "STANDARD"


def test_list_s3_objects_skips_session_state_objects_in_the_shared_bucket(monkeypatch) -> None:
    monkeypatch.setattr(config, "SESSIONS_BUCKET", "test-bucket")
    monkeypatch.setattr(config, "SESSIONS_PREFIX", "sessions/")
    contents = [
        {
            "Key": "sessions/s3-housekeeping-run-abc/state.json",
            "Size": 10,
            "LastModified": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "StorageClass": "STANDARD",
        },
        {
            "Key": "real-object.txt",
            "Size": 20,
            "LastModified": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "StorageClass": "STANDARD",
        },
    ]
    monkeypatch.setattr(tools_module, "_client", lambda: _FakeS3Client(contents, {}))

    result = list_s3_objects(bucket="test-bucket")

    assert "sessions/" not in result
    assert "real-object.txt" in result
