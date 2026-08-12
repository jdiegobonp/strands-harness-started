# strands-harness-starter

Reference repo for **"Building Your Harness with Strands: 5 Features You Can't Skip."**

An S3 housekeeping bot scans a real (free-tier) S3 bucket, classifies every object as
`safe-to-delete` / `needs-review` / `keep`, deletes the safe ones, and pauses for human approval
on the risky ones — traceable end to end. Defaults to **dry-run**; pass `--live` for real deletes.

## Docs

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — components, the pipeline, the CLI layer, the
  testing architecture.
- [`docs/DECISIONS.md`](docs/DECISIONS.md) — why the non-obvious things are the way they are.
- [`docs/TECH_DEBT.md`](docs/TECH_DEBT.md) — known gaps and shortcuts, and why they're accepted
  for now.
- [`AGENTS.md`](AGENTS.md) — rules for AI agents working in this repo.

These are kept up to date as part of every change — see the rule in `AGENTS.md`.

## Feature → file/function map

| # | Feature | File | Key symbol(s) |
|---|---------|------|----------------|
| 1 | Graph (deterministic flow) | [`harness/graph.py`](harness/graph.py) | `build_graph()`, `needs_review(state)` |
| 2 | Session Management | [`harness/session.py`](harness/session.py) | `build_session_manager(run_id)` |
| 3 | Hooks (guardrail) | [`harness/hooks.py`](harness/hooks.py) | `S3DeleteGuardHook` |
| 4 | Handoffs | [`harness/graph.py`](harness/graph.py) | `decide_agent` (tools include `handoff_to_user`) |
| 5 | Observability | [`main.py`](main.py) | `_setup_observability()` (`StrandsTelemetry`) |

Supporting code: [`harness/tools.py`](harness/tools.py) (`list_s3_objects`, `delete_s3_object`),
[`seed_bucket.py`](seed_bucket.py), [`harness/config.py`](harness/config.py). For how these pieces
connect into a pipeline, see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Setup

Dependencies and the virtualenv are managed by [uv](https://docs.astral.sh/uv/):

```bash
uv sync                 # creates .venv and installs the locked deps from uv.lock
cp .env.example .env    # then edit .env
```

Run any script with `uv run`, e.g. `uv run python main.py`. Configure AWS credentials as usual
(env vars, `~/.aws/credentials`, or an assumed role) for S3 access.

### Model provider

Selected by `MODEL_PROVIDER` in `.env`:

- **`bedrock`** (default) — needs AWS credentials with Bedrock access to `BEDROCK_MODEL_ID`
  (defaults to `global.anthropic.claude-sonnet-4-6`; see `docs/DECISIONS.md` for why it's pinned
  explicitly instead of left to the library default).
- **`ollama`** — runs fully local against [Ollama](https://ollama.com), no AWS/model cost:

  ```bash
  ollama pull llama3.1 && ollama serve   # any tool-calling-capable model works
  ```

  ```bash
  # .env
  MODEL_PROVIDER=ollama
  OLLAMA_HOST=http://localhost:11434
  OLLAMA_MODEL_ID=llama3.1
  ```

### Configuration (env vars, all optional — see `.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `AWS_REGION` | `us-east-1` | Region for both buckets |
| `DEMO_BUCKET` | `strands-harness-demo-bucket` | The "messy" bucket being cleaned |
| `SESSIONS_BUCKET` | same as `DEMO_BUCKET` | Session storage bucket (single-bucket setup by default) |
| `SESSIONS_PREFIX` | `sessions/` | Key prefix for session objects |
| `PROTECTED_PREFIXES` | `protected/,prod-backups/` | Comma-separated prefixes the guard hook blocks |
| `MAX_OBJECT_SIZE_MB` | `50` | Size above which the guard hook blocks a delete |
| `MODEL_PROVIDER` | `bedrock` | `bedrock` or `ollama` — see Model provider above |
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

Sessions bucket (if separate) additionally needs `s3:PutObject`. Both buckets stay well under the
free tier for this demo's handful of KB-sized objects.

## Running it

```bash
uv run python seed_bucket.py && uv run python main.py
```

Dry-run by default (deletes are logged, not executed). Add `--live` to perform real deletions —
you'll be asked to type `yes` to confirm (pass `-y`/`--yes` to skip the prompt, e.g. in CI):

```bash
uv run python main.py --live
```

| Flag | Effect |
|------|--------|
| `--bucket NAME` | Override the target bucket for this run |
| `-v`, `--verbose` | Show each agent's raw streamed output and node ids, raise log level to INFO |
| `--trace` | Print the raw OpenTelemetry span JSON (the Feature 5 audit trail) |
| `-y`, `--yes` | Skip the `--live` confirmation prompt |

Re-running `main.py` reuses `harness/session.py`'s session manager to avoid re-flagging objects
already evaluated in a prior run. For what a run actually looks like (progress lines, the object
listing, the handoff panel, the final summary) and why the CLI is built the way it is, see
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) → CLI layer.

## Testing

```bash
./validate_harness.sh
```

Runs the `tests/` suite (`uv run python -m pytest` under the hood, forwarding any extra args --
e.g. `./validate_harness.sh -k needs_review`). Fully offline. See `AGENTS.md` for the repo rule on
when this must be run.

## Repo layout

```
strands-harness-starter/
├── README.md
├── AGENTS.md              rules for AI agents working in this repo (CLAUDE.md points here)
├── pyproject.toml         deps -- managed with uv (uv sync / uv run)
├── uv.lock
├── .env.example           copy to .env -- see Setup above
├── seed_bucket.py
├── main.py
├── validate_harness.sh    runs the test suite -- see Testing above
├── docs/                  living design docs -- see Docs above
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
