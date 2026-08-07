#!/usr/bin/env bash

set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
OUTPUTS_DIR="${ROOT_DIR}/outputs"
OUTPUT_NAME=""
GROUPS_VALUE="S0,SW,SS,W0"

usage() {
  cat <<'EOF'
Usage: ./reevaluate_kw.sh --output-name NAME [--groups GROUPS]

Re-score saved Knowledge Work artifacts with the Evaluator from each group's
current YAML config. Action and Memory agents are never rerun.

Options:
  --output-name NAME   Existing suite directory name under outputs/ (required).
  --groups GROUPS      Comma-separated groups. Default: S0,SW,SS,W0
  -h, --help           Show this help.

Examples:
  ./reevaluate_kw.sh --output-name knowledge_work_20260729_172958
  ./reevaluate_kw.sh --output-name knowledge_work_round1 --groups S0,SW,SS,W0,WW,WS
EOF
}

while (($#)); do
  case "$1" in
    --output-name)
      [[ $# -ge 2 ]] || { echo "--output-name requires a value" >&2; exit 2; }
      OUTPUT_NAME="$2"
      shift 2
      ;;
    --groups)
      [[ $# -ge 2 ]] || { echo "--groups requires a value" >&2; exit 2; }
      GROUPS_VALUE="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "${OUTPUT_NAME}" ]]; then
  echo "--output-name is required" >&2
  exit 2
fi
if [[ ! "${OUTPUT_NAME}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  echo "--output-name must be a safe directory name under outputs/" >&2
  exit 2
fi
if [[ ! "${GROUPS_VALUE}" =~ ^(S0|SW|SS|W0|WW|WS)(,(S0|SW|SS|W0|WW|WS))*$ ]]; then
  echo "--groups must be a comma-separated subset of S0,SW,SS,W0,WW,WS" >&2
  exit 2
fi

OUTPUT_DIR="${OUTPUTS_DIR}/${OUTPUT_NAME}"
if [[ ! -f "${OUTPUT_DIR}/manifest.json" ]]; then
  echo "Suite manifest not found: ${OUTPUT_DIR}/manifest.json" >&2
  exit 1
fi

if [[ -x "${ROOT_DIR}/.venv/bin/memory-agent-kw" ]]; then
  KW_CLI=("${ROOT_DIR}/.venv/bin/memory-agent-kw")
else
  KW_CLI=(uv run memory-agent-kw)
fi
export PYTHONPATH="${ROOT_DIR}/external/harbor/src:${ROOT_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"

IFS=',' read -r -a REEVALUATE_GROUPS <<< "${GROUPS_VALUE}" || true
declare -A SEEN=()
for group in "${REEVALUATE_GROUPS[@]}"; do
  if [[ -n "${SEEN[${group}]:-}" ]]; then
    echo "Duplicate group: ${group}" >&2
    exit 2
  fi
  SEEN["${group}"]=1
  if [[ ! -f "${OUTPUT_DIR}/${group}/run.json" ]]; then
    echo "Run metadata not found for ${group}: ${OUTPUT_DIR}/${group}/run.json" >&2
    exit 1
  fi
done

lock_id="$(printf '%s' "${OUTPUT_DIR}" | sha256sum | cut -d' ' -f1)"
exec 9>"/tmp/proactive-memory-kw-${lock_id}.lock"
if ! flock -n 9; then
  echo "Another KW process is using ${OUTPUT_DIR}" >&2
  exit 1
fi

cd "${ROOT_DIR}"
first_group="${REEVALUATE_GROUPS[0]}"
echo "Checking Evaluator: ${first_group} config"
"${KW_CLI[@]}" preflight-evaluator \
  --config "${ROOT_DIR}/knowledge_work/configs/${first_group}.yaml" \
  --log-file "${OUTPUT_DIR}/evaluation_preflight.log"

failed=0
completed=0
total="${#REEVALUATE_GROUPS[@]}"
for group in "${REEVALUATE_GROUPS[@]}"; do
  echo "Evaluating ${group} ($((completed + 1))/${total})"
  set +e
  "${KW_CLI[@]}" evaluate-only \
    --run-dir "${OUTPUT_DIR}/${group}" \
    --config "${ROOT_DIR}/knowledge_work/configs/${group}.yaml" \
    --log-file "${OUTPUT_DIR}/${group}/evaluation.log" \
    >/dev/null
  status=$?
  set -e
  if ((status != 0)); then
    failed=1
    echo "${group} evaluation exited with status ${status}" >&2
  fi
  completed=$((completed + 1))
done

"${KW_CLI[@]}" suite-report --output-dir "${OUTPUT_DIR}" >/dev/null
"${KW_CLI[@]}" suite-markdown --output-dir "${OUTPUT_DIR}" >/dev/null
echo "Evaluation complete: ${completed}/${total}"
echo "Summary CSV: ${OUTPUT_DIR}/summary.csv"
echo "Summary Markdown: ${OUTPUT_DIR}/summary.md"
exit "${failed}"
