"""S3-backed session management for the housekeeping graph."""

from __future__ import annotations

from strands.session.s3_session_manager import S3SessionManager

from harness import config


def build_session_manager(run_id: str) -> S3SessionManager:
    """Build the graph's session manager.

    Attach the result to the Graph orchestrator only (via
    GraphBuilder.set_session_manager), never to individual node agents --
    Strands raises ValueError if both the graph and a node agent have a
    session manager configured.

    Persists which objects were already evaluated across runs, so re-running
    the bot against the same bucket doesn't re-flag or re-delete objects a
    prior run already handled.
    """
    return S3SessionManager(
        session_id=f"s3-housekeeping-run-{run_id}",
        bucket=config.SESSIONS_BUCKET,
        prefix=config.SESSIONS_PREFIX,
        region_name=config.AWS_REGION,
    )
