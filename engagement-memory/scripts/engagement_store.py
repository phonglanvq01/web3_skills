#!/usr/bin/env python3
"""Shared helpers for the engagement-memory skill."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import shutil
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator, TypeVar

SCHEMA_VERSION = "1"
DB_NAME = "engagement.db"
LOCK_FILE_NAME = ".write.lock"
DEFAULT_LOCK_TIMEOUT = 30.0
LOCK_POLL_INTERVAL = 0.1

ENTITY_TABLES = {
    "attack-surface": "attack_surface",
    "memory": "memory",
    "finding": "findings",
    "evidence": "evidence",
    "event": "events",
    "intent": "intents",
}

# Intent state machine. Mirrors ck_intent_state in engagement.sql; kept here so
# callers get a readable error before SQLite's CHECK fires.
INTENT_STATES = ("open", "running", "done", "blocked", "exhausted", "dropped")
INTENT_TERMINAL_STATES = ("done", "blocked", "exhausted", "dropped")
# A claim older than this is presumed abandoned (the worker died), and reap_intents.py
# returns it to the frontier. Generous on purpose: reaping a live claim would let two
# agents write the same direction.
INTENT_CLAIM_TTL_SECONDS = 3600

T = TypeVar("T")


class EngagementStoreError(Exception):
    """Base exception for expected engagement-store errors."""


class LockAcquisitionError(EngagementStoreError):
    """Raised when the workspace write lock cannot be acquired."""


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def json_dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def parse_json_arg(raw: str | None, default: Any) -> Any:
    if raw is None:
        return default
    return json.loads(raw)


def parse_links(raw_links: list[str]) -> list[dict[str, str]]:
    links: list[dict[str, str]] = []
    for raw in raw_links:
        parts = raw.split(":")
        if len(parts) not in (2, 3):
            raise ValueError(
                f"Invalid link '{raw}'. Use entity_type:entity_id[:relation]."
            )
        entity_type, entity_id = parts[0].strip(), parts[1].strip()
        relation = parts[2].strip() if len(parts) == 3 else "related_to"
        if not entity_type or not entity_id or not relation:
            raise ValueError(
                f"Invalid link '{raw}'. Empty components are not allowed."
            )
        entity_type = normalize_entity_type(entity_type)
        links.append(
            {
                "entity_type": entity_type,
                "entity_id": entity_id,
                "relation": relation,
            }
        )
    return links


def normalize_entity_type(entity_type: str) -> str:
    if entity_type not in ENTITY_TABLES:
        allowed = ", ".join(sorted(ENTITY_TABLES))
        raise ValueError(f"Unknown entity type '{entity_type}'. Allowed: {allowed}")
    return entity_type


def table_for_entity(entity_type: str) -> str:
    return ENTITY_TABLES[normalize_entity_type(entity_type)]


def find_workspace_root(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in [current] + list(current.parents):
        if (candidate / ".git").exists():
            return candidate
        if (candidate / ".ai").exists():
            return candidate
    return current


def resolve_workspace_root(explicit_workspace: str | None) -> Path:
    if explicit_workspace:
        return Path(explicit_workspace).resolve()
    return find_workspace_root()


def resolve_engagement_root(explicit_workspace: str | None = None) -> Path:
    workspace_root = resolve_workspace_root(explicit_workspace)
    return workspace_root / ".ai" / "engagement"


def bootstrap_layout(engagement_root: Path) -> None:
    (engagement_root / "evidence" / "sha256").mkdir(parents=True, exist_ok=True)
    (engagement_root / "exports").mkdir(parents=True, exist_ok=True)
    (engagement_root / "backups").mkdir(parents=True, exist_ok=True)


def lock_path_for_root(engagement_root: Path) -> Path:
    return engagement_root / LOCK_FILE_NAME


def schema_sql_path() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "engagement.sql"


def litestream_template_path() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "litestream.yml.template"


def db_path_for_root(engagement_root: Path) -> Path:
    return engagement_root / DB_NAME


def connect_store(explicit_workspace: str | None = None) -> tuple[sqlite3.Connection, Path]:
    engagement_root = resolve_engagement_root(explicit_workspace)
    bootstrap_layout(engagement_root)
    db_path = db_path_for_root(engagement_root)
    connection = sqlite3.connect(str(db_path), timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=FULL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.executescript(schema_sql_path().read_text())
    with connection:
        connection.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
            ("schema_version", SCHEMA_VERSION),
        )
        connection.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
            ("workspace_root", str(engagement_root.parent.parent.resolve())),
        )
        connection.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
            ("last_opened_at", utc_now()),
        )
    return connection, engagement_root


def connect_read_store(explicit_workspace: str | None = None) -> tuple[sqlite3.Connection, Path]:
    engagement_root = resolve_engagement_root(explicit_workspace)
    db_path = db_path_for_root(engagement_root)
    if not db_path.exists():
        raise ValueError(
            f"Engagement store does not exist at '{db_path}'. Run init_store.py first."
        )
    connection = sqlite3.connect(str(db_path), timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=5000")
    return connection, engagement_root


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def ensure_actor(connection: sqlite3.Connection, actor_id: str | None) -> str | None:
    if not actor_id:
        return None
    with connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO actors(id, kind, name, created_at)
            VALUES(?, 'agent', ?, ?)
            """,
            (actor_id, actor_id, utc_now()),
        )
    return actor_id


def ensure_run(
    connection: sqlite3.Connection, run_id: str | None, actor_id: str | None, command: str | None = None
) -> str | None:
    if not run_id:
        return None
    with connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO runs(id, actor_id, command, notes, created_at)
            VALUES(?, ?, ?, NULL, ?)
            """,
            (run_id, actor_id, command, utc_now()),
        )
    return run_id


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def record_event(
    connection: sqlite3.Connection,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any],
    actor_id: str | None,
    run_id: str | None,
) -> None:
    connection.execute(
        """
        INSERT INTO events(event_id, event_type, entity_type, entity_id, actor_id, run_id, payload_json, created_at)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            new_id("evt"),
            event_type,
            entity_type,
            entity_id,
            actor_id,
            run_id,
            json_dumps(payload),
            utc_now(),
        ),
    )


def apply_links(
    connection: sqlite3.Connection,
    src_type: str,
    src_id: str,
    links: list[dict[str, str]],
) -> None:
    for link in links:
        connection.execute(
            """
            INSERT OR IGNORE INTO entity_links(src_type, src_id, dst_type, dst_id, relation, created_at)
            VALUES(?, ?, ?, ?, ?, ?)
            """,
            (
                src_type,
                src_id,
                link["entity_type"],
                link["entity_id"],
                link["relation"],
                utc_now(),
            ),
        )


def fetch_one(connection: sqlite3.Connection, table: str, entity_id: str) -> dict[str, Any]:
    row = connection.execute(f"SELECT * FROM {table} WHERE id = ?", (entity_id,)).fetchone()
    if row is None:
        raise ValueError(f"{table} record '{entity_id}' was not found")
    return row_to_dict(row) or {}


def upsert_attack_surface(
    connection: sqlite3.Connection,
    payload: dict[str, Any],
    actor_id: str | None,
    run_id: str | None,
    links: list[dict[str, str]],
) -> dict[str, Any]:
    entity_id = payload.get("id") or new_id("surface")
    now = utc_now()
    params_json = json_dumps(payload.get("params", []))
    tags_json = json_dumps(payload.get("tags", []))
    existing = connection.execute(
        "SELECT 1 FROM attack_surface WHERE id = ?", (entity_id,)
    ).fetchone()
    with connection:
        if existing:
            connection.execute(
                """
                UPDATE attack_surface
                SET asset = ?, host = ?, port = ?, scheme = ?, path = ?, method = ?, params_json = ?,
                    auth_context = ?, source_ref = ?, notes = ?, tags_json = ?, confidence = ?, status = ?,
                    last_seen_at = ?
                WHERE id = ?
                """,
                (
                    payload.get("asset"),
                    payload.get("host"),
                    payload.get("port"),
                    payload.get("scheme"),
                    payload.get("path"),
                    payload.get("method"),
                    params_json,
                    payload.get("auth_context"),
                    payload.get("source_ref"),
                    payload.get("notes"),
                    tags_json,
                    payload.get("confidence", "medium"),
                    payload.get("status", "candidate"),
                    now,
                    entity_id,
                ),
            )
            event_type = "surface.updated"
        else:
            connection.execute(
                """
                INSERT INTO attack_surface(
                    id, asset, host, port, scheme, path, method, params_json, auth_context,
                    source_ref, notes, tags_json, confidence, status, first_seen_at, last_seen_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entity_id,
                    payload.get("asset"),
                    payload.get("host"),
                    payload.get("port"),
                    payload.get("scheme"),
                    payload.get("path"),
                    payload.get("method"),
                    params_json,
                    payload.get("auth_context"),
                    payload.get("source_ref"),
                    payload.get("notes"),
                    tags_json,
                    payload.get("confidence", "medium"),
                    payload.get("status", "candidate"),
                    now,
                    now,
                ),
            )
            event_type = "surface.discovered"
        apply_links(connection, "attack-surface", entity_id, links)
        record_event(connection, event_type, "attack-surface", entity_id, payload, actor_id, run_id)
    return fetch_one(connection, "attack_surface", entity_id)


def upsert_memory(
    connection: sqlite3.Connection,
    payload: dict[str, Any],
    actor_id: str | None,
    run_id: str | None,
    links: list[dict[str, str]],
) -> dict[str, Any]:
    entity_id = payload.get("id") or new_id("mem")
    now = utc_now()
    source_refs_json = json_dumps(payload.get("source_refs", []))
    existing = connection.execute("SELECT 1 FROM memory WHERE id = ?", (entity_id,)).fetchone()
    with connection:
        if existing:
            connection.execute(
                """
                UPDATE memory
                SET kind = ?, title = ?, content = ?, scope = ?, status = ?, confidence = ?,
                    source_refs_json = ?, next_step = ?, supersedes_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    payload["kind"],
                    payload.get("title"),
                    payload["content"],
                    payload.get("scope"),
                    payload.get("status", "active"),
                    payload.get("confidence", "medium"),
                    source_refs_json,
                    payload.get("next_step"),
                    payload.get("supersedes_id"),
                    now,
                    entity_id,
                ),
            )
            event_type = "memory.updated"
        else:
            connection.execute(
                """
                INSERT INTO memory(
                    id, kind, title, content, scope, status, confidence, source_refs_json,
                    next_step, supersedes_id, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entity_id,
                    payload["kind"],
                    payload.get("title"),
                    payload["content"],
                    payload.get("scope"),
                    payload.get("status", "active"),
                    payload.get("confidence", "medium"),
                    source_refs_json,
                    payload.get("next_step"),
                    payload.get("supersedes_id"),
                    now,
                    now,
                ),
            )
            event_type = "memory.added"
        apply_links(connection, "memory", entity_id, links)
        record_event(connection, event_type, "memory", entity_id, payload, actor_id, run_id)
    return fetch_one(connection, "memory", entity_id)


def upsert_finding(
    connection: sqlite3.Connection,
    payload: dict[str, Any],
    actor_id: str | None,
    run_id: str | None,
    links: list[dict[str, str]],
) -> dict[str, Any]:
    entity_id = payload.get("id") or new_id("finding")
    now = utc_now()
    existing = connection.execute("SELECT 1 FROM findings WHERE id = ?", (entity_id,)).fetchone()
    with connection:
        if existing:
            connection.execute(
                """
                UPDATE findings
                SET title = ?, bug_class = ?, severity = ?, confidence = ?, status = ?, asset = ?,
                    boundary_crossed = ?, repro_status = ?, summary = ?, evidence_summary = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    payload["title"],
                    payload["bug_class"],
                    payload.get("severity", "medium"),
                    payload.get("confidence", "medium"),
                    payload.get("status", "candidate"),
                    payload.get("asset"),
                    payload.get("boundary_crossed"),
                    payload.get("repro_status", "suspected"),
                    payload.get("summary"),
                    payload.get("evidence_summary"),
                    now,
                    entity_id,
                ),
            )
            event_type = "finding.updated"
        else:
            connection.execute(
                """
                INSERT INTO findings(
                    id, title, bug_class, severity, confidence, status, asset, boundary_crossed,
                    repro_status, summary, evidence_summary, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entity_id,
                    payload["title"],
                    payload["bug_class"],
                    payload.get("severity", "medium"),
                    payload.get("confidence", "medium"),
                    payload.get("status", "candidate"),
                    payload.get("asset"),
                    payload.get("boundary_crossed"),
                    payload.get("repro_status", "suspected"),
                    payload.get("summary"),
                    payload.get("evidence_summary"),
                    now,
                    now,
                ),
            )
            event_type = "finding.created"
        apply_links(connection, "finding", entity_id, links)
        record_event(connection, event_type, "finding", entity_id, payload, actor_id, run_id)
    return fetch_one(connection, "findings", entity_id)


def upsert_intent(
    connection: sqlite3.Connection,
    payload: dict[str, Any],
    actor_id: str | None,
    run_id: str | None,
    links: list[dict[str, str]],
) -> dict[str, Any]:
    """Create or update one intent. New intents always start 'open' and unowned.

    State is not settable here: transitions go through claim_intent / settle_intent
    so the claim invariants (owner present while running, reason recorded when
    closing) cannot be skipped by a forward-dated update.
    """
    entity_id = payload.get("id") or new_id("intent")
    now = utc_now()
    existing = connection.execute(
        "SELECT 1 FROM intents WHERE id = ?", (entity_id,)
    ).fetchone()
    priority = int(payload.get("priority", 5))
    if not 0 <= priority <= 10:
        raise ValueError(f"priority must be between 0 and 10, got {priority}")
    with connection:
        if existing:
            connection.execute(
                """
                UPDATE intents
                SET summary = ?, goal_ref = ?, asset = ?, parent_refs_json = ?, scope_json = ?,
                    done_criteria = ?, priority = ?, source_refs_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    payload["summary"],
                    payload.get("goal_ref"),
                    payload.get("asset"),
                    json_dumps(payload.get("parent_refs", [])),
                    json_dumps(payload.get("scope", [])),
                    payload["done_criteria"],
                    priority,
                    json_dumps(payload.get("source_refs", [])),
                    now,
                    entity_id,
                ),
            )
            event_type = "intent.updated"
        else:
            connection.execute(
                """
                INSERT INTO intents(
                    id, summary, goal_ref, asset, parent_refs_json, scope_json, done_criteria,
                    priority, state, owner, claimed_at, attempts, source_refs_json,
                    created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'open', NULL, NULL, 0, ?, ?, ?)
                """,
                (
                    entity_id,
                    payload["summary"],
                    payload.get("goal_ref"),
                    payload.get("asset"),
                    json_dumps(payload.get("parent_refs", [])),
                    json_dumps(payload.get("scope", [])),
                    payload["done_criteria"],
                    priority,
                    json_dumps(payload.get("source_refs", [])),
                    now,
                    now,
                ),
            )
            event_type = "intent.dispatched"
        apply_links(connection, "intent", entity_id, links)
        record_event(connection, event_type, "intent", entity_id, payload, actor_id, run_id)
    return fetch_one(connection, "intents", entity_id)


def claim_intent(
    connection: sqlite3.Connection,
    intent_id: str,
    owner: str,
    actor_id: str | None,
    run_id: str | None,
) -> dict[str, Any]:
    """Atomically move an open intent to running under `owner`.

    Returns the claimed row. Raises if the intent is not open — a second claimant
    loses the race rather than silently overwriting the first one's ownership.
    """
    now = utc_now()
    with connection:
        result = connection.execute(
            """
            UPDATE intents
            SET state = 'running', owner = ?, claimed_at = ?, attempts = attempts + 1,
                updated_at = ?
            WHERE id = ? AND state = 'open'
            """,
            (owner, now, now, intent_id),
        )
    if result.rowcount != 1:
        raise ValueError(
            f"Intent '{intent_id}' is not open, so it cannot be claimed "
            f"(already claimed by another agent, or already settled)"
        )
    record_event(connection, "intent.claimed", "intent", intent_id, {"owner": owner}, actor_id, run_id)
    return fetch_one(connection, "intents", intent_id)


def settle_intent(
    connection: sqlite3.Connection,
    intent_id: str,
    state: str,
    result: str | None,
    blocked_reason: str | None,
    actor_id: str | None,
    run_id: str | None,
) -> dict[str, Any]:
    """Close a running intent. `state` must be terminal.

    The CHECK constraints in the schema enforce the rest: a closed intent without a
    result or a reason is rejected, so 'done' can never mean 'ran out of time'.
    """
    if state not in INTENT_TERMINAL_STATES:
        raise ValueError(
            f"state must be one of {', '.join(INTENT_TERMINAL_STATES)}; got '{state}'"
        )
    if state != "dropped" and not (result or "").strip() and not (blocked_reason or "").strip():
        raise ValueError(
            f"closing intent '{intent_id}' as '{state}' needs --result or --blocked-reason: "
            "the frontier must record what was learned, not just that time ran out"
        )
    current = fetch_one(connection, "intents", intent_id)
    if current.get("state") != "running" and state != "dropped":
        raise ValueError(
            f"intent '{intent_id}' is in state '{current.get('state')}', not 'running'. "
            "Claim it first with claim_intent.py --id "
            f"{intent_id} --owner <name>; settling an unclaimed intent would let work be "
            "credited without ever appearing in flight, and would leave the claim/reap "
            "loop with nothing to track."
        )
    now = utc_now()
    with connection:
        connection.execute(
            """
            UPDATE intents
            SET state = ?, result = ?, blocked_reason = ?, owner = NULL, claimed_at = NULL,
                updated_at = ?
            WHERE id = ?
            """,
            (state, result, blocked_reason, now, intent_id),
        )
        record_event(
            connection,
            f"intent.{state}",
            "intent",
            intent_id,
            {"result": result, "blocked_reason": blocked_reason},
            actor_id,
            run_id,
        )
    return fetch_one(connection, "intents", intent_id)


def reap_expired_claims(
    connection: sqlite3.Connection,
    ttl_seconds: int,
    actor_id: str | None,
    run_id: str | None,
) -> list[dict[str, Any]]:
    """Return running intents whose claim is older than ttl_seconds to the frontier.

    A stranded claim is worse than a duplicate: the direction disappears from the
    planner's view while nothing is actually working on it. `attempts` survives the
    reap, so a direction that keeps being abandoned is visible as such.
    """
    cutoff = (
        dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=ttl_seconds)
    ).replace(microsecond=0).isoformat()
    stranded = connection.execute(
        """
        SELECT id, owner, claimed_at FROM intents
        WHERE state = 'running' AND (claimed_at IS NULL OR claimed_at < ?)
        """,
        (cutoff,),
    ).fetchall()
    reaped: list[dict[str, Any]] = []
    now = utc_now()
    with connection:
        for row in stranded:
            connection.execute(
                """
                UPDATE intents
                SET state = 'open', owner = NULL, claimed_at = NULL, updated_at = ?
                WHERE id = ? AND state = 'running'
                """,
                (now, row["id"]),
            )
            record_event(
                connection,
                "intent.reaped",
                "intent",
                row["id"],
                {"previous_owner": row["owner"], "claimed_at": row["claimed_at"]},
                actor_id,
                run_id,
            )
            reaped.append(
                {"id": row["id"], "previous_owner": row["owner"], "claimed_at": row["claimed_at"]}
            )
    return reaped


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def evidence_links_for(connection: sqlite3.Connection, entity_type: str, entity_id: str) -> list[str]:
    """Evidence ids attached to an entity, either directly or via a memory it came from."""
    rows = connection.execute(
        """
        SELECT dst_id FROM entity_links
        WHERE src_type = ? AND src_id = ? AND dst_type = 'evidence'
        """,
        (entity_type, entity_id),
    ).fetchall()
    return [row["dst_id"] for row in rows]


def check_promotion_gate(
    connection: sqlite3.Connection,
    memory: dict[str, Any],
    *,
    repro_status: str,
    boundary_crossed: str | None,
) -> list[str]:
    """Return the reasons a memory may NOT yet be promoted into a finding.

    An empty list means the promotion is allowed. The gate exists because
    promotion is the one step where an unverified hypothesis quietly becomes a
    reportable issue, and once it is in `findings` nothing downstream re-asks.

    Rules, in the order they usually catch someone:
      1. A hypothesis needs high confidence. `low`/`medium` means the work is not done.
      2. A finding already marked reproduced/verified needs an attached artifact.
         Prose that says "PoC passed" is not an artifact; a file is.
      3. Every finding needs a named boundary that was crossed. Without it the
         impact is unstated, and an unstated impact is unreviewable.
      4. Dead-end and rejected memories cannot be promoted at all — that is what
         those states mean.
    """
    problems: list[str] = []
    kind = (memory.get("kind") or "").strip().lower()
    status = (memory.get("status") or "").strip().lower()
    confidence = (memory.get("confidence") or "").strip().lower()

    if kind in {"dead-end", "deadend", "dead_end"} or status in {"rejected", "disproven", "dead-end", "deadend"}:
        problems.append(
            f"memory '{memory.get('id')}' is recorded as a dead end (kind={kind!r}, status={status!r}); "
            "a refuted direction cannot become a finding. Record what would revive it as a new memory instead."
        )
    if kind == "hypothesis" and confidence != "high":
        problems.append(
            f"memory '{memory.get('id')}' is a hypothesis with confidence={confidence or 'unset'!r}; "
            "only a high-confidence hypothesis may be promoted. Either finish the verification and "
            "raise the confidence, or record it as a fact first."
        )
    if not (boundary_crossed or "").strip():
        problems.append(
            "--boundary-crossed is required: state the trust boundary or invariant the attacker "
            "actually crossed (e.g. 'withdrew another user's deposit', 'minted without collateral'). "
            "Without it the impact is unstated and the finding cannot be triaged."
        )
    strong_claim = repro_status.strip().lower().replace("_", "-")
    if strong_claim in {"confirmed", "reproduced", "verified", "proven", "proven-fork", "proven-local"}:
        has_evidence = bool(evidence_links_for(connection, "memory", str(memory.get("id"))))
        if not has_evidence:
            problems.append(
                f"--repro-status {repro_status!r} claims reproduction, but no evidence file is linked to "
                f"memory '{memory.get('id')}'. Run attach_evidence.py --entity-type memory --entity-id "
                f"{memory.get('id')} --file <artifact> first, or record the honest status "
                "(e.g. 'static-analysis-unexecuted')."
            )
    return problems


def attach_evidence_file(
    connection: sqlite3.Connection,
    engagement_root: Path,
    file_path: Path,
    actor_id: str | None,
    run_id: str | None,
    entity_type: str | None,
    entity_id: str | None,
    relation: str,
) -> dict[str, Any]:
    source = file_path.resolve()
    if not source.exists() or not source.is_file():
        raise ValueError(f"Evidence file '{source}' does not exist or is not a file")
    sha256 = hash_file(source)
    rel_path = Path("evidence") / "sha256" / sha256[:2] / sha256[2:4] / sha256
    dest = engagement_root / rel_path
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        shutil.copy2(source, dest)
    entity_record = connection.execute(
        "SELECT id FROM evidence WHERE sha256 = ?", (sha256,)
    ).fetchone()
    evidence_id = entity_record["id"] if entity_record else new_id("evidence")
    payload = {
        "sha256": sha256,
        "rel_path": str(rel_path),
        "original_name": source.name,
        "size_bytes": source.stat().st_size,
        "mime_type": None,
    }
    if entity_type:
        entity_type = normalize_entity_type(entity_type)
    with connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO evidence(id, sha256, rel_path, original_name, mime_type, size_bytes, created_at)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            """,
            (
                evidence_id,
                sha256,
                str(rel_path),
                source.name,
                None,
                source.stat().st_size,
                utc_now(),
            ),
        )
        if entity_type and entity_id:
            connection.execute(
                """
                INSERT OR IGNORE INTO entity_links(src_type, src_id, dst_type, dst_id, relation, created_at)
                VALUES(?, ?, 'evidence', ?, ?, ?)
                """,
                (entity_type, entity_id, evidence_id, relation, utc_now()),
            )
        record_event(connection, "evidence.attached", "evidence", evidence_id, payload, actor_id, run_id)
    return fetch_one(connection, "evidence", evidence_id)


def export_rows(connection: sqlite3.Connection, entity: str) -> list[dict[str, Any]]:
    table = table_for_entity(entity)
    rows = connection.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
    return [row_to_dict(row) or {} for row in rows]


def query_rows(
    connection: sqlite3.Connection,
    entity: str,
    filters: dict[str, Any],
) -> list[dict[str, Any]]:
    rows, _, _ = query_page(connection, entity, filters)
    return rows


def query_page(
    connection: sqlite3.Connection,
    entity: str,
    filters: dict[str, Any],
) -> tuple[list[dict[str, Any]], int, bool]:
    """Run one filtered page and report the true total alongside it.

    The count runs over the same WHERE clause, so a caller that asks for 50 sees
    "50 of 312" instead of assuming it read everything. Without this a long
    engagement looks complete after page one.
    """
    table = table_for_entity(entity)
    where: list[str] = []
    params: list[Any] = []
    direct_filters = {
        "id": "id",
        "status": "status",
        "host": "host",
        "asset": "asset",
        "kind": "kind",
        "bug_class": "bug_class",
        "goal_ref": "goal_ref",
        "owner": "owner",
    }
    for key, column in direct_filters.items():
        value = filters.get(key)
        if value is not None and column in table_columns(connection, table):
            where.append(f"{column} = ?")
            params.append(value)
    search = filters.get("search")
    if search:
        search_columns = [
            column
            for column in ("title", "content", "summary", "notes", "host", "path", "asset")
            if column in table_columns(connection, table)
        ]
        if search_columns:
            where.append("(" + " OR ".join(f"{column} LIKE ?" for column in search_columns) + ")")
            params.extend([f"%{search}%"] * len(search_columns))
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = connection.execute(
        f"SELECT COUNT(*) FROM {table}{clause}", params
    ).fetchone()[0]
    limit = int(filters.get("limit", 50))
    rows = connection.execute(
        f"SELECT * FROM {table}{clause} ORDER BY rowid DESC LIMIT ?",
        [*params, limit],
    ).fetchall()
    return [row_to_dict(row) or {} for row in rows], total, total > len(rows)


def table_exists(connection: sqlite3.Connection, table: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


def table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return {row["name"] for row in rows}


def emit_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True))


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace", help="Workspace root. Defaults to the nearest parent with .git or .ai.")
    parser.add_argument("--actor-id", help="Stable actor identifier for the writer.")
    parser.add_argument("--run-id", help="Stable run identifier for a larger investigative session.")
    parser.add_argument(
        "--link",
        action="append",
        default=[],
        help="Relation to another entity in entity_type:entity_id[:relation] format. Repeat as needed.",
    )


def add_lock_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--lock-timeout",
        type=float,
        default=DEFAULT_LOCK_TIMEOUT,
        help=f"Seconds to wait for the workspace write lock. Default: {DEFAULT_LOCK_TIMEOUT}.",
    )
    parser.add_argument(
        "--non-blocking",
        action="store_true",
        help="Fail immediately if another process already holds the workspace write lock.",
    )


@contextlib.contextmanager
def acquire_write_lock(
    engagement_root: Path,
    timeout: float = DEFAULT_LOCK_TIMEOUT,
    non_blocking: bool = False,
) -> Iterator[tuple[Any, Path]]:
    bootstrap_layout(engagement_root)
    lock_path = lock_path_for_root(engagement_root)
    deadline = time.monotonic() + max(timeout, 0.0)
    lock_handle = lock_path.open("a+", encoding="utf-8")
    lock_handle.write("")
    lock_handle.flush()
    flags = fcntl.LOCK_EX | fcntl.LOCK_NB
    try:
        while True:
            try:
                fcntl.flock(lock_handle.fileno(), flags)
                break
            except BlockingIOError:
                if non_blocking:
                    raise LockAcquisitionError(
                        f"Workspace write lock is busy: {lock_path}"
                    ) from None
                if time.monotonic() >= deadline:
                    raise LockAcquisitionError(
                        f"Timed out waiting for workspace write lock after {timeout:.1f}s: {lock_path}"
                    ) from None
                time.sleep(LOCK_POLL_INTERVAL)
        yield lock_handle, lock_path
    finally:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        finally:
            lock_handle.close()


@contextlib.contextmanager
def connect_locked_store(
    explicit_workspace: str | None = None,
    lock_timeout: float = DEFAULT_LOCK_TIMEOUT,
    non_blocking: bool = False,
) -> Iterator[tuple[sqlite3.Connection, Path, Path]]:
    engagement_root = resolve_engagement_root(explicit_workspace)
    with acquire_write_lock(
        engagement_root,
        timeout=lock_timeout,
        non_blocking=non_blocking,
    ) as (_, lock_path):
        connection, engagement_root = connect_store(explicit_workspace)
        try:
            yield connection, engagement_root, lock_path
        finally:
            connection.close()


def emit_error(
    message: str,
    *,
    code: str,
    exit_code: int = 1,
    extra: dict[str, Any] | None = None,
) -> None:
    payload: dict[str, Any] = {"ok": False, "error": {"code": code, "message": message}}
    if extra:
        payload["error"].update(extra)
    emit_json(payload)
    raise SystemExit(exit_code)


def run_cli(callback: Callable[[], T]) -> T:
    try:
        return callback()
    except SystemExit:
        raise
    except LockAcquisitionError as exc:
        emit_error(str(exc), code="lock_unavailable")
    except json.JSONDecodeError as exc:
        emit_error(
            f"Invalid JSON input: {exc.msg}",
            code="invalid_json",
            extra={"line": exc.lineno, "column": exc.colno},
        )
    except sqlite3.IntegrityError as exc:
        emit_error(str(exc), code="integrity_error")
    except sqlite3.OperationalError as exc:
        emit_error(str(exc), code="sqlite_operational_error")
    except ValueError as exc:
        emit_error(str(exc), code="invalid_input")
    except Exception as exc:
        emit_error(f"Unexpected internal error: {exc}", code="internal_error")
    raise AssertionError("unreachable")
