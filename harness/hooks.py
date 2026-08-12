"""The real guardrail: a hook that cancels unsafe delete_s3_object calls before
they execute, rather than relying on a prompt instruction to be non-negotiable.
"""

from __future__ import annotations

import logging

from strands.hooks import BeforeToolCallEvent, HookProvider, HookRegistry

from harness.tools import get_cached_object_size

logger = logging.getLogger(__name__)


class S3DeleteGuardHook(HookProvider):
    """Blocks delete_s3_object calls against protected prefixes or oversized objects."""

    def __init__(self, protected_prefixes: list[str], max_object_size_mb: int):
        self.protected_prefixes = protected_prefixes
        self.max_object_size_mb = max_object_size_mb

    def register_hooks(self, registry: HookRegistry) -> None:
        registry.add_callback(BeforeToolCallEvent, self.validate_delete)

    def validate_delete(self, event: BeforeToolCallEvent) -> None:
        if event.tool_use["name"] != "delete_s3_object":
            return

        key = event.tool_use["input"].get("key", "")

        if any(key.startswith(prefix) for prefix in self.protected_prefixes):
            event.cancel_tool = f"Blocked: '{key}' is under a protected prefix. Escalate to a human instead."
            logger.warning("S3DeleteGuardHook blocked protected key: %s", key)
            return

        size_bytes = get_cached_object_size(key)
        if size_bytes is not None:
            size_mb = size_bytes / (1024 * 1024)
            if size_mb > self.max_object_size_mb:
                event.cancel_tool = (
                    f"Blocked: '{key}' is {size_mb:.1f} MB, over the {self.max_object_size_mb} MB "
                    "auto-delete limit. Escalate to a human instead."
                )
                logger.warning("S3DeleteGuardHook blocked oversized key: %s (%.1f MB)", key, size_mb)
