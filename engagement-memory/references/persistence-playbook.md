# Persistence Playbook

Use this reference when the engagement store must stay durable across long audits, concurrent agents, checkpoints, crashes, and backup or restore workflows.

## Store Defaults

- keep the database under `<workspace>/.ai/engagement/engagement.db`
- keep the workspace lock at `<workspace>/.ai/engagement/.write.lock`
- keep evidence under `<workspace>/.ai/engagement/evidence/sha256/`
- treat SQLite as the source of truth for metadata and links
- treat evidence files as immutable payload storage

## Durability Settings

The scripts configure:

- `journal_mode=WAL`
- `synchronous=FULL`
- `foreign_keys=ON`
- `busy_timeout=5000`

These defaults prioritize durability over peak write throughput.

## Write Model

Best practice:

- one same-host advisory write lock per workspace
- many readers allowed
- serialize all mutations, checkpoints, and snapshots through `.write.lock`

Default behavior:

- blocking lock acquisition
- `--lock-timeout 30`
- optional `--non-blocking` fail-fast mode for callers that want to retry themselves

Queries and exports read directly from SQLite without taking the write lock.

## Backup Layers

Use three layers:

1. WAL checkpoints for local hygiene
2. point-in-time SQLite snapshots via `scripts/backup_snapshot.py`
3. continuous replication via Litestream or an equivalent tool

The bundled template is `assets/litestream.yml.template`.

## Restore Order

1. stop all writers
2. restore the most recent clean snapshot or replica
3. run integrity checks
4. export current-state tables if needed
5. resume writes only after health checks pass

## Evidence Integrity

- store evidence by SHA-256 path
- deduplicate by content hash
- never mutate a stored evidence file in place
- attach a new evidence record or superseding memory or finding record instead

## Health Checks

Run regularly:

- `scripts/checkpoint_store.py --integrity-check`
- `scripts/backup_snapshot.py`
- `scripts/export_notes.py`

## Operating Boundary

This skill is intentionally scoped to:

- one workspace-local SQLite store
- one same-host advisory write lock per workspace
- many concurrent readers
- serialized local mutations, checkpoints, and snapshots

Do not treat it as a multi-host database or place it on a network filesystem.
