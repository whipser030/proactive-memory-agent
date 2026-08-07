# KW benchmark implementation context

## Goal

Add an independent Knowledge Work benchmark package to proactive-memory-agent. A
single command must run task loading, isolated Docker workspace preparation,
Terminus2 action execution, optional memory execution, artifact collection,
LLM evaluation, reward calculation, and reporting.

## Boundaries

- Do not use or reference HarnessX.
- Source material may be read from `/root/gyh/EvoAgentBench_MemOS`, but runtime
  code and packaged data must not depend on that repository.
- Only the selected KW split is materialized: 145 tasks, 87 train, 58 test,
  29 occupation clusters, 9 sectors, and 174 reference files.
- Preserve the existing TerminalBench entry point and behavior.
- Action agents run in Docker with only `/workspace` visible.
- Evaluators run on the host. API keys are read from environment variables and
  are never serialized.
- Infrastructure errors use explicit statuses and are not scored as zero.

## Experiment matrix

Four independent arms:

1. Action A, baseline
2. Action A, memory enabled
3. Action B, baseline
4. Action B, memory enabled

Paired comparisons require identical action configuration hashes between a
baseline arm and its corresponding memory arm.

## Reward contract

- `evaluation_score`: continuous score in [0, 1]
- `reward`: 0 when evaluation score is below 0.6, otherwise the continuous score
- `passed`: evaluation score >= 0.6
- Preserve raw 0-10 evaluator score and raw evaluator response.

