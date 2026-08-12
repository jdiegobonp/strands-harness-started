# AGENTS.md

Rules for any AI agent (Claude Code, Codex, etc.) working in this repo. This is the single
source of truth for agent behavior — other agent config files (e.g. `CLAUDE.md`) point here
instead of duplicating it.

For the project pitch, architecture, setup, running it, and the full repo layout, see
`README.md` — this file only covers what `README.md` doesn't: rules for how an agent should
work in this codebase.

## Start here

Before doing anything else in this repo — before exploring the code, planning a change, or
editing anything — read all three files in `docs/`:

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — components, the pipeline, the CLI layer, the
  testing architecture.
- [`docs/DECISIONS.md`](docs/DECISIONS.md) — why the non-obvious things are the way they are.
  Treat entries here as settled unless the user asks to revisit one; don't silently
  re-litigate or reverse a logged decision.
- [`docs/TECH_DEBT.md`](docs/TECH_DEBT.md) — known gaps that are accepted, not accidental. If a
  task looks like it's fixing one of these, it's expected work, not a sign something's broken.

These carry project context the code alone won't give you. Re-read them whenever a task touches
an area you haven't worked in yet this session, not just once at the start.

## Ground rules

- **Run `./validate_harness.sh` before starting any work in this repo, and again after finishing
  any feature or change.** All tests must pass both times. Running it up front catches a broken
  starting point before you attribute failures to your own change; running it after confirms you
  didn't break anything. If a test fails after your change and the failure is expected (you
  deliberately changed behavior a test asserts on), update that test as part of the same change —
  don't leave `./validate_harness.sh` failing.
- **Update `docs/` as part of finishing any feature or change, not as a follow-up.** Before
  considering a change done, check all three files and update whichever apply:
  - `docs/ARCHITECTURE.md` — if the change adds/removes a component, changes the pipeline shape,
    changes what talks to the terminal, or changes how a piece connects to another.
  - `docs/DECISIONS.md` — if the change makes a non-obvious technical choice (a new dependency, a
    pattern picked over an alternative, a workaround for a library quirk). Append an entry, don't
    edit past ones — follow the format at the top of that file.
  - `docs/TECH_DEBT.md` — if the change knowingly leaves a gap, a shortcut, or defers something.
    Also remove an entry here (and log why in `docs/DECISIONS.md`) whenever a change pays one off.
  A change that alters behavior without a corresponding docs update is not finished.
- **Dry-run is the safe default.** `config.DRY_RUN` gates real deletes in `harness/tools.py`.
  Never flip that default, and never add a code path that deletes S3 objects without going
  through `delete_s3_object` (so the dry-run gate and `S3DeleteGuardHook` both still apply).
- **Don't weaken or bypass `S3DeleteGuardHook`** (`harness/hooks.py`). It blocks deletes under
  `PROTECTED_PREFIXES` and objects over `MAX_OBJECT_SIZE_MB`. If a task seems to require loosening
  it, stop and ask — that guardrail is the whole point of the demo.
- **Keep `main.py` as the only place that talks to the terminal.** Agents in `harness/graph.py`
  run with `callback_handler=None` by default precisely so their raw streaming output doesn't
  collide with `main.py`'s own progress/summary rendering. If you add a new agent or tool, follow
  the same pattern rather than letting it print directly.
- **Config is env-driven and read once at import time** (`harness/config.py`; see README's Setup
  section for how `.env` loading works). Runtime overrides in `main.py` mutate `config.*`
  attributes directly (`--bucket`, `--live`) — don't reintroduce a second source of truth for
  these values.
- **This is a demo/reference repo, not a product.** Prefer the smallest change that demonstrates
  the relevant Strands feature well. Don't add abstractions, config options, or error handling for
  scenarios the demo doesn't exercise.
- **All documentation is in English, in a professional, technical tone.** This applies to
  `README.md`, `AGENTS.md`, everything under `docs/`, and code comments/docstrings — regardless of
  the language a request comes in. Write for a technical reader: precise, direct, no filler, no
  casual asides.
- **Commits in this repo must not include a co-author trailer.** Don't append `Co-Authored-By:`
  (or a `Claude-Session:` line) to commit messages here, even though that's the default Claude
  Code convention elsewhere. Otherwise follow the usual commit-message quality bar (why over what,
  concise).

## Testing

`./validate_harness.sh` is the required entry point (see Ground rules above; README's Testing
section covers what it does). Two things specific to working as an agent here:

- Don't invoke `uv run pytest` directly. Only `uv run python -m pytest` (what the script wraps)
  adds the repo root to `sys.path` — this repo isn't installed as a package, so the bare `pytest`
  console script can't find `harness`.
- `tests/` currently holds **harness smoke/integration tests** (graph wiring, guardrail behavior,
  `needs_review` gating, S3 tool behavior in dry-run) — not fine-grained unit tests, which are a
  planned follow-up. Keep new tests offline and deterministic: no live AWS credentials, no running
  Ollama server required.
