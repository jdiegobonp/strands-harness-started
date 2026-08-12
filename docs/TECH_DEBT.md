# Technical Debt

Known gaps and shortcuts, and why they were accepted for now. Not a bug tracker — this is for
things that work as built but are incomplete, fragile, or deliberately deferred. Add an entry
whenever a change knowingly introduces or leaves one; remove an entry when it's paid off (say so
in `docs/DECISIONS.md` when you do). See the rule in `AGENTS.md`.

## Entry format

```
### Short title

**Gap:** what's missing or fragile.
**Impact:** what breaks, or what's harder, because of it.
**Why it's not fixed yet:** the actual reason (deferred by choice, out of scope, etc).
```

---

### Fine-grained unit tests not implemented

**Gap:** `tests/` only covers harness wiring at the smoke/integration level (see
`docs/ARCHITECTURE.md` → Testing architecture). Individual functions with real edge cases --
`_human_size`, `_print_listing`'s tag formatting, `main.py`'s error-panel rendering, `ClassificationResult`/`ObjectClassification` validation -- have no direct unit tests.
**Impact:** A regression in one of those functions would only surface through a smoke test
touching it indirectly, or not at all (several have no smoke-test coverage at all, e.g.
`_human_size`).
**Why it's not fixed yet:** Deliberately deferred (see `docs/DECISIONS.md`) — smoke/integration
coverage of the wiring was the priority for this pass.

### No CI enforcing `./validate_harness.sh`

**Gap:** `AGENTS.md` requires `./validate_harness.sh` to be run and pass before/after any change,
but nothing enforces it automatically — there's no GitHub Actions workflow (or any CI) running it
on push/PR.
**Impact:** The rule depends entirely on the person or agent making the change actually following
it. A change that breaks tests can still be merged if the rule is skipped.
**Why it's not fixed yet:** This is a reference/demo repo without a hosted CI setup yet; adding one
was out of scope for the work that introduced the rule.

### `docs/` freshness is manual, not automated

**Gap:** The requirement to keep `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, and
`docs/TECH_DEBT.md` current is a written rule in `AGENTS.md`, not something a script checks (e.g.
no pre-commit hook flags "you touched `harness/graph.py` but not `docs/ARCHITECTURE.md`").
**Impact:** Same failure mode as the CI gap above — the docs can drift if the rule is skipped,
and nothing will catch it until a human notices during review.
**Why it's not fixed yet:** No automated way to detect "this diff should have touched docs/" was
built; the rule currently relies on discipline.

### `list_s3_objects` makes one `get_object_tagging` call per object

**Gap:** `harness/tools.py`'s `list_s3_objects` calls `client.get_object_tagging` once per object
returned by the paginator, inside the loop.
**Impact:** For a bucket with many objects this is N+1 API calls per scan (and per verify), not a
single batched call. Fine for the demo's handful of KB-sized objects; would be slow and
rate-limit-prone against a bucket with thousands of objects.
**Why it's not fixed yet:** Out of scope for a demo bucket sized to stay in the AWS free tier;
`S3.get_object_tagging` has no batch equivalent, so fixing this would mean a different overall
approach (e.g. S3 Inventory) rather than a small tweak.

### Bedrock path has no live/dry-run smoke test

**Gap:** `tests/test_build_model.py` verifies `_build_model()` constructs a `BedrockModel` with
the right `model_id`/region when `MODEL_PROVIDER=bedrock`, but no test exercises an actual agent
run against Bedrock (or a mocked Bedrock runtime response) end to end -- only the Ollama path gets
exercised that way, informally, by manual runs during development.
**Impact:** A regression specific to the Bedrock branch (e.g. a bad `model_id` format, a
region-resolution bug) would only surface in a real run against AWS, not in `./validate_harness.sh`.
**Why it's not fixed yet:** Mocking the Bedrock runtime response stream is materially more work
than the boto3 S3 client fakes already in `tests/test_tools.py`, and was out of scope for this
pass.

### No automated coverage of the interactive `handoff_to_user` flow

**Gap:** `strands_tools.handoff_to_user` pauses for real terminal input (via
`console.input`/`get_user_input`) when `breakout_of_loop=False`. No test drives this path — it's
covered only by the CLI `--help` smoke test (`tests/test_cli_smoke.py`), which never reaches it.
**Impact:** A change to how `decide_action` calls `handoff_to_user`, or to how `main.py` renders
around it, could break the human-in-the-loop flow without any test catching it.
**Why it's not fixed yet:** Requires either mocking stdin in a subprocess test or a different test
harness for interactive flows; not built yet.

### `OTEL_EXPORTER_OTLP_ENDPOINT` path is untested

**Gap:** `main.py`'s `_setup_observability()` calls `telemetry.setup_otlp_exporter()` when
`OTEL_EXPORTER_OTLP_ENDPOINT` is set, but no test exercises that branch.
**Impact:** A regression here would only surface against a real OTel collector.
**Why it's not fixed yet:** Low priority — this is an optional, opt-in production-observability
path or the demo, not exercised in normal local usage.
