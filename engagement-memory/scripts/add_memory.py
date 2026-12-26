#!/usr/bin/env python3
"""Add or update a memory record."""

from __future__ import annotations

import argparse

from engagement_store import (
    add_common_arguments,
    add_lock_arguments,
    connect_locked_store,
    emit_json,
    ensure_actor,
    ensure_run,
    parse_json_arg,
    parse_links,
    run_cli,
    upsert_memory,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--id", help="Existing memory identifier to update.")
    parser.add_argument("--kind", required=True, help="fact, hypothesis, decision, todo, or dead-end")
    parser.add_argument("--title")
    parser.add_argument("--content", required=True)
    parser.add_argument("--scope")
    parser.add_argument("--status", default="active")
    parser.add_argument("--confidence", default="medium")
    parser.add_argument("--source-refs-json", help="JSON array of source references.")
    parser.add_argument("--next-step")
    parser.add_argument("--supersedes-id")
    args = parser.parse_args()

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id)
        run_id = ensure_run(connection, args.run_id, actor_id, command="add_memory.py")
        row = upsert_memory(
            connection,
            {
                "id": args.id,
                "kind": args.kind,
                "title": args.title,
                "content": args.content,
                "scope": args.scope,
                "status": args.status,
                "confidence": args.confidence,
                "source_refs": parse_json_arg(args.source_refs_json, []),
                "next_step": args.next_step,
                "supersedes_id": args.supersedes_id,
            },
            actor_id,
            run_id,
            parse_links(args.link),
        )
        emit_json(
            {
                "ok": True,
                "entity": "memory",
                "row": row,
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
            }
        )


if __name__ == "__main__":
    run_cli(main)
