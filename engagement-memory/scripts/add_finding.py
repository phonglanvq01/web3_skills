#!/usr/bin/env python3
"""Add or update a finding record."""

from __future__ import annotations

import argparse

from engagement_store import (
    add_common_arguments,
    add_lock_arguments,
    connect_locked_store,
    emit_json,
    ensure_actor,
    ensure_run,
    parse_links,
    run_cli,
    upsert_finding,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--id", help="Existing finding identifier to update.")
    parser.add_argument("--title", required=True)
    parser.add_argument("--bug-class", required=True)
    parser.add_argument("--severity", default="medium")
    parser.add_argument("--confidence", default="medium")
    parser.add_argument("--status", default="candidate")
    parser.add_argument("--asset")
    parser.add_argument("--boundary-crossed")
    parser.add_argument("--repro-status", default="suspected")
    parser.add_argument("--summary")
    parser.add_argument("--evidence-summary")
    args = parser.parse_args()

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id)
        run_id = ensure_run(connection, args.run_id, actor_id, command="add_finding.py")
        row = upsert_finding(
            connection,
            {
                "id": args.id,
                "title": args.title,
                "bug_class": args.bug_class,
                "severity": args.severity,
                "confidence": args.confidence,
                "status": args.status,
                "asset": args.asset,
                "boundary_crossed": args.boundary_crossed,
                "repro_status": args.repro_status,
                "summary": args.summary,
                "evidence_summary": args.evidence_summary,
            },
            actor_id,
            run_id,
            parse_links(args.link),
        )
        emit_json(
            {
                "ok": True,
                "entity": "finding",
                "row": row,
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
            }
        )


if __name__ == "__main__":
    run_cli(main)
