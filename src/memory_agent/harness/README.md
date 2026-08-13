# Memory harness development boundary

The next-generation harness is split into three independently gated packages:

- `cross_session/`: cross-session panoramic memory, LTM, and trajectory replay.
- `session_memory/`: memory maintenance and intervention within one session.
- `triggers/`: detection and routing of memory-operation triggers.

Configure the gates under `memory.harness`:

```yaml
memory:
  enabled: true
  harness:
    ltm:
      enabled: false
      embedding:
        model_name: ""
        dimension: 1536
      rerank:
        model_name: ""
    session_memory: false
    operation_triggers: false
```

All gates default to `false`. With all three off, construction and execution
continue through the existing V3 memory path.

`operation_triggers` is a deterministic, session-scoped gate. When enabled,
`session_memory` activates task-local working-memory routes and
`ltm.enabled` activates SQLite LTM construction/retrieval routes. A matched
route whose tier is disabled is logged as `disabled:<tier>` and performs no
Memory Agent call.

Working memory and LTM use separate `UniversalMemory` stores. Closed-loop
events may construct in both stores, but both records receive the same
`source_event_id` and `source_step_id`; later corrective/verification turns are
kept in `evidence_step_ids`. Deduplication is local to each store, so an LTM
record can coexist with its task-local source while remaining traceable.

With `operation_triggers: false`, both tier switches are ignored and the
existing V3 path is preserved. With `memory.enabled: false`, the factory returns
the baseline `Terminus2` before any memory or trigger component is created.
