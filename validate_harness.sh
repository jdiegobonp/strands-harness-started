#!/usr/bin/env bash
# Validates the harness is working correctly by running the test suite (tests/).
# Offline and deterministic -- no AWS credentials or running Ollama server
# required. See AGENTS.md for when this must be run (before starting work,
# and after finishing any feature/change).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

uv run python -m pytest "$@"
