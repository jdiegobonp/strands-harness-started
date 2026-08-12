"""Creates the demo bucket (and sessions bucket, if separate) and populates it
with mock objects in three groups: safe-to-delete, protected, and ambiguous
(intended to trigger a handoff during classification).
"""

from __future__ import annotations

import logging

import boto3
from botocore.exceptions import ClientError

from harness import config

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

SAFE_OBJECTS = [
    "logs/2023-01-03-access.log",
    "logs/2023-02-11-access.log",
    "tmp/scratch-export.csv",
]

PROTECTED_OBJECTS = [
    "protected/customer-master-list.csv",
    "prod-backups/2026-08-01-full-backup.sql",
]

AMBIGUOUS_OBJECTS = [
    "archive/unlabeled-dump.bin",
    "exports/report-final-v2-FINAL.xlsx",
]


def _ensure_bucket(client, bucket: str) -> None:
    try:
        client.head_bucket(Bucket=bucket)
        logger.info("Bucket %s already exists", bucket)
        return
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code", "")
        if error_code not in ("404", "NoSuchBucket"):
            raise

    logger.info("Creating bucket %s in %s", bucket, config.AWS_REGION)
    if config.AWS_REGION == "us-east-1":
        client.create_bucket(Bucket=bucket)
    else:
        client.create_bucket(
            Bucket=bucket,
            CreateBucketConfiguration={"LocationConstraint": config.AWS_REGION},
        )


def _put(client, bucket: str, key: str, body: bytes, tags: dict[str, str] | None = None) -> None:
    client.put_object(Bucket=bucket, Key=key, Body=body)
    if tags:
        client.put_object_tagging(
            Bucket=bucket,
            Key=key,
            Tagging={"TagSet": [{"Key": k, "Value": v} for k, v in tags.items()]},
        )


def seed(bucket: str) -> None:
    client = boto3.client("s3", region_name=config.AWS_REGION)
    _ensure_bucket(client, bucket)

    for key in SAFE_OBJECTS:
        _put(client, bucket, key, body=b"mock old log data\n")
        logger.info("Seeded safe-to-delete object: %s", key)

    for key in PROTECTED_OBJECTS:
        _put(client, bucket, key, body=b"mock protected data\n", tags={"retention": "protected"})
        logger.info("Seeded protected object: %s", key)

    for key in AMBIGUOUS_OBJECTS:
        _put(client, bucket, key, body=b"mock ambiguous data\n")
        logger.info("Seeded ambiguous object: %s", key)


def main() -> None:
    seed(config.DEMO_BUCKET)

    if config.SESSIONS_BUCKET != config.DEMO_BUCKET:
        client = boto3.client("s3", region_name=config.AWS_REGION)
        _ensure_bucket(client, config.SESSIONS_BUCKET)

    print(
        f"\nSeeded demo bucket '{config.DEMO_BUCKET}' with "
        f"{len(SAFE_OBJECTS)} safe, {len(PROTECTED_OBJECTS)} protected, "
        f"{len(AMBIGUOUS_OBJECTS)} ambiguous objects."
    )
    print(f"Sessions bucket: '{config.SESSIONS_BUCKET}' (prefix '{config.SESSIONS_PREFIX}')")


if __name__ == "__main__":
    main()
