#!/usr/bin/env python3
"""Add or update an attack-surface record."""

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
    upsert_attack_surface,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--id", help="Existing surface identifier to update.")
    parser.add_argument("--asset")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--scheme")
    parser.add_argument("--path")
    parser.add_argument("--method")
    parser.add_argument("--params-json", help="JSON array of observed parameters.")
    parser.add_argument("--auth-context")
    parser.add_argument("--source-ref")
    parser.add_argument("--notes")
    parser.add_argument("--tags-json", help="JSON array of tags.")
    parser.add_argument("--confidence", default="medium")
    parser.add_argument("--status", default="candidate")
    args = parser.parse_args()

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id)
        run_id = ensure_run(connection, args.run_id, actor_id, command="add_attack_surface.py")
        row = upsert_attack_surface(
            connection,
            {
                "id": args.id,
                "asset": args.asset,
                "host": args.host,
                "port": args.port,
                "scheme": args.scheme,
                "path": args.path,
                "method": args.method,
                "params": parse_json_arg(args.params_json, []),
                "auth_context": args.auth_context,
                "source_ref": args.source_ref,
                "notes": args.notes,
                "tags": parse_json_arg(args.tags_json, []),
                "confidence": args.confidence,
                "status": args.status,
            },
            actor_id,
            run_id,
            parse_links(args.link),
        )
        emit_json(
            {
                "ok": True,
                "entity": "attack-surface",
                "row": row,
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
            }
        )


if __name__ == "__main__":
    run_cli(main)
