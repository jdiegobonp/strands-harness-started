"""Environment-driven configuration for the S3 housekeeping harness."""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")

# Model provider for every agent: "bedrock" (default, strands.models.BedrockModel,
# needs AWS credentials) or "ollama" (local, needs `ollama serve` running).
MODEL_PROVIDER = os.environ.get("MODEL_PROVIDER", "bedrock").lower()

# Pinned explicitly rather than left to BedrockModel's own default, which is a
# "subject to change" library default (see strands.models.bedrock.DEFAULT_BEDROCK_MODEL_ID)
# -- pinning it here means a strands-agents upgrade can't silently switch models on you.
BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6")

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL_ID = os.environ.get("OLLAMA_MODEL_ID", "llama3.1")

# The "messy" bucket the bot cleans up.
DEMO_BUCKET = os.environ.get("DEMO_BUCKET", "strands-harness-demo-bucket")

# Session storage. Defaults to the demo bucket under a separate prefix to keep
# setup to a single bucket; point SESSIONS_BUCKET at a second bucket if preferred.
SESSIONS_BUCKET = os.environ.get("SESSIONS_BUCKET", DEMO_BUCKET)
SESSIONS_PREFIX = os.environ.get("SESSIONS_PREFIX", "sessions/")


def _parse_prefix_list(raw: str) -> list[str]:
    """Split a comma-separated env value into prefixes, dropping empty entries."""
    return [p for p in raw.split(",") if p]


# Guardrail parameters enforced by S3DeleteGuardHook (harness/hooks.py).
PROTECTED_PREFIXES = _parse_prefix_list(os.environ.get("PROTECTED_PREFIXES", "protected/,prod-backups/"))
MAX_OBJECT_SIZE_MB = int(os.environ.get("MAX_OBJECT_SIZE_MB", "50"))

# Set by main.py from the --live CLI flag. True (dry-run) unless --live is passed.
DRY_RUN = True
