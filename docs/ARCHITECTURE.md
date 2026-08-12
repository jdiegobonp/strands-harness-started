# Architecture

> Keep this current. Whenever a change alters the pipeline, a component's responsibility, or how
> pieces connect, update this file as part of that change — see the rule in `AGENTS.md`.

## What it is

An S3 housekeeping bot: scans a bucket, classifies every object as `safe-to-delete` /
`needs-review` / `keep`, deletes the safe ones (behind a guardrail hook), hands off the risky ones
to a human, and verifies the outcome. Built as a reference implementation of 5 Strands Agents SDK
features — see `README.md` for the feature → file map and the pitch.

## Components

```
seed_bucket.py                creates the demo bucket + mock objects (setup only, not in the
                               request path)

main.py                       CLI entry point. Owns ALL terminal output -- argument parsing,
                               the --live confirmation prompt, observability setup, progress
                               rendering (via graph hooks), the final summary, and error
                               handling. No other module talks to the terminal.

harness/config.py             Env-driven settings, read once at import time (load_dotenv()).
                               Single source of truth for bucket names, model provider/IDs,
                               guardrail parameters. main.py mutates specific attributes at
                               runtime for CLI overrides (DRY_RUN, DEMO_BUCKET) rather than
                               introducing a second config path.

harness/tools.py              The two tools agents call: list_s3_objects, delete_s3_object.
                               delete_s3_object is dry-run by default (config.DRY_RUN).
                               list_s3_objects populates a module-level cache
                               (_LAST_LISTING) keyed by object key, which the guardrail hook
                               reads to check object size without a second S3 call.

harness/hooks.py              S3DeleteGuardHook: a BeforeToolCallEvent hook that cancels any
                               delete_s3_object call against a protected prefix or an
                               oversized object BEFORE it executes. This is the real
                               guardrail -- not a prompt instruction the model could ignore.

harness/session.py            build_session_manager(run_id) -> S3SessionManager. Persists
                               graph state to S3 so re-running against the same bucket doesn't
                               re-flag or re-delete objects a prior run already handled.

harness/graph.py               _build_model(), _build_agents(), build_graph(). Wires the 4
                               agents into a Strands Graph with one conditional edge.
```

## The pipeline

```
seed_bucket.py
      │
      ▼
main.py --live?              confirmation prompt if --live, then arms observability (Feature 5)
      │
      ▼
harness/graph.py: build_graph()
      │
      GraphBuilder()
      ├─ add_node(list_objects_agent,   "list_objects")      tools: list_s3_objects
      ├─ add_node(classify_agent,       "classify_objects")  structured_output: ClassificationResult
      ├─ add_node(decide_agent,         "decide_action")     tools: delete_s3_object, handoff_to_user
      │                                                      hooks: [S3DeleteGuardHook(...)]  (Feature 3)
      ├─ add_node(verify_agent,         "verify_cleanup")    tools: list_s3_objects
      │
      ├─ add_edge("list_objects", "classify_objects")
      ├─ add_edge("classify_objects", "decide_action", condition=needs_review)  (Feature 1)
      ├─ add_edge("decide_action", "verify_cleanup")
      ├─ set_entry_point("list_objects")
      └─ set_session_manager(session_manager)                                  (Feature 2)
```

- **`needs_review`** gates whether `decide_action` runs at all. If classification finds nothing
  but `keep`, the run ends after `classify_objects`.
- **`decide_action`** is the only node that mutates state (deletes) or escalates (handoff). Every
  `delete_s3_object` call passes through `S3DeleteGuardHook` first.
- **Session management** attaches to the `Graph` only, never to an individual node `Agent` —
  Strands raises `ValueError` if both are set.

> **API note**: an earlier draft of this design sketched `Graph(agents={...},
> session_manager=session_manager)`. That doesn't match the real `Graph.__init__(nodes, edges,
> entry_points, session_manager=None, ...)` signature. The correct call, used throughout this
> repo, is `GraphBuilder.set_session_manager(...)` before `.build()`. See `docs/DECISIONS.md`.

## CLI layer (`main.py`)

`main.py` is the only place in the codebase that prints to the terminal or reads stdin. This is
deliberate, not incidental:

- Every `Agent` in `harness/graph.py` is built with `callback_handler=None` by default, so its
  internal streaming output can't collide with `main.py`'s own rendering. `--verbose` re-enables
  the default callback handler for debugging.
- Progress is rendered by hooking `BeforeNodeCallEvent`/`AfterNodeCallEvent` on the `Graph`
  instance (`main.py`'s `_attach_progress`), not by parsing agent output.
- The initial bucket scan is rendered as a plain `ls -la`-style listing, built from
  `harness.tools.get_last_listing()` (the same cache the guardrail hook reads), instead of letting
  a model's own prose/markdown through.
- The OTel console span dump (raw JSON, one span per model/tool call) is opt-in via `--trace` --
  it's the full audit trail, but too noisy to be the default.
- Failures from the graph run are caught at the top level and rendered as a styled panel with the
  root cause, instead of a raw Python traceback; `--verbose` still shows the full traceback.

By default `main.py` prints a compact progress line per node, an `ls -la`-style listing after the
scan, and a final summary — the raw OTel spans stay out of the way unless you pass `--trace`:

```
╭──────────────── S3 Housekeeping Bot ────────────────╮
│ Run 4f2a9c1e -- DRY-RUN                              │
│ Bucket: strands-harness-demo-bucket                  │
╰───────────────────────────────────────────────────────╯
▶ Scanning bucket
✓ Scanning bucket (7.7s)
  STANDARD      18B  Jan 03 09:14  logs/2023-01-03-access.log
  STANDARD      20B  Jan 04 11:02  prod-backups/2026-08-01-full-backup.sql  {retention=protected}
  STANDARD      20B  Jan 04 11:02  protected/customer-master-list.csv  {retention=protected}
  ...
▶ Classifying objects
✓ Classifying objects (4.5s)
▶ Deciding & acting
🤝 AGENT REQUESTING USER HANDOFF
...
✓ Deciding & acting (12.1s)
▶ Verifying cleanup
✓ Verifying cleanup (6.3s)

                 Run summary
┌──────────────────┬──────────────────────────────────┐
│ Status            │ Status.COMPLETED                 │
│ Nodes completed   │ 4/4                               │
│ Execution order   │ list_objects → classify_objects → │
│                   │ decide_action → verify_cleanup    │
└──────────────────┴──────────────────────────────────┘
╭────────────────────── Final audit ──────────────────────╮
│ ...rendered markdown from verify_agent's report...       │
╰────────────────────────────────────────────────────────╯
```

The handoff panel (🤝) comes from `strands_tools.handoff_to_user` and pauses for real terminal
input; the progress lines and listing come from `main.py`'s own hooks into the graph
(`BeforeNodeCallEvent`/`AfterNodeCallEvent`), independent of tracing. Pass `--trace` to also see
the underlying spans — each carries the tool name, its input/output (including the object key),
and, for model-invocation spans, token usage, forming the full audit trail this harness is built
to produce.

## Testing architecture

`tests/` holds harness **smoke/integration tests**: they build the real `Graph` (with a
`FakeSessionManager` in place of the real S3-backed one, since the real one makes an S3
`GetObject` call at construction time) and assert on its wiring, exercise `S3DeleteGuardHook` and
`needs_review` directly, and exercise `harness/tools.py` against a fake boto3 client. Nothing
here needs live AWS credentials or a running Ollama server. `./validate_harness.sh` is the
required entry point — see `AGENTS.md`.

CI (`.github/workflows/ci.yml`) runs on every push to `main` and every pull request: `ruff check`,
`ruff format --check`, then `./validate_harness.sh`. It needs no repository secrets — the test
suite is fully offline. See `docs/DECISIONS.md` for the ruff rule-selection rationale.

Fine-grained unit tests are not yet implemented (see `docs/TECH_DEBT.md`).
