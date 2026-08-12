"""Deterministic graph wiring: 4 agents, one conditional edge, one guardrail
hook, one handoff tool -- the Graph, Hooks, and Handoffs features from the
article, all in one place.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel
from strands import Agent
from strands.models.model import Model
from strands.multiagent import GraphBuilder
from strands.multiagent.graph import Graph, GraphState
from strands.session.session_manager import SessionManager
from strands_tools import handoff_to_user

from harness import config
from harness.hooks import S3DeleteGuardHook
from harness.tools import delete_s3_object, list_s3_objects


def _build_model() -> Model:
    """Model provider for every agent, per harness.config.MODEL_PROVIDER.

    Both branches pin an explicit model_id from config rather than relying on
    a library default, so the model in use is always visible in .env and a
    strands-agents upgrade can't silently change it underneath the demo.
    """
    if config.MODEL_PROVIDER == "ollama":
        from strands.models.ollama import OllamaModel

        return OllamaModel(config.OLLAMA_HOST, model_id=config.OLLAMA_MODEL_ID)

    from strands.models.bedrock import BedrockModel

    return BedrockModel(model_id=config.BEDROCK_MODEL_ID, region_name=config.AWS_REGION)


class ObjectClassification(BaseModel):
    key: str
    classification: Literal["safe-to-delete", "needs-review", "keep"]
    reason: str


class ClassificationResult(BaseModel):
    objects: list[ObjectClassification]


def needs_review(state: GraphState) -> bool:
    """Gates the classify_objects -> decide_action edge.

    True when classification found at least one object that requires a
    decision (safe-to-delete or needs-review). If everything classified as
    'keep', decide_action is skipped entirely -- there is nothing to delete
    or hand off.
    """
    node_result = state.results.get("classify_objects")
    if node_result is None:
        return False

    output = node_result.result.structured_output
    if not isinstance(output, ClassificationResult):
        return False

    return any(o.classification != "keep" for o in output.objects)


def _build_agents(verbose: bool) -> tuple[Agent, Agent, Agent, Agent]:
    """Build the 4 node agents.

    Each agent's default callback_handler streams its raw text/tool-call events
    straight to stdout, which collides with main.py's own progress output. Kept
    silent (callback_handler=None) unless --verbose asked for the raw transcript.
    """
    model = _build_model()
    agent_kwargs: dict[str, Any] = {} if verbose else {"callback_handler": None}

    list_objects_agent = Agent(
        name="list_objects",
        model=model,
        system_prompt=(
            f"You are an S3 housekeeping scanner. Call list_s3_objects on bucket "
            f"'{config.DEMO_BUCKET}' exactly once and report every object found, "
            "including its key, size, age, and tags."
        ),
        tools=[list_s3_objects],
        **agent_kwargs,
    )

    classify_agent = Agent(
        name="classify_objects",
        model=model,
        system_prompt=(
            "You are an S3 housekeeping classifier. Given the object listing reported by "
            "the previous node, classify EVERY object into exactly one of: "
            "'safe-to-delete' (old, untagged, outside any protected prefix), "
            "'needs-review' (ambiguous signals, unclear age or tags, or you are not confident), "
            "'keep' (recently modified, or clearly still in use). "
            "Any key starting with 'protected/' or 'prod-backups/' must be classified "
            "'needs-review', never 'safe-to-delete'. Give a short reason for every object."
        ),
        structured_output_model=ClassificationResult,
        **agent_kwargs,
    )

    decide_agent = Agent(
        name="decide_action",
        model=model,
        system_prompt=(
            f"You are an S3 housekeeping executor acting on bucket '{config.DEMO_BUCKET}'. "
            "You receive a classified list of objects from the previous node. For each object: "
            "- If 'safe-to-delete', call delete_s3_object to remove it. "
            "- If 'needs-review', or if a delete_s3_object call comes back blocked/cancelled, "
            "call handoff_to_user with breakout_of_loop=False, explaining exactly what you "
            "found and why you are asking, then continue with the remaining objects. "
            "- If 'keep', do nothing. "
            "Never retry a delete that was blocked -- always hand off instead."
        ),
        tools=[delete_s3_object, handoff_to_user],
        hooks=[
            S3DeleteGuardHook(
                protected_prefixes=config.PROTECTED_PREFIXES,
                max_object_size_mb=config.MAX_OBJECT_SIZE_MB,
            )
        ],
        **agent_kwargs,
    )

    verify_agent = Agent(
        name="verify_cleanup",
        model=model,
        system_prompt=(
            f"You are an S3 housekeeping auditor for bucket '{config.DEMO_BUCKET}'. Given the "
            "decisions and outcomes reported by the previous node, call list_s3_objects again "
            "and produce a final audit summary: what was deleted, what was handed off for "
            "human review and why, and what was kept."
        ),
        tools=[list_s3_objects],
        **agent_kwargs,
    )

    return list_objects_agent, classify_agent, decide_agent, verify_agent


def build_graph(session_manager: SessionManager, verbose: bool = False) -> Graph:
    """Wire the 4 nodes into a graph and attach session management (graph-level only)."""
    list_objects_agent, classify_agent, decide_agent, verify_agent = _build_agents(verbose)

    builder = GraphBuilder()
    builder.add_node(list_objects_agent, "list_objects")
    builder.add_node(classify_agent, "classify_objects")
    builder.add_node(decide_agent, "decide_action")
    builder.add_node(verify_agent, "verify_cleanup")

    builder.add_edge("list_objects", "classify_objects")
    builder.add_edge("classify_objects", "decide_action", condition=needs_review)
    builder.add_edge("decide_action", "verify_cleanup")

    builder.set_entry_point("list_objects")
    builder.set_session_manager(session_manager)
    builder.set_max_node_executions(len(builder.nodes))  # strict DAG, no revisits expected

    return builder.build()
