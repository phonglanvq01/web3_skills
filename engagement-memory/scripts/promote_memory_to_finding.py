#!/usr/bin/env python3
"""Promote a memory record into a finding and link the two entities."""

from __future__ import annotations

import argparse
from typing import Any

from engagement_store import (
    add_common_arguments,
    add_lock_arguments,
    check_promotion_gate,
    connect_locked_store,
    emit_error,
    emit_json,
    ensure_actor,
    ensure_run,
    fetch_one,
    record_event,
    run_cli,
    upsert_finding,
    utc_now,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--memory-id", required=True)
    parser.add_argument("--finding-id")
    parser.add_argument("--title")
    parser.add_argument("--bug-class", required=True)
    parser.add_argument("--severity", default="medium")
    parser.add_argument("--confidence", default="medium")
    parser.add_argument("--status", default="candidate")
    parser.add_argument("--asset")
    parser.add_argument("--boundary-crossed")
    parser.add_argument(
        "--repro-status",
        default="suspected",
        help=(
            "How far the reproduction actually got (reproduced / proven-fork / "
            "static-analysis-unexecuted / suspected ...). Claims of reproduction "
            "require a linked evidence file."
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Promote despite gate findings. Every override is recorded in the event log.",
    )
    parser.add_argument("--summary")
    parser.add_argument("--evidence-summary")
    args = parser.parse_args()

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id)
        run_id = ensure_run(connection, args.run_id, actor_id, command="promote_memory_to_finding.py")
        memory_row = fetch_one(connection, "memory", args.memory_id)
        problems = check_promotion_gate(
            connection,
            memory_row,
            repro_status=args.repro_status,
            boundary_crossed=args.boundary_crossed,
        )
        if problems and not args.force:
            emit_error(
                "Promotion refused: this memory does not yet meet the finding bar.",
                code="promotion_gate_failed",
                extra={"problems": problems, "memory_id": args.memory_id},
            )
        summary = args.summary or memory_row["content"]
        finding_row = upsert_finding(
            connection,
            {
                "id": args.finding_id,
                "title": args.title or memory_row.get("title") or f"Promoted from {args.memory_id}",
                "bug_class": args.bug_class,
                "severity": args.severity,
                "confidence": args.confidence,
                "status": args.status,
                "asset": args.asset,
                "boundary_crossed": args.boundary_crossed,
                "repro_status": args.repro_status,
                "summary": summary,
                "evidence_summary": args.evidence_summary,
            },
            actor_id,
            run_id,
            [{"entity_type": "memory", "entity_id": args.memory_id, "relation": "promoted_from"}],
        )
        with connection:
            connection.execute(
                "UPDATE memory SET status = ?, updated_at = ? WHERE id = ?",
                ("promoted", utc_now(), args.memory_id),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO entity_links(src_type, src_id, dst_type, dst_id, relation, created_at)
                VALUES('memory', ?, 'finding', ?, 'promoted_to', ?)
                """,
                (args.memory_id, finding_row["id"], utc_now()),
            )
            record_event(
                connection,
                "memory.promoted",
                "memory",
                args.memory_id,
                {
                    "finding_id": finding_row["id"],
                    "gate_overridden": bool(problems),
                    "gate_problems": problems,
                },
                actor_id,
                run_id,
            )
        payload: dict[str, Any] = {
            "ok": True,
            "memory": fetch_one(connection, "memory", args.memory_id),
            "finding": finding_row,
            "engagement_root": str(engagement_root),
            "lock_path": str(lock_path),
        }
        if problems:
            payload["gate_overridden"] = True
            payload["gate_problems"] = problems
        emit_json(payload)


if __name__ == "__main__":
    run_cli(main)
