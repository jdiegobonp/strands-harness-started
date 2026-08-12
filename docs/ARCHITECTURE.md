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
- Full architecture narrative, sample CLI output, and the env var reference live in `README.md`;
  this file is the map, that one is the walkthrough.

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

## Testing architecture

`tests/` holds harness **smoke/integration tests**: they build the real `Graph` (with a
`FakeSessionManager` in place of the real S3-backed one, since the real one makes an S3
`GetObject` call at construction time) and assert on its wiring, exercise `S3DeleteGuardHook` and
`needs_review` directly, and exercise `harness/tools.py` against a fake boto3 client. Nothing
here needs live AWS credentials or a running Ollama server. `./validate_harness.sh` is the
required entry point — see `AGENTS.md`.

Fine-grained unit tests are not yet implemented (see `docs/TECH_DEBT.md`).
