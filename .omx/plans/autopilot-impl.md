# Implementation sequence

1. Add schemas/configuration and deterministic KW data builder/loader/validator.
2. Add isolated trial workspace and manifest-based artifact discovery.
3. Extract the existing Terminus2 construction into a shared agent factory.
4. Add Docker runtime and preflight checks.
5. Port host-side artifact readers, LLM evaluator, score parsing, and cliff reward.
6. Add trial/matrix orchestration, resume/evaluate-only, reports, and Typer CLI.
7. Add four experiment configurations and Docker image definition.
8. Add unit/integration tests and preserve TerminalBench regression behavior.
9. Materialize data on the server, validate counts/hashes, then run fake and live
   single-task smoke tests as available.

