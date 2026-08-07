#!/usr/bin/env bash
set -Eeuo pipefail

REPO_DIR="/root/yjn/proactive-memory-agent"
DEFAULT_SUITE="outputs/knowledge_work_20260729_194007"
SUITE_INPUT="${1:-$DEFAULT_SUITE}"

cd "$REPO_DIR"

if [[ "$SUITE_INPUT" = /* ]]; then
  SUITE_DIR="$SUITE_INPUT"
else
  SUITE_DIR="$REPO_DIR/$SUITE_INPUT"
fi

if [[ ! -d "$SUITE_DIR" ]]; then
  echo "ERROR: suite directory does not exist: $SUITE_DIR" >&2
  exit 2
fi

if [[ -f "$REPO_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$REPO_DIR/.env"
  set +a
fi

# Use the same environment as run_kw_matrix.sh.
# shellcheck disable=SC1091
source /root/miniforge3/etc/profile.d/conda.sh
conda activate evoagentbench

LOG_FILE="$SUITE_DIR/retry_evaluator_errors.log"
exec > >(tee -a "$LOG_FILE") 2>&1

echo "Suite: $SUITE_DIR"
echo "Evaluator retry log: $LOG_FILE"
echo "Running evaluator preflight..."
memory-agent-kw preflight-evaluator \
  --config "$REPO_DIR/knowledge_work/configs/W0.yaml" \
  --log-file "$SUITE_DIR/retry_evaluator_preflight.log"

export KW_RETRY_SUITE_DIR="$SUITE_DIR"

python -u <<'PY'
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from knowledge_work.config import KnowledgeWorkConfig
from knowledge_work.orchestration.report import build_summary
from knowledge_work.orchestration.trial_runner import evaluate_saved_trial


suite_dir = Path(os.environ["KW_RETRY_SUITE_DIR"]).resolve()
targets = (
    ("W0", "90edba97-74f0-425a-8ff6-8b93182eb7cb"),
    ("W0", "f1be6436-ffff-4fee-9e66-d550291a1735"),
    ("WW", "90edba97-74f0-425a-8ff6-8b93182eb7cb"),
)


async def main() -> None:
    configs: dict[str, KnowledgeWorkConfig] = {}
    touched_groups: set[str] = set()
    failed: list[str] = []

    for experiment, task_id in targets:
        result_path = suite_dir / experiment / task_id / "trial_1" / "result.json"
        session_path = result_path.parent / "session.jsonl"
        if not result_path.is_file():
            raise RuntimeError(f"Missing result: {result_path}")

        result = json.loads(result_path.read_text(encoding="utf-8"))
        status = result.get("status")
        if status == "completed":
            print(f"SKIP {experiment}/{task_id[:8]}: already completed")
            continue
        if status != "evaluator_error":
            raise RuntimeError(
                f"Refusing {experiment}/{task_id[:8]}: "
                f"expected evaluator_error, got {status!r}"
            )
        if not result.get("artifacts"):
            raise RuntimeError(f"No saved artifacts: {result_path}")
        if not session_path.is_file() or session_path.stat().st_size == 0:
            raise RuntimeError(f"Missing or empty session: {session_path}")

        if experiment not in configs:
            run_metadata = json.loads(
                (suite_dir / experiment / "run.json").read_text(encoding="utf-8")
            )
            configs[experiment] = KnowledgeWorkConfig.model_validate(
                run_metadata["config"]
            )

        model = configs[experiment].evaluator.model_name
        print(f"EVALUATE {experiment}/{task_id[:8]} with {model}")
        updated = await evaluate_saved_trial(result_path, configs[experiment])
        if updated.get("status") != "completed":
            print(
                f"FAILED {experiment}/{task_id[:8]}: "
                f"{updated.get('error')}",
                flush=True,
            )
            failed.append(f"{experiment}/{task_id[:8]}")
            touched_groups.add(experiment)
            continue
        score = (updated.get("evaluation") or {}).get("evaluation_score")
        reward = (updated.get("evaluation") or {}).get("reward")
        print(
            f"DONE {experiment}/{task_id[:8]}: "
            f"score={score}, reward={reward}"
        )
        touched_groups.add(experiment)

    for experiment in sorted(touched_groups):
        build_summary(suite_dir / experiment)
    if failed:
        print("FAILED TARGETS: " + ", ".join(failed), flush=True)


asyncio.run(main())
PY

memory-agent-kw suite-report --output-dir "$SUITE_DIR"

python - <<'PY'
import json
import os
from pathlib import Path

suite_dir = Path(os.environ["KW_RETRY_SUITE_DIR"])
targets = (
    ("W0", "90edba97-74f0-425a-8ff6-8b93182eb7cb"),
    ("W0", "f1be6436-ffff-4fee-9e66-d550291a1735"),
    ("WW", "90edba97-74f0-425a-8ff6-8b93182eb7cb"),
)
failed = []
for experiment, task_id in targets:
    result_path = suite_dir / experiment / task_id / "trial_1" / "result.json"
    status = json.loads(result_path.read_text(encoding="utf-8")).get("status")
    print(f"FINAL {experiment}/{task_id[:8]}: {status}")
    if status != "completed":
        failed.append(f"{experiment}/{task_id[:8]}={status}")
if failed:
    raise SystemExit("Evaluator retries incomplete: " + ", ".join(failed))
PY

echo "All targeted evaluator retries completed."
