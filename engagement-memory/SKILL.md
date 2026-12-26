---
name: engagement-memory
description: Use when the agent needs to persist attack surface, working memory, evidence, hypotheses, and validated findings for the current workspace into a durable engagement store under `.ai/engagement/`, especially when multiple agents or long-running audits need shared state and queryable history.
---

# Engagement Memory

Use this skill to keep a persistent engagement ledger for the current workspace instead of leaving findings and hypotheses trapped in prompt context or ad-hoc markdown.

## Store Layout

Default workspace layout:

```text
<workspace>/.ai/engagement/
├── engagement.db
├── .write.lock
├── evidence/
│   └── sha256/
│       └── <hh>/<hh>/<sha256>      # two-level fan-out, file named by full hash
├── exports/
├── backups/
├── spec/                           # spec-alignment requirement analyses + REPORT.md
└── litestream.yml.template
```

The SQLite store is the source of truth. Evidence files are immutable and content-addressed by SHA-256. Current-state tables are backed by an append-only `events` log. On the same host, only the process holding `.write.lock` may mutate the store.

## Workflow

1. Initialize the store with `scripts/init_store.py` once per workspace.
2. Record newly observed assets, contracts, routes, modules, roles, parameters, chain/domain IDs, or auth contexts with `scripts/add_attack_surface.py`.
3. Record hypotheses, durable facts, dead ends, and decisions with `scripts/add_memory.py`.
4. Create validated report candidates with `scripts/add_finding.py`.
5. Attach screenshots, HTTP traces, payload files, logs, or repro artifacts with `scripts/attach_evidence.py`.
6. Promote a mature memory item into a finding with `scripts/promote_memory_to_finding.py` when the boundary crossed is clear.
7. Query or export the store with `scripts/query_notes.py` and `scripts/export_notes.py`.
8. Periodically checkpoint and snapshot the store with `scripts/checkpoint_store.py` and `scripts/backup_snapshot.py`.

Use `../web3-pentest/references/finding-deliverable-standard.md` before creating or promoting a finding when the target is protocol-side. Store the same refs, PoC, state, artifact, and impact labels in finding or evidence metadata whenever possible.

## Locking Model

- Mutating scripts acquire `.ai/engagement/.write.lock` before any database write, evidence copy, checkpoint, or snapshot.
- The default behavior is blocking lock acquisition with `--lock-timeout 30`.
- Use `--non-blocking` when the caller prefers fail-fast behavior instead of waiting.
- Reads remain concurrent. `query_notes.py` and `export_notes.py` do not take the write lock by default.
- `checkpoint_store.py` and `backup_snapshot.py` do take the write lock because they mutate operational state.

## Script Routing

Use `scripts/init_store.py` when:

- the workspace does not yet have `.ai/engagement/`
- you want to copy the Litestream template and bootstrap the schema explicitly

Use `scripts/add_attack_surface.py` when:

- you discover a contract, module, host, path, port, method, role, signer, parameter set, chain/domain ID, or auth context worth tracking
- multiple agents need a shared inventory of candidate surfaces

Use `scripts/add_memory.py` when:

- you need to persist a fact, hypothesis, decision, to-do, or dead end
- the information matters later but is not yet a reportable finding

Use `scripts/add_finding.py` when:

- the issue is already concrete enough to track as a candidate, validated, rejected, or reported finding

Use `scripts/promote_memory_to_finding.py` when:

- a previously recorded hypothesis or fact now has a clear bug class and crossed boundary

Use `scripts/attach_evidence.py` when:

- a local artifact should be stored immutably and linked to a surface, memory item, or finding

Use `scripts/query_notes.py` when:

- you need to search or filter state by entity type, status, host, asset, bug class, or text

Use `scripts/export_notes.py` when:

- you need JSONL exports for reporting, indexing, or downstream tooling

Use `scripts/checkpoint_store.py` and `scripts/backup_snapshot.py` when:

- the WAL should be compacted
- you want a durable point-in-time backup before risky changes or shutdown

## Evidence Rules

- Treat `engagement.db` as workspace-local state, not a shared network database.
- Serialize same-host mutations with `.write.lock`.
- Store raw artifacts on disk under `evidence/sha256/`; keep only metadata and links in SQLite.
- Mark rejected hypotheses as dead ends or rejected states; do not silently delete investigative history.
- Use links and events to preserve provenance between surface, memory, finding, and evidence records.
- Attach proof artifacts before report drafting: traces, fork outputs, typed data, messages, proofs, orders, instructions, screenshots, and pre/post state when available.

## References

Read `references/persistence-playbook.md` when:

- you need WAL, checkpoint, snapshot, backup, restore, or Litestream guidance
- you need the operating rules for the same-host single-writer model

Use `assets/engagement.sql` when:

- you need the exact schema or want to verify a schema change

Use `assets/*.schema.json` when:

- you want structured payload validation before writing records

## Rules

- Persist important state immediately; do not rely on chat history for engagement memory.
- Keep `attack-surface`, `memory`, and `finding` separate. They represent different confidence levels and workflows.
- Write the smallest durable record that another agent can act on without reconstructing missing context.
- Treat evidence as immutable. Add links or superseding records rather than editing artifacts in place.
- On the same host and workspace, only the lock holder may write.
- Do not mark a finding validated unless it has reproducible proof or exact static evidence and a clear impact statement.
