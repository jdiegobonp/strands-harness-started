"""harness/graph.py: build_graph() wiring.

Building the graph never invokes a model -- Agent and OllamaModel construction
are lazy about that (only running the graph would make a real model call).
The real S3SessionManager is *not* lazy though: it does a real S3 GetObject at
construction to check for an existing session, so these tests use
tests.fakes.FakeSessionManager instead to stay offline. These tests validate
the wiring itself: the 4 nodes exist, the edges match the documented
pipeline, the conditional edge is actually gated by needs_review, and the
guardrail hook is attached to decide_action specifically (not the other
nodes).
"""
from __future__ import annotations

from strands.hooks import BeforeToolCallEvent

from harness.graph import build_graph, needs_review
from harness.hooks import S3DeleteGuardHook
from tests.fakes import FakeSessionManager


def _build_test_graph(verbose: bool = False):
    return build_graph(FakeSessionManager(), verbose=verbose)


def test_graph_has_all_four_nodes() -> None:
    graph = _build_test_graph()
    assert set(graph.nodes) == {
        "list_objects",
        "classify_objects",
        "decide_action",
        "verify_cleanup",
    }


def test_entry_point_is_list_objects() -> None:
    graph = _build_test_graph()
    assert {node.node_id for node in graph.entry_points} == {"list_objects"}


def test_edges_match_the_documented_pipeline() -> None:
    graph = _build_test_graph()
    edge_pairs = {(edge.from_node.node_id, edge.to_node.node_id) for edge in graph.edges}
    assert edge_pairs == {
        ("list_objects", "classify_objects"),
        ("classify_objects", "decide_action"),
        ("decide_action", "verify_cleanup"),
    }


def test_classify_to_decide_edge_is_gated_by_needs_review() -> None:
    graph = _build_test_graph()
    edge = next(
        e
        for e in graph.edges
        if e.from_node.node_id == "classify_objects" and e.to_node.node_id == "decide_action"
    )
    assert edge.condition is needs_review


def test_other_edges_are_unconditional() -> None:
    graph = _build_test_graph()
    for edge in graph.edges:
        if edge.from_node.node_id == "classify_objects":
            continue
        assert edge.condition is None


def test_decide_action_has_the_expected_tools() -> None:
    graph = _build_test_graph()
    decide_agent = graph.nodes["decide_action"].executor
    assert set(decide_agent.tool_names) == {"delete_s3_object", "handoff_to_user"}


def test_scan_and_verify_nodes_only_have_list_s3_objects() -> None:
    graph = _build_test_graph()
    for node_id in ("list_objects", "verify_cleanup"):
        agent = graph.nodes[node_id].executor
        assert set(agent.tool_names) == {"list_s3_objects"}


def test_guardrail_hook_is_wired_to_decide_action_only() -> None:
    graph = _build_test_graph()
    probe_event = BeforeToolCallEvent(
        agent=None,  # type: ignore[arg-type]
        selected_tool=None,
        tool_use={"toolUseId": "probe", "name": "delete_s3_object", "input": {"key": "x"}},
        invocation_state={},
    )
    for node_id in ("list_objects", "classify_objects", "decide_action", "verify_cleanup"):
        agent = graph.nodes[node_id].executor
        callbacks = list(agent.hooks.get_callbacks_for(probe_event))
        has_guard = any(isinstance(getattr(cb, "__self__", None), S3DeleteGuardHook) for cb in callbacks)
        assert has_guard == (node_id == "decide_action"), node_id


def test_verbose_flag_leaves_wiring_unchanged() -> None:
    """--verbose only re-enables the default callback_handler; it must not
    change which nodes/edges/tools/hooks are wired up."""
    graph = _build_test_graph(verbose=True)
    assert set(graph.nodes) == {
        "list_objects",
        "classify_objects",
        "decide_action",
        "verify_cleanup",
    }
