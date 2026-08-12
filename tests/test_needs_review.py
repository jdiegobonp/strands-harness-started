"""harness/graph.py: needs_review() gates the classify_objects -> decide_action
conditional edge. Getting this wrong either skips decide_action when there's
real work to do, or runs it needlessly when everything is already safe.
"""
from __future__ import annotations

from types import SimpleNamespace

from harness.graph import ClassificationResult, ObjectClassification, needs_review


def _state_with_classifications(*classifications: str):
    output = ClassificationResult(
        objects=[
            ObjectClassification(key=f"key-{i}", classification=c, reason="test")
            for i, c in enumerate(classifications)
        ]
    )
    node_result = SimpleNamespace(result=SimpleNamespace(structured_output=output))
    return SimpleNamespace(results={"classify_objects": node_result})


def test_true_when_any_object_needs_a_decision() -> None:
    state = _state_with_classifications("keep", "safe-to-delete", "keep")
    assert needs_review(state) is True


def test_true_when_needs_review_present() -> None:
    state = _state_with_classifications("keep", "needs-review")
    assert needs_review(state) is True


def test_false_when_everything_is_keep() -> None:
    state = _state_with_classifications("keep", "keep", "keep")
    assert needs_review(state) is False


def test_false_when_classify_objects_has_not_run_yet() -> None:
    state = SimpleNamespace(results={})
    assert needs_review(state) is False


def test_false_when_structured_output_is_missing_or_wrong_type() -> None:
    node_result = SimpleNamespace(result=SimpleNamespace(structured_output=None))
    state = SimpleNamespace(results={"classify_objects": node_result})
    assert needs_review(state) is False
