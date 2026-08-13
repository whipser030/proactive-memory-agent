#!/usr/bin/env bash

set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_PATH="${ROOT_DIR}/knowledge_work/configs/ltm_smoke_f1be6436.yaml"
TASK_ID="f1be6436-ffff-4fee-9e66-d550291a1735"

if [[ -x "${ROOT_DIR}/.venv/bin/memory-agent-kw" ]]; then
  KW_CLI=("${ROOT_DIR}/.venv/bin/memory-agent-kw")
else
  KW_CLI=(uv run memory-agent-kw)
fi

export PYTHONPATH="${ROOT_DIR}:${ROOT_DIR}/external/harbor/src:${ROOT_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"

cd "${ROOT_DIR}"
exec "${KW_CLI[@]}" run \
  --config "${CONFIG_PATH}" \
  --task "${TASK_ID}" \
  --split test \
  --n-parallel 1 \
  --verbose
