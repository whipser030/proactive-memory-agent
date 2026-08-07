#!/usr/bin/env bash

set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
OUTPUTS_DIR="${ROOT_DIR}/outputs"
SPLIT_VALUE=""
CASES_VALUE=""
OUTPUT_NAME=""
EVALUATE_ONLY=0
GROUPS_VALUE=""
BATCH_SIZE_VALUE="1"
SPLIT_EXPLICIT=0
CASES_EXPLICIT=0
GROUPS_EXPLICIT=0

usage() {
  echo "Usage: ./run_kw_matrix.sh [--cases N] [--split train|test|all] [--batch-size N] [--output-name NAME]"
  echo "       ./run_kw_matrix.sh --evaluate-only --output-name NAME [--groups GROUPS]"
  echo
  echo "Defaults: a new production run executes all 58 test cases."
  echo "Development and debugging should pass --cases 1."
  echo "Evaluator-only default groups: S0,SW,SS,W0."
}

suite_progress() {
  local completed="$1"
  local label="$2"
  local width=30
  local filled=$((completed * width / 6))
  local empty=$((width - filled))
  local filled_bar empty_bar
  printf -v filled_bar '%*s' "${filled}" ''
  printf -v empty_bar '%*s' "${empty}" ''
  filled_bar="${filled_bar// /#}"
  empty_bar="${empty_bar// /-}"
  printf '[%s%s] %d/6 %s\n' "${filled_bar}" "${empty_bar}" "${completed}" "${label}"
}

# Run the six Knowledge Work conditions with one command.
#
# Usage:
#   ./run_kw_matrix.sh [--cases N] [--split train|test|all]
#                      [--output-name NAME]
#
# Defaults:
#   Production: test split, all 58 cases.
#   Development: pass --cases 1.
#
# Options:
#   --cases N          Run the first N deterministically sorted selected tasks.
#   --split VALUE      train, test, or all. Defaults to test for a new run.
#   --batch-size N     Run N cases concurrently inside every group. Defaults to 1.
#   --output-name NAME Create or resume outputs/NAME.
#   -h, --help         Show this help.

while (($#)); do
  case "$1" in
    --cases)
      [[ $# -ge 2 ]] || { echo "--cases requires a value" >&2; exit 2; }
      CASES_VALUE="$2"
      CASES_EXPLICIT=1
      shift 2
      ;;
    --split)
      [[ $# -ge 2 ]] || { echo "--split requires a value" >&2; exit 2; }
      SPLIT_VALUE="$2"
      SPLIT_EXPLICIT=1
      shift 2
      ;;
    --batch-size|--batch_size)
      [[ $# -ge 2 ]] || { echo "--batch-size requires a value" >&2; exit 2; }
      BATCH_SIZE_VALUE="$2"
      shift 2
      ;;
    --output-name)
      [[ $# -ge 2 ]] || { echo "--output-name requires a value" >&2; exit 2; }
      OUTPUT_NAME="$2"
      shift 2
      ;;
    --evaluate-only)
      EVALUATE_ONLY=1
      shift
      ;;
    --groups)
      [[ $# -ge 2 ]] || { echo "--groups requires a value" >&2; exit 2; }
      GROUPS_VALUE="$2"
      GROUPS_EXPLICIT=1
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

if ((CASES_EXPLICIT)) && [[ ! "${CASES_VALUE}" =~ ^[1-9][0-9]*$ ]]; then
  echo "--cases must be a positive integer" >&2
  exit 2
fi
if [[ ! "${BATCH_SIZE_VALUE}" =~ ^[1-9][0-9]*$ ]]; then
  echo "--batch-size must be a positive integer" >&2
  exit 2
fi
if ((SPLIT_EXPLICIT)) && [[ ! "${SPLIT_VALUE}" =~ ^(train|test|all)$ ]]; then
  echo "--split must be train, test, or all" >&2
  exit 2
fi
if [[ -n "${OUTPUT_NAME}" ]] && [[ ! "${OUTPUT_NAME}" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  echo "--output-name must be a single safe directory name under outputs/" >&2
  exit 2
fi
if ((GROUPS_EXPLICIT)) && [[ ! "${GROUPS_VALUE}" =~ ^(S0|SW|SS|W0|WW|WS)(,(S0|SW|SS|W0|WW|WS))*$ ]]; then
  echo "--groups must be a comma-separated subset of S0,SW,SS,W0,WW,WS" >&2
  exit 2
fi
if ((GROUPS_EXPLICIT)) && ((!EVALUATE_ONLY)); then
  echo "--groups is only supported with --evaluate-only" >&2
  exit 2
fi
if ((EVALUATE_ONLY)); then
  if [[ -z "${OUTPUT_NAME}" ]]; then
    echo "--evaluate-only requires --output-name" >&2
    exit 2
  fi
  if ((SPLIT_EXPLICIT || CASES_EXPLICIT)); then
    echo "--split and --cases cannot be used with --evaluate-only" >&2
    exit 2
  fi
  reevaluate_args=(--output-name "${OUTPUT_NAME}")
  ((GROUPS_EXPLICIT)) && reevaluate_args+=(--groups "${GROUPS_VALUE}")
  exec "${ROOT_DIR}/reevaluate_kw.sh" "${reevaluate_args[@]}"
fi

mkdir -p "${OUTPUTS_DIR}"
if [[ -z "${OUTPUT_NAME}" ]]; then
  BASE_NAME="knowledge_work_$(date '+%Y%m%d_%H%M%S')"
  OUTPUT_NAME="${BASE_NAME}"
  suffix=2
  while [[ -e "${OUTPUTS_DIR}/${OUTPUT_NAME}" ]]; do
    OUTPUT_NAME="${BASE_NAME}_${suffix}"
    ((suffix += 1))
  done
fi
OUTPUT_DIR="${OUTPUTS_DIR}/${OUTPUT_NAME}"
mkdir -p "${OUTPUT_DIR}"

if [[ -x "${ROOT_DIR}/.venv/bin/memory-agent-kw" ]]; then
  KW_CLI=("${ROOT_DIR}/.venv/bin/memory-agent-kw")
else
  KW_CLI=(uv run memory-agent-kw)
fi
export PYTHONPATH="${ROOT_DIR}/external/harbor/src:${ROOT_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"

EXPERIMENTS=(S0 SW SS W0 WW WS)
CONFIG_ARGS=()
for experiment in "${EXPERIMENTS[@]}"; do
  CONFIG_ARGS+=(--config "${experiment}=${ROOT_DIR}/knowledge_work/configs/${experiment}.yaml")
done

lock_id="$(printf '%s' "${OUTPUT_DIR}" | sha256sum | cut -d' ' -f1)"
exec 9>"/tmp/proactive-memory-kw-${lock_id}.lock"
if ! flock -n 9; then
  echo "Another KW suite process is using ${OUTPUT_DIR}" >&2
  exit 1
fi

PREPARE_ARGS=(--output-dir "${OUTPUT_DIR}" "${CONFIG_ARGS[@]}")
PREPARE_ARGS+=(--n-parallel "${BATCH_SIZE_VALUE}")
((SPLIT_EXPLICIT)) && PREPARE_ARGS+=(--split "${SPLIT_VALUE}")
((CASES_EXPLICIT)) && PREPARE_ARGS+=(--cases "${CASES_VALUE}")

cd "${ROOT_DIR}"
echo "Preparing KW suite: ${OUTPUT_DIR}"
echo "Batch size: ${BATCH_SIZE_VALUE} (applies to all groups)"
"${KW_CLI[@]}" prepare-suite "${PREPARE_ARGS[@]}" >/dev/null

suite_progress 0 "preflight"
echo "Running model and environment preflight"
"${KW_CLI[@]}" preflight-suite \
  "${CONFIG_ARGS[@]}" \
  --log-file "${OUTPUT_DIR}/preflight.log"

suite_failed=0
experiment_index=0
for experiment in "${EXPERIMENTS[@]}"; do
  experiment_index=$((experiment_index + 1))
  echo
  suite_progress "$((experiment_index - 1))" "running ${experiment}"
  set +e
  "${KW_CLI[@]}" run \
    --config "${ROOT_DIR}/knowledge_work/configs/${experiment}.yaml" \
    --task-file "${OUTPUT_DIR}/manifest.json" \
    --resume-run-dir "${OUTPUT_DIR}/${experiment}" \
    --log-file "${OUTPUT_DIR}/${experiment}/run.log" \
    --n-parallel "${BATCH_SIZE_VALUE}" \
    --skip-preflight
  command_status=$?
  set -e
  if ((command_status != 0)); then
    suite_failed=1
    echo "${experiment} exited with status ${command_status}; continuing." >&2
  fi
  "${KW_CLI[@]}" suite-report --output-dir "${OUTPUT_DIR}" >/dev/null
done

"${KW_CLI[@]}" suite-report --output-dir "${OUTPUT_DIR}" >/dev/null
"${KW_CLI[@]}" suite-markdown --output-dir "${OUTPUT_DIR}" >/dev/null
suite_progress 6 "complete"
echo
echo "KW suite output: ${OUTPUT_DIR}"
echo "Summary CSV: ${OUTPUT_DIR}/summary.csv"
echo "Summary Markdown: ${OUTPUT_DIR}/summary.md"
exit "${suite_failed}"
