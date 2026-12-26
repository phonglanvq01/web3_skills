#!/usr/bin/env python3
"""One-shot situational snapshot for the planner: the whole engagement at a glance.

This exists so a planner (or a cold subagent) does not have to make six calls to
learn where the engagement stands. Everything the next decision depends on comes
back in one response:

  task        the goal text, if recorded
  frontier    open intents, highest priority first (what to dispatch next)
  running     claimed intents, with owner and claim age (what is in flight)
  done        recently closed intents, with result or reason
  counts      true totals per state, so "12 shown" is never mistaken for "12 exist"
  findings    per-status counts plus the open candidates
  memory      active hypotheses/facts and dead ends, capped
  stalled     directions dispatched repeatedly with nothing to show for it
  warnings    what the planner must not ignore this round

Stagnation is the one derived field. A direction whose normalized summary repeats
>= 3 times while no finding was produced after its first attempt is "grinding" —
the planner is re-asking the same question and getting the same non-answer.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engagement-memory" / "scripts"))

from engagement_store import (  # noqa: E402
    INTENT_CLAIM_TTL_SECONDS,
    INTENT_STATES,
    add_common_arguments,
    connect_read_store,
    emit_json,
    run_cli,
    utc_now,
)

# A direction must fail this many times, with no finding produced after its first
# attempt, before it is called stagnant. Three is the point where "it did not work"
# becomes "asking this way does not work".
STAGNATION_MIN_ATTEMPTS = 3


def normalize_direction(summary: str) -> str:
    """Collapse a summary to a comparison key: lowercase, digits -> '#'.

    Digits are the volatile part of these summaries (addresses, block numbers,
    line numbers, amounts); the shape of the direction is what repeats.
    """
    text = " ".join(summary.lower().split())
    return re.sub(r"\d+", "#", text)


def age_seconds(timestamp: str | None, now: str) -> int | None:
    if not timestamp:
        return None
    from datetime import datetime, timezone

    try:
        then = datetime.fromisoformat(timestamp)
    except ValueError:
        return None
    return int((datetime.fromisoformat(now) - then).total_seconds())


def rows(connection: sqlite3.Connection, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    return [{k: r[k] for k in r.keys()} for r in connection.execute(sql, params or []).fetchall()]


def count_by(connection: sqlite3.Connection, table: str, column: str) -> dict[str, int]:
    return {
        str(r[0]): r[1]
        for r in connection.execute(
            f"SELECT {column}, COUNT(*) FROM {table} GROUP BY {column} ORDER BY COUNT(*) DESC"
        ).fetchall()
    }


def detect_stagnation(
    closed: list[dict[str, Any]], findings: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Directions retried past usefulness with no finding to justify the effort."""
    keyed: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for row in closed:
        key = normalize_direction(row.get("summary") or "")
        if not key:
            continue
        entry = keyed.get(key)
        if entry is None:
            entry = {
                "key": key,
                "summary": row.get("summary"),
                "attempts": 0,
                "first_created_at": row.get("created_at"),
                "last_state": row.get("state"),
            }
            keyed[key] = entry
            order.append(key)
        entry["attempts"] += max(int(row.get("attempts") or 1), 1)
        entry["last_state"] = row.get("state")
        # The window that matters starts at the FIRST attempt: a finding that
        # predates this direction says nothing about whether the direction worked,
        # and taking whichever row happened to come back first would reopen that
        # window at random.
        created = row.get("created_at")
        if created and (not entry["first_created_at"] or created < entry["first_created_at"]):
            entry["first_created_at"] = created

    produced_since: dict[str, bool] = {}
    for key, entry in keyed.items():
        produced_since[key] = any(
            f.get("created_at") and entry["first_created_at"] and f["created_at"] > entry["first_created_at"]
            for f in findings
        )

    out = []
    for key in order:
        entry = keyed[key]
        if entry["attempts"] < STAGNATION_MIN_ATTEMPTS or produced_since.get(key):
            continue
        out.append(
            {
                "summary": entry["summary"],
                "attempts": entry["attempts"],
                "first_created_at": entry["first_created_at"],
                "last_state": entry["last_state"],
            }
        )
        if len(out) >= 5:
            break
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    parser.add_argument("--frontier-limit", type=int, default=20)
    parser.add_argument("--done-limit", type=int, default=12)
    parser.add_argument("--memory-limit", type=int, default=25)
    parser.add_argument("--finding-limit", type=int, default=15)
    parser.add_argument(
        "--claim-ttl",
        type=int,
        default=INTENT_CLAIM_TTL_SECONDS,
        help="Seconds after which a running claim is reported as possibly abandoned.",
    )
    args = parser.parse_args()

    connection, engagement_root = connect_read_store(args.workspace)
    now = utc_now()
    try:
        tables = {
            r[0]
            for r in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        warnings: list[str] = []
        if "intents" not in tables:
            warnings.append(
                "This store predates the intents table. Run init_store.py once to add it; "
                "until then the planner has no frontier and must plan from memory alone."
            )

        frontier = running = closed = []
        intent_counts: dict[str, int] = {}
        if "intents" in tables:
            intent_counts = count_by(connection, "intents", "state")
            frontier = rows(
                connection,
                "SELECT * FROM intents WHERE state = 'open' "
                "ORDER BY priority DESC, created_at ASC LIMIT ?",
                [args.frontier_limit],
            )
            running = rows(
                connection,
                "SELECT * FROM intents WHERE state = 'running' "
                "ORDER BY claimed_at ASC LIMIT ?",
                [args.frontier_limit],
            )
            closed = rows(
                connection,
                "SELECT * FROM intents WHERE state IN ('done','blocked','exhausted','dropped') "
                "ORDER BY updated_at DESC LIMIT ?",
                [args.done_limit],
            )

        for row in running:
            age = age_seconds(row.get("claimed_at"), now)
            row["claim_age_seconds"] = age
            if age is not None and age > args.claim_ttl:
                row["claim_expired"] = True
                warnings.append(
                    f"Intent {row['id']} has been claimed by {row.get('owner')!r} for {age}s "
                    f"(> ttl {args.claim_ttl}s). Its worker may be dead: run reap_intents.py, "
                    "or the direction is stranded and will never be re-dispatched."
                )

        all_closed = []
        if "intents" in tables:
            all_closed = rows(
                connection,
                "SELECT summary, state, attempts, created_at FROM intents "
                "WHERE state IN ('done','blocked','exhausted','dropped')",
            )
        findings_all = rows(
            connection, "SELECT id, title, status, severity, created_at FROM findings"
        ) if "findings" in tables else []

        stagnant = detect_stagnation(all_closed, findings_all)
        for item in stagnant:
            warnings.append(
                f"Direction appears stagnant ({item['attempts']} attempts, no finding since "
                f"{item['first_created_at']}): {item['summary'][:120]!r}. Do not re-dispatch it "
                "as-is; change the mechanism or record why it is closed."
            )

        active_count = intent_counts.get("open", 0) + intent_counts.get("running", 0)
        if active_count == 0:
            warnings.append(
                "HARD FLOOR: no open and no running intent. If the goal is unmet, this round MUST "
                "produce at least one intent — with nothing queued and nothing running, producing "
                "zero intents means the engagement has stopped, not that it is finished."
            )

        memory_rows = []
        memory_total = 0
        if "memory" in tables:
            memory_rows = rows(
                connection,
                "SELECT id, kind, title, status, confidence, next_step, updated_at FROM memory "
                "WHERE status NOT IN ('promoted') "
                "ORDER BY CASE confidence WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, "
                "updated_at DESC LIMIT ?",
                [args.memory_limit],
            )
            # The real count, not len(memory_rows): "25 shown" must never be read as
            # "25 exist". Same reason every other list here carries a total.
            memory_total = connection.execute(
                "SELECT COUNT(*) FROM memory WHERE status NOT IN ('promoted')"
            ).fetchone()[0]
            dead_ends = connection.execute(
                "SELECT COUNT(*) FROM memory WHERE kind IN ('dead-end','deadend','dead_end') "
                "OR status IN ('rejected','disproven','dead-end','deadend')"
            ).fetchone()[0]
        else:
            dead_ends = 0

        finding_rows = [f for f in findings_all if f.get("status") in {"candidate", "open", "hypothesis"}]

        emit_json(
            {
                "ok": True,
                "engagement_root": str(engagement_root),
                "generated_at": now,
                "counts": {
                    "intents_by_state": intent_counts,
                    "intents_total": sum(intent_counts.values()),
                    "active_intents": active_count,
                    "memory_total": memory_total,
                    "dead_ends": dead_ends,
                    "findings_total": len(findings_all),
                    "findings_by_status": count_by(connection, "findings", "status")
                    if "findings" in tables
                    else {},
                },
                "frontier": frontier,
                "running": running,
                "recently_closed": closed,
                "findings": {
                    "open_candidates": finding_rows[: args.finding_limit],
                    "shown": min(len(finding_rows), args.finding_limit),
                    "total_open": len(finding_rows),
                },
                "memory": {
                    "rows": memory_rows,
                    "shown": len(memory_rows),
                    "total": memory_total,
                    "has_more": memory_total > len(memory_rows),
                },
                "stagnant_directions": stagnant,
                "warnings": warnings,
            }
        )
    finally:
        connection.close()


if __name__ == "__main__":
    run_cli(main)
