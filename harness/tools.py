"""S3 tools the agents call: list_s3_objects and delete_s3_object.

delete_s3_object defaults to a dry run (logs the intended deletion) unless
harness.config.DRY_RUN has been set to False by main.py's --live flag.
"""

from __future__ import annotations

import json
import logging
from datetime import timezone
from typing import Any

import boto3
from strands import tool

from harness import config

logger = logging.getLogger(__name__)

_s3_client = None


def _client() -> Any:
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client("s3", region_name=config.AWS_REGION)
    return _s3_client


# Populated by list_s3_objects, keyed by object key. Lets the guard hook check
# object size against the max-size rule without a second S3 call.
_LAST_LISTING: dict[str, dict[str, Any]] = {}


def get_cached_object_size(key: str) -> int | None:
    """Return the size (bytes) of a key from the most recent list_s3_objects call."""
    entry = _LAST_LISTING.get(key)
    return entry["size_bytes"] if entry else None


def get_last_listing() -> dict[str, dict[str, Any]]:
    """Return the full object records from the most recent list_s3_objects call."""
    return _LAST_LISTING


@tool
def list_s3_objects(bucket: str) -> str:
    """
    List every object in an S3 bucket along with size, age, storage class, and tags.

    Args:
        bucket: Name of the S3 bucket to list.

    Returns:
        A JSON array of objects, each with key, size_bytes, last_modified (ISO 8601),
        storage_class, and tags.
    """
    client = _client()
    objects: list[dict[str, Any]] = []

    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if bucket == config.SESSIONS_BUCKET and key.startswith(config.SESSIONS_PREFIX):
                # Skip the harness's own session-state objects when sessions
                # share the demo bucket (the default single-bucket setup).
                continue

            tags: dict[str, str] = {}
            try:
                tag_response = client.get_object_tagging(Bucket=bucket, Key=key)
                tags = {t["Key"]: t["Value"] for t in tag_response.get("TagSet", [])}
            except Exception as exc:  # pragma: no cover - best-effort tag lookup
                logger.warning("Could not read tags for %s: %s", key, exc)

            record = {
                "key": key,
                "size_bytes": obj["Size"],
                "last_modified": obj["LastModified"].astimezone(timezone.utc).isoformat(),
                "storage_class": obj.get("StorageClass", "STANDARD"),
                "tags": tags,
            }
            objects.append(record)
            _LAST_LISTING[key] = record

    logger.info("list_s3_objects: found %d objects in %s", len(objects), bucket)
    return json.dumps(objects)


@tool
def delete_s3_object(bucket: str, key: str) -> str:
    """
    Delete an object from an S3 bucket.

    Defaults to a dry run that only logs the intended deletion. Performs a real
    delete only when the harness was started with --live (harness.config.DRY_RUN
    is False). Subject to harness.hooks.S3DeleteGuardHook, which can cancel this
    call before it executes.

    Args:
        bucket: Name of the S3 bucket containing the object.
        key: Key of the object to delete.

    Returns:
        A confirmation string describing what happened.
    """
    if config.DRY_RUN:
        message = f"[DRY-RUN] would delete s3://{bucket}/{key}"
        logger.info(message)
        return message

    _client().delete_object(Bucket=bucket, Key=key)
    message = f"Deleted s3://{bucket}/{key}"
    logger.info(message)
    return message
