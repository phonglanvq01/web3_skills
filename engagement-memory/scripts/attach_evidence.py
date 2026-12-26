#!/usr/bin/env python3
"""Store a local artifact as immutable evidence and optionally link it to an entity."""

from __future__ import annotations

import argparse
from pathlib import Path

from engagement_store import (
    add_common_arguments,
    add_lock_arguments,
    attach_evidence_file,
    connect_locked_store,
    emit_json,
    ensure_actor,
    ensure_run,
    run_cli,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--file", required=True, help="Local artifact path to attach.")
    parser.add_argument("--entity-type", help="Optional entity type to link the evidence to.")
    parser.add_argument("--entity-id", help="Optional entity id to link the evidence to.")
    parser.add_argument("--relation", default="evidence_for")
    args = parser.parse_args()

    if bool(args.entity_type) != bool(args.entity_id):
        raise ValueError("--entity-type and --entity-id must be provided together")
    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id)
        run_id = ensure_run(connection, args.run_id, actor_id, command="attach_evidence.py")
        row = attach_evidence_file(
            connection,
            engagement_root,
            Path(args.file),
            actor_id,
            run_id,
            args.entity_type,
            args.entity_id,
            args.relation,
        )
        emit_json(
            {
                "ok": True,
                "entity": "evidence",
                "row": row,
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
            }
        )


if __name__ == "__main__":
    run_cli(main)
