"""harness/config.py: the one bit of actual parsing logic it contains.

Everything else in config.py is a plain `os.environ.get(...)` default, which
isn't worth testing in isolation (and would require reloading the module and
carefully restoring it afterward, since config is read once at import time --
not worth the fragility for a smoke-test layer). PROTECTED_PREFIXES has a
real edge case -- dropping empty entries -- so it gets a direct test via the
extracted _parse_prefix_list helper instead.
"""

from __future__ import annotations

from harness.config import _parse_prefix_list


def test_parses_comma_separated_prefixes() -> None:
    assert _parse_prefix_list("a/,b/,c/") == ["a/", "b/", "c/"]


def test_drops_empty_entries() -> None:
    assert _parse_prefix_list("a/,,b/") == ["a/", "b/"]


def test_empty_string_yields_no_prefixes() -> None:
    assert _parse_prefix_list("") == []
