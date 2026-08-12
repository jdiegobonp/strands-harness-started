# strands-harness-starter

Reference repo for **"Building Your Harness with Strands: 5 Features You Can't Skip."**

An S3 housekeeping bot scans a real (free-tier) S3 bucket, classifies every object as
`safe-to-delete` / `needs-review` / `keep`, deletes the safe ones, and pauses for human approval
on the risky ones — traceable end to end. Defaults to **dry-run**; pass `--live` for real deletes.

## Feature → file/function map

| # | Feature | File | Key symbol(s) |
|---|---------|------|----------------|
| 1 | Graph (deterministic flow) | [`harness/graph.py`](harness/graph.py) | `build_graph()`, `needs_review(state)` |
| 2 | Session Management | [`harness/session.py`](harness/session.py) | `build_session_manager(run_id)` |
| 3 | Hooks (guardrail) | [`harness/hooks.py`](harness/hooks.py) | `S3DeleteGuardHook` |
| 4 | Handoffs | [`harness/graph.py`](harness/graph.py) | `decide_agent` (tools include `handoff_to_user`) |
| 5 | Observability | [`main.py`](main.py) | `_setup_observability()` (`StrandsTelemetry`) |

Supporting code: [`harness/tools.py`](harness/tools.py) (`list_s3_objects`, `delete_s3_object`),
[`seed_bucket.py`](seed_bucket.py), [`harness/config.py`](harness/config.py).

## Architecture

```
seed_bucket.py                      creates the demo bucket + mock objects
        │
        ▼
main.py --live?                     arms the OTel console exporter first   (Feature 5)
        │
        ▼
harness/graph.py: build_graph()
        │
        GraphBuilder()
        ├─ add_node(list_objects_agent,   "list_objects")
        ├─ add_node(classify_agent,       "classify_objects")
        ├─ add_node(decide_agent,         "decide_action")     tools: delete_s3_object, handoff_to_user
        │                                                      hooks: [S3DeleteGuardHook(...)]      (Feature 3)
        ├─ add_node(verify_agent,         "verify_cleanup")
        │
        ├─ add_edge("list_objects", "classify_objects")
        ├─ add_edge("classify_objects", "decide_action", condition=needs_review)   (Feature 1)
        ├─ add_edge("decide_action", "verify_cleanup")
        ├─ set_entry_point("list_objects")
        └─ set_session_manager(session_manager)                                    (Feature 2)
```

- **`needs_review`** gates whether `decide_action` runs at all: if classification finds nothing
  but `keep`, the run ends after `classify_objects` — there's nothing to delete or hand off.
- **`decide_action`** is the single node that both deletes safe objects and escalates risky ones.
  `S3DeleteGuardHook` cancels any `delete_s3_object` call against a protected prefix or an
  oversized object *before* it executes — the real guardrail, not a prompt instruction. When a
  delete is blocked, or classification was `needs-review`, the agent calls `handoff_to_user`
  (Feature 4) with full context instead of retrying.
- **Session management** attaches to the graph only, via `GraphBuilder.set_session_manager(...)`
  before `.build()` — not to any individual node agent (Strands raises `ValueError` if both are
  set). It persists which objects were evaluated, so re-running the bot against the same bucket
  doesn't re-flag or re-delete objects a prior run already handled.

> **API note**: an earlier draft of this design sketched `Graph(agents={...},
> session_manager=session_manager)`. That doesn't match the real `Graph.__init__(nodes, edges,
> entry_points, session_manager=None, ...)` signature. The correct call, used throughout this
> repo, is `GraphBuilder.set_session_manager(...)` before `.build()`.

## Setup

Dependencies and the virtualenv are managed by [uv](https://docs.astral.sh/uv/):

```bash
uv sync                 # creates .venv and installs the locked deps from uv.lock
cp .env.example .env    # then edit .env
```

Run any script with `uv run` so it picks up `.venv` automatically, e.g. `uv run python main.py`
(used throughout this README). No manual `venv`/`pip` steps needed.

`.env` is loaded automatically (`harness/config.py` calls `python-dotenv`'s `load_dotenv()`
before reading any setting), so everything below can be set there instead of the shell.

Configure AWS credentials as usual (env vars, `~/.aws/credentials`, or an assumed role) for S3
access, and pick a model provider -- see below.

### Model provider

Every agent shares one model, selected by `MODEL_PROVIDER` in `.env` (`harness/graph.py`,
`_build_model()`):

- **`bedrock`** (default) -- uses `strands-agents`' `BedrockModel` with `model_id` pinned to
  `BEDROCK_MODEL_ID` (defaults to `global.anthropic.claude-sonnet-4-6`) rather than left to the
  library's own default, which is explicitly "subject to change". Needs AWS credentials with
  Bedrock model access to that model in `AWS_REGION`.
- **`ollama`** -- runs fully local against [Ollama](https://ollama.com), no model cost and no
  extra AWS permissions beyond S3. Requires:

  ```bash
  ollama pull llama3.1     # or any tool-calling-capable model
  ollama serve              # if not already running
  ```

  Then in `.env`:

  ```bash
  MODEL_PROVIDER=ollama
  OLLAMA_HOST=http://localhost:11434
  OLLAMA_MODEL_ID=llama3.1
  ```

  `strands-agents[ollama]` (in `pyproject.toml`) pulls in the `ollama` Python client this needs.

### Configuration (env vars, all optional -- see `.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `AWS_REGION` | `us-east-1` | Region for both buckets |
| `DEMO_BUCKET` | `strands-harness-demo-bucket` | The "messy" bucket being cleaned |
| `SESSIONS_BUCKET` | same as `DEMO_BUCKET` | Session storage bucket (single-bucket setup by default) |
| `SESSIONS_PREFIX` | `sessions/` | Key prefix for session objects |
| `PROTECTED_PREFIXES` | `protected/,prod-backups/` | Comma-separated prefixes the guard hook blocks |
| `MAX_OBJECT_SIZE_MB` | `50` | Size above which the guard hook blocks a delete |
| `MODEL_PROVIDER` | `bedrock` | `bedrock` or `ollama` -- see Model provider above |
| `BEDROCK_MODEL_ID` | `global.anthropic.claude-sonnet-4-6` | Used only when `MODEL_PROVIDER=bedrock` |
| `OLLAMA_HOST` | `http://localhost:11434` | Used only when `MODEL_PROVIDER=ollama` |
| `OLLAMA_MODEL_ID` | `llama3.1` | Used only when `MODEL_PROVIDER=ollama` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | unset | If set, also exports traces via OTLP (e.g. to an ADOT collector) |

### IAM

Minimal policy for the identity running the bot (demo bucket):

```json
{
  "Effect": "Allow",
  "Action": ["s3:ListBucket", "s3:GetObject", "s3:GetObjectTagging", "s3:PutObjectTagging", "s3:DeleteObject"],
  "Resource": ["arn:aws:s3:::<bucket>", "arn:aws:s3:::<bucket>/*"]
}
```

Sessions bucket (if separate from the demo bucket) additionally needs `s3:PutObject`.

Both buckets stay well under the free tier (5GB storage, 20k GET, 2k PUT/month) — this demo uses
a handful of KB-sized objects.

## Running it

```bash
uv run python seed_bucket.py && uv run python main.py
```

Dry-run by default: deletes are logged (`[DRY-RUN] would delete s3://...`) but not executed. Add
`--live` to perform real deletions -- you'll be asked to type `yes` to confirm before anything
runs (pass `-y`/`--yes` to skip the prompt, e.g. in CI):

```bash
uv run python main.py --live
```

Other flags:

| Flag | Effect |
|------|--------|
| `--bucket NAME` | Override the target bucket for this run |
| `-v`, `--verbose` | Show each agent's raw streamed output and node ids, raise log level to INFO |
| `--trace` | Print the raw OpenTelemetry span JSON (the Feature 5 audit trail) |
| `-y`, `--yes` | Skip the `--live` confirmation prompt |

Re-running `main.py` reuses `harness/session.py`'s session manager to avoid re-flagging objects
already evaluated in a prior run.

### Sample output

By default `main.py` prints a compact progress line per node, an `ls -la`-style listing after the
scan, and a final summary -- the raw OTel spans stay out of the way unless you pass `--trace`:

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
the underlying spans -- each carries the tool name, its input/output (including the object key),
and, for model-invocation spans, token usage, forming the full audit trail this harness is built
to produce.

## Testing

```bash
./validate_harness.sh
```

Runs the `tests/` suite (`uv run python -m pytest` under the hood, forwarding any extra args --
e.g. `./validate_harness.sh -k needs_review`). Fully offline: no AWS credentials or running Ollama server
needed. See `AGENTS.md` for the repo rule on when this must be run.

## Documentation

`docs/` holds the living design docs, kept up to date as part of every change (see the rule in
`AGENTS.md`):

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) -- components, the pipeline, the CLI layer, the
  testing architecture.
- [`docs/DECISIONS.md`](docs/DECISIONS.md) -- a dated log of non-obvious technical decisions and
  why they were made.
- [`docs/TECH_DEBT.md`](docs/TECH_DEBT.md) -- known gaps and shortcuts, and why they're accepted
  for now.

## Repo layout

```
strands-harness-starter/
├── README.md
├── AGENTS.md              rules for AI agents working in this repo (CLAUDE.md points here)
├── pyproject.toml         deps -- managed with uv (uv sync / uv run)
├── uv.lock
├── .env.example           copy to .env -- see Setup below
├── seed_bucket.py
├── main.py
├── validate_harness.sh                runs the test suite -- see Testing above
├── docs/                  living design docs -- see Documentation above
│   ├── ARCHITECTURE.md
│   ├── DECISIONS.md
│   └── TECH_DEBT.md
├── harness/
│   ├── config.py           env-driven settings, incl. MODEL_PROVIDER
│   ├── tools.py             list_s3_objects, delete_s3_object
│   ├── hooks.py               S3DeleteGuardHook
│   ├── session.py               build_session_manager
│   └── graph.py                  agents, needs_review, build_graph, _build_model
└── tests/                 harness smoke/integration tests -- see Testing above
```
