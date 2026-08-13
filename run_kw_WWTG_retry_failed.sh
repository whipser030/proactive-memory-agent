#!/usr/bin/env bash

set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_PATH="${ROOT_DIR}/knowledge_work/configs/WWTG.yaml"
SPLITS_PATH="${ROOT_DIR}/knowledge_work/data/package/splits.json"
RUN_DIR="${ROOT_DIR}/outputs/knowledge_work/WWTG/WWTG_20260813_040245"
N_PARALLEL=2
TIMESTAMP="$(date '+%Y%m%d_%H%M%S')"
LOG_DIR="${ROOT_DIR}/outputs/knowledge_work/WWTG/retry_logs"
RUNNER_LOG="${LOG_DIR}/runner_retry_${TIMESTAMP}.log"
CONSOLE_LOG="${LOG_DIR}/console_retry_${TIMESTAMP}.log"

# Non-completed cases from WWTG_20260813_040245.
TASK_IDS=(
  "5d0feb24-e8b6-4ace-b64f-d5cd1a8b563d"
  "8079e27d-b6f3-4f75-a9b5-db27903c798d"
  "8c823e32-537c-42b2-84ba-635d63c2853a"
  "90f37ff3-e4ed-4a0b-94bb-bed0f7def1ef"
  "e6429658-4de1-42dd-a9e0-2d2b9b02fb10"
)

if [[ -x "${ROOT_DIR}/.venv/bin/memory-agent-kw" ]]; then
  KW_CLI=("${ROOT_DIR}/.venv/bin/memory-agent-kw")
else
  KW_CLI=(uv run memory-agent-kw)
fi

export PYTHONPATH="${ROOT_DIR}:${ROOT_DIR}/external/harbor/src:${ROOT_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"

[[ -f "${CONFIG_PATH}" ]] || { echo "Missing WWTG config: ${CONFIG_PATH}" >&2; exit 1; }
[[ -f "${SPLITS_PATH}" ]] || { echo "Missing KW split manifest: ${SPLITS_PATH}" >&2; exit 1; }
[[ -f "${RUN_DIR}/run.json" ]] || { echo "Missing original run metadata: ${RUN_DIR}/run.json" >&2; exit 1; }

# Check the lock before inspecting transient result files. Active trials create
# placeholder result.json files, so validating first produces a misleading
# "missing result set differs" error during an existing retry run.
mkdir -p "${LOG_DIR}"
exec 9>"/tmp/proactive-memory-kw-wwtg.lock"
if ! flock -n 9; then
  echo "Another WWTG run is already running." >&2
  exit 1
fi

# Resume must use the original complete task set. Retry targets may be absent,
# partially written, or failed; every unrelated case must remain completed.
python3 - "${SPLITS_PATH}" "${RUN_DIR}" "${TASK_IDS[@]}" <<'PY'
import json
import sys
from pathlib import Path

with open(sys.argv[1], encoding="utf-8") as handle:
    test_ids = json.load(handle).get("test", [])

run_dir = Path(sys.argv[2])
requested = sys.argv[3:]
missing_from_split = [task_id for task_id in requested if task_id not in test_ids]
if missing_from_split:
    raise SystemExit(f"Retry case IDs missing from test split: {missing_from_split}")
if len(requested) != len(set(requested)):
    raise SystemExit("Retry case list contains duplicate IDs")
if len(test_ids) != 58:
    raise SystemExit(f"Expected 58 test cases, found {len(test_ids)}")

metadata = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
if metadata.get("selected_task_ids") != test_ids:
    raise SystemExit("Original run task selection no longer matches the test split")

requested_set = set(requested)
retryable = set()
unexpected = {}
for task_id in test_ids:
    result_path = run_dir / task_id / "trial_1" / "result.json"
    if not result_path.exists():
        status = "missing"
    else:
        status = json.loads(result_path.read_text(encoding="utf-8")).get("status")
    if task_id in requested_set:
        if status != "completed":
            retryable.add(task_id)
    elif status != "completed":
        unexpected[task_id] = status

if unexpected:
    raise SystemExit(
        "Refusing resume: unrelated cases are not completed: "
        f"{unexpected}"
    )
if not retryable:
    raise SystemExit("All five retry cases are already completed; nothing to run")
PY

cd "${ROOT_DIR}"
echo "Retrying WWTG: ${#TASK_IDS[@]} cases, concurrency=${N_PARALLEL}"
echo "Resume run: ${RUN_DIR}"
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
