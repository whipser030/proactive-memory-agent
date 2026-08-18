#!/usr/bin/env bash

set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_PATH="${ROOT_DIR}/knowledge_work/configs/WWTG.yaml"
SPLITS_PATH="${ROOT_DIR}/knowledge_work/data/package/splits.json"
EXPECTED_CASES=58
N_PARALLEL=2
DATE_TAG="$(date '+%Y%m%d')"
TIMESTAMP="$(date '+%Y%m%d_%H%M%S')"
RUN_DIR="${ROOT_DIR}/outputs/knowledge_work/WWTG_${DATE_TAG}"
LOG_DIR="${RUN_DIR}/logs"
RUNNER_LOG="${LOG_DIR}/runner_${TIMESTAMP}.log"
CONSOLE_LOG="${LOG_DIR}/console_${TIMESTAMP}.log"

if [[ -x "${ROOT_DIR}/.venv/bin/memory-agent-kw" ]]; then
  KW_CLI=("${ROOT_DIR}/.venv/bin/memory-agent-kw")
else
  KW_CLI=(uv run memory-agent-kw)
fi

export PYTHONPATH="${ROOT_DIR}:${ROOT_DIR}/external/harbor/src:${ROOT_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"

[[ -f "${CONFIG_PATH}" ]] || { echo "Missing WWTG config: ${CONFIG_PATH}" >&2; exit 1; }
[[ -f "${SPLITS_PATH}" ]] || { echo "Missing KW split manifest: ${SPLITS_PATH}" >&2; exit 1; }

# Keep this launcher pinned to the complete 58-case KW test split.
actual_cases="$(python3 - "${SPLITS_PATH}" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    splits = json.load(handle)
print(len(splits.get("test", [])))
PY
)"
if [[ "${actual_cases}" != "${EXPECTED_CASES}" ]]; then
  echo "Expected ${EXPECTED_CASES} KW test cases, found ${actual_cases}; refusing to run." >&2
  exit 1
fi

mkdir -p "${LOG_DIR}"

# Prevent dated and regular WWTG suites from running concurrently.
exec 9>"/tmp/proactive-memory-kw-wwtg.lock"
if ! flock -n 9; then
  echo "Another WWTG run is already running." >&2
  exit 1
fi

cd "${ROOT_DIR}"
echo "Running dated WWTG: ${EXPECTED_CASES} test cases, concurrency=${N_PARALLEL}"
echo "Run directory: ${RUN_DIR}"
echo "Runner log: ${RUNNER_LOG}"
echo "Console log: ${CONSOLE_LOG}"

"${KW_CLI[@]}" run \
  --config "${CONFIG_PATH}" \
  --split test \
  --resume-run-dir "${RUN_DIR}" \
  --n-parallel "${N_PARALLEL}" \
  --log-file "${RUNNER_LOG}" \
  --verbose \
  2>&1 | tee "${CONSOLE_LOG}"
