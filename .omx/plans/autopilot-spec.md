# Proactive Memory KW benchmark specification

## Public commands

- `memory-agent-kw validate-data`
- `memory-agent-kw run --config PATH [--task ID] [--split SPLIT]`
- `memory-agent-kw matrix --config PATH`
- `memory-agent-kw evaluate-only --run-dir DIR`
- `memory-agent-kw compare --baseline DIR --memory DIR`

## Package boundaries

- `knowledge_work.core`: schemas, configuration, hashing, constants
- `knowledge_work.data`: deterministic builder, loader, validator
- `knowledge_work.runtime`: workspace, Docker environment, artifact collection,
  preflight
- `knowledge_work.evaluation`: document readers, evaluator, reward
- `knowledge_work.orchestration`: trial execution, resume, reports, comparisons

## Completion criteria

- Deterministic independent data package validates all required counts and hashes.
- Existing and KW runners use a shared action-agent factory.
- One task can run from load through persisted reward with one command.
- Evaluation can be repeated without rerunning the action agent.
- Resume skips completed tasks and retries failed stages appropriately.
- Existing TerminalBench behavior remains covered.

