# Technical Decisions

A running log of non-obvious technical decisions and the reasoning behind them, newest first. If
the code alone doesn't explain *why* something is the way it is, it belongs here — see the rule
in `AGENTS.md` for when to add an entry.

## Entry format

```
## YYYY-MM-DD — Short title

**Decision:** what was decided.
**Why:** the reasoning / what problem it solves.
**Alternatives considered:** (optional) what else was on the table and why it lost.
**Status:** Accepted | Superseded by <link/entry> | Reverted
```

---

## 2026-08-11 — Pin `astral-sh/setup-uv` to the exact tag `v9.0.0`, not the moving `v9`

**Decision:** `.github/workflows/ci.yml` references `astral-sh/setup-uv@v9.0.0` instead of a
moving major-version tag like `@v9`.
**Why:** The first CI run on this repo failed immediately with `Unable to resolve action
astral-sh/setup-uv@v9, unable to find version v9`. `astral-sh/setup-uv`'s latest release at the
time was `v9.0.0`, but the maintainers' moving major-version tags (used for auto-updating within
a major version, the usual GitHub Actions convention) only went up to `v7` — `v9.0.0` existed
solely as an exact tag, not yet aliased by a `v9` tag. Same risk applies to any third-party
action: a version that resolves via the API's "latest release" isn't guaranteed to have a
corresponding moving major tag. `actions/checkout@v7` was checked and does have a valid moving
`v7` tag, so it was left as-is.
**Status:** Accepted.

## 2026-08-11 — GitHub Actions CI: scoped ruff selection, one-time reformat, single job

**Decision:** Added `.github/workflows/ci.yml` — a single job running on `push` to `main` and on
every `pull_request`: `actions/checkout` → `astral-sh/setup-uv` (cache enabled, auto-detects the
new `.python-version` pin of `3.12`) → `uv sync --locked` → `uv run ruff check .` →
`uv run ruff format --check .` → `./validate_harness.sh`. Added `ruff` to the `dev` dependency
group with a deliberately scoped `[tool.ruff.lint]` selection (`E`, `F`, `I`, `UP` — pycodestyle
errors, pyflakes, import sorting, pyupgrade) and `line-length = 120`. As part of the same change,
ran `ruff format .` and `ruff check --fix .` once across the whole repo so CI starts green.
**Why:** This resolves the `docs/TECH_DEBT.md` entry that tracked `./validate_harness.sh` having
no automated enforcement — a change could break tests and still land if the rule was skipped.
Ruff's unscoped default rule categories (which include flake8-blind-except, flake8-simplify, and
pylint) flag 8 issues out of the box, two of which are intentional, already-documented design:
the top-level `except Exception` boundary in `main.py` and the best-effort tag lookup in
`harness/tools.py`. Enabling those categories would create permanent lint noise against
deliberate patterns, so the selection is scoped to rule families with no such conflicts. A single
job (not split lint/test jobs) was chosen because every step here runs in a few seconds — parallel
jobs would only double the fixed checkout/setup/sync overhead for no real time savings on a repo
this size. The one-time reformat (16 of 23 files, whitespace/import-wrapping only, confirmed
behavior-neutral by re-running `./validate_harness.sh` afterward) was done now rather than
deferred, so the format-check step doesn't start CI red on day one.
**Alternatives considered:** Ruff's unscoped defaults (rejected — conflicts with intentional
patterns, see above). Splitting into parallel `lint`/`test` jobs (rejected for now — negligible
time savings at this repo's size; a trivial follow-up if that changes). `mypy` for type checking
(not included — the codebase has never been type-checked and adding it would mean either fixing
an unknown number of findings or suppressing them, out of scope for this change; noted as a
possible future addition, not a rejected one). `gitleaks`/secret scanning (not included — `.env`
is already gitignored and there's no history of committed secrets to scan for; would add a tool
with its own config/false-positive surface for a problem this repo doesn't currently have).
**Status:** Accepted.

## 2026-08-11 — Add `opentelemetry-exporter-otlp-proto-http` as an explicit dependency

**Decision:** Added `opentelemetry-exporter-otlp-proto-http` to `pyproject.toml`. It's what
`strands.telemetry.StrandsTelemetry.setup_otlp_exporter()` imports, but nothing in the dependency
tree (`strands-agents`, `strands-agents-tools`) pulled it in transitively.
**Why:** Manually testing the `OTEL_EXPORTER_OTLP_ENDPOINT` path against a local Jaeger container
(see README → Testing OTLP export locally) surfaced a `ModuleNotFoundError` on
`opentelemetry.exporter` — swallowed silently by `setup_otlp_exporter()`'s own `try/except`, so it
never crashed, it just never exported anything. Without this dependency, setting
`OTEL_EXPORTER_OTLP_ENDPOINT` had no effect.
**Status:** Accepted.

## 2026-08-11 — `docs/` as living documentation, enforced by repo rule

**Decision:** Added `docs/ARCHITECTURE.md`, `docs/DECISIONS.md` (this file), and
`docs/TECH_DEBT.md`. `AGENTS.md` requires all three to be reviewed and updated as part of any
change that affects them.
**Why:** Without an explicit rule, architecture/decision docs rot the moment they're written.
Tying the update to the same "finish a change" checkpoint as `./validate_harness.sh` keeps it from
being a separate, skippable step.
**Status:** Accepted.

## 2026-08-11 — `AGENTS.md` deduplicated against `README.md`

**Decision:** `AGENTS.md` no longer restates the project pitch, the full repo-layout tree, the
"Running it" commands, or the testing mechanics — all of that lives only in `README.md` now.
`AGENTS.md` keeps only agent-behavioral rules `README.md` doesn't (and shouldn't) state.
**Why:** The two files had drifted into saying the same things with slightly different wording,
which is exactly the kind of doc rot this decisions log exists to avoid. One fact, one file.
**Status:** Accepted.

## 2026-08-11 — `validate_harness.sh` as the single required test entry point

**Decision:** Added `validate_harness.sh` (initially named `test.sh`, renamed for clarity) wrapping
`uv run python -m pytest`. `AGENTS.md` requires it to be run — and pass — before starting any work
in the repo and again after finishing a feature/change.
**Why:** `uv run pytest` (the bare console script) does not add the repo root to `sys.path`, so
`harness` fails to import — only `python -m pytest` does. A wrapper script means nobody has to
remember that gotcha, and a named script gives the "must pass before/after" rule something
concrete to point at.
**Status:** Accepted.

## 2026-08-11 — Test strategy: smoke/integration tests now, unit tests deferred

**Decision:** `tests/` currently covers graph wiring (`build_graph()` structure), guardrail hook
behavior (`S3DeleteGuardHook`), the conditional-edge gate (`needs_review`), S3 tool behavior in
dry-run (`harness/tools.py`), and a CLI argument-parsing smoke test — all offline, no real AWS or
model calls. Fine-grained unit tests of individual functions were explicitly deferred to a later
pass.
**Why:** Explicit product decision (not a technical constraint) — validate that the harness is
wired together correctly first; add exhaustive per-function coverage later. Recorded here so the
gap in `docs/TECH_DEBT.md` isn't mistaken for an oversight.
**Alternatives considered:** Full unit test suite up front — deferred, not rejected.
**Status:** Accepted (see `docs/TECH_DEBT.md` for the follow-up).

## 2026-08-11 — `FakeSessionManager` instead of the real `S3SessionManager` in tests

**Decision:** Structural graph tests use a minimal in-memory `SessionManager` subclass
(`tests/fakes.py`) instead of `harness.session.build_session_manager(...)`.
**Why:** Discovered while writing the tests: `S3SessionManager.__init__` makes a real S3
`GetObject` call (via `read_session`) to check for an existing session — it is *not* lazy the way
`OllamaModel`/`BedrockModel` construction is. Using the real one would have made "offline,
deterministic tests" (the stated bar for `tests/`) impossible without mocking boto3 at the
session-manager layer, which is more invasive than a small fake.
**Status:** Accepted.

## 2026-08-11 — `BEDROCK_MODEL_ID` pinned explicitly via `.env`, not left to the library default

**Decision:** `harness/config.py` reads `BEDROCK_MODEL_ID` (default
`global.anthropic.claude-sonnet-4-6`), and `harness/graph.py`'s `_build_model()` always passes an
explicit `model_id` to `BedrockModel(...)` for both providers.
**Why:** Previously, the `bedrock` branch returned `None` and let `Agent` fall back to
`BedrockModel()`'s own default model ID — which the `strands-agents` library itself documents as
"subject to change" (`strands.models.bedrock.DEFAULT_BEDROCK_MODEL_ID`). A `strands-agents`
version bump could silently switch which model every agent uses. Pinning it via `.env` makes the
model in use visible and stable across upgrades, matching how `OLLAMA_MODEL_ID` already worked for
the Ollama path.
**Status:** Accepted.

## 2026-08-11 — CLI: raw OTel span dump moved behind `--trace`

**Decision:** `main.py`'s console span exporter (Feature 5 / Observability) is now opt-in via
`--trace` instead of on by default.
**Why:** The raw per-span JSON dump (one block per model/tool call) drowned out every other piece
of CLI output the moment it was enabled — including the new progress lines and final summary. It's
still the full audit trail the article's Feature 5 demonstrates; it just isn't the default view.
**Status:** Accepted.

## 2026-08-11 — CLI: agents run silent by default (`callback_handler=None`)

**Decision:** Every `Agent` built in `harness/graph.py`'s `_build_agents()` is constructed with
`callback_handler=None` unless `--verbose` is passed.
**Why:** Strands' default `PrintingCallbackHandler` streams an agent's raw text/tool-call events
straight to stdout. That collided visually with `main.py`'s own progress rendering (a node's raw
markdown response would run directly into the next progress line with no separation). Silencing it
by default and driving all terminal output from `main.py` alone fixed that; `--verbose` restores
the raw transcript for debugging.
**Status:** Accepted. See `docs/ARCHITECTURE.md` → CLI layer.

## 2026-08-11 — CLI: bucket scan rendered as `ls -la`-style listing, not model prose

**Decision:** Added `harness.tools.get_last_listing()` and a `main.py`-side renderer that prints
the cached object listing (key, size, storage class, last-modified, tags) in a plain columnar
format after the `list_objects` node finishes, instead of printing that node's own (markdown
table) response.
**Why:** The `list_objects` agent's own text response is free-form model output — its formatting
varies run to run and reads like a chat reply, not a scan result. A deterministic, script-rendered
listing is both more readable and more consistent.
**Status:** Accepted.

## 2026-08-11 — CLI: `--live` requires interactive confirmation by default

**Decision:** `main.py` prompts for a typed `yes` before a `--live` run proceeds, unless `-y`/
`--yes` is also passed.
**Why:** `--live` performs real, irreversible S3 deletions. A single flag with no confirmation was
one typo away from an unintended run; the guardrail hook (`S3DeleteGuardHook`) protects specific
objects, but nothing previously protected against running live by accident. `-y`/`--yes` keeps
scripted/CI usage unblocked.
**Status:** Accepted.

## 2026-08-11 — `S3DeleteGuardHook` as a `BeforeToolCallEvent` hook, not a prompt instruction

**Decision:** Unsafe `delete_s3_object` calls (protected prefix, oversized object) are cancelled by
a hook registered on `decide_action`'s `Agent`, before the tool executes — not by instructing the
model in its system prompt to avoid them.
**Why:** This is the core thesis of the "Hooks" feature the repo demonstrates: a model can be told
not to do something and still do it. A hook that inspects and cancels the tool call is enforced by
code, not by the model choosing to comply.
**Status:** Accepted. See `harness/hooks.py`.

## 2026-08-11 — Session manager attached to the `Graph`, never to individual node `Agent`s

**Decision:** `build_session_manager(...)` is passed to `GraphBuilder.set_session_manager(...)`
only. No individual agent in `_build_agents()` receives a `session_manager`.
**Why:** Strands raises `ValueError` if both the graph and a node agent have a session manager
configured — this isn't a style preference, it's a hard constraint. Documented here so it isn't
"fixed" by accident later.
**Status:** Accepted. See `harness/session.py`.

## 2026-08-11 — Deterministic `Graph` with one conditional edge, not a single freeform agent

**Decision:** The pipeline is 4 fixed nodes (`list_objects` → `classify_objects` →
[`decide_action` if `needs_review`] → `verify_cleanup`) wired via `GraphBuilder`, rather than one
agent looping freely over tools until it decides it's done.
**Why:** This is the core thesis of the "Graph" feature the repo demonstrates: the *shape* of the
pipeline should be code, not something the model re-derives (and can get wrong) on every run. The
one dynamic decision point (`needs_review`) is isolated to a single, testable, pure function.
**Status:** Accepted. See `harness/graph.py`.

## 2026-08-11 — `GraphBuilder.set_session_manager(...)`, not `Graph(session_manager=...)`

**Decision:** Session management is wired via `GraphBuilder.set_session_manager(session_manager)`
before `.build()`, as shown in `harness/graph.py`'s `build_graph()`.
**Why:** An earlier design sketch for this repo used `Graph(agents={...},
session_manager=session_manager)` directly. That doesn't match the real
`Graph.__init__(nodes, edges, entry_points, session_manager=None, ...)` signature — `Graph` is
built by `GraphBuilder`, not constructed directly with a dict of agents. Recorded here so the
correct pattern doesn't get "fixed" back to the sketched-but-wrong one.
**Status:** Accepted. See `docs/ARCHITECTURE.md` → The pipeline.
