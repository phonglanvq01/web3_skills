#!/usr/bin/env python3
"""Bootstrap the engagement store for the current workspace."""

from __future__ import annotations

import argparse
import json
import shutil

from engagement_store import (
    add_common_arguments,
    add_lock_arguments,
    connect_locked_store,
    db_path_for_root,
    emit_json,
    ensure_actor,
    ensure_run,
    litestream_template_path,
    resolve_workspace_root,
    run_cli,
    lock_path_for_root,
    utc_now,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument(
        "--copy-litestream-template",
        action="store_true",
        help="Copy the bundled Litestream template into .ai/engagement/ if it is missing.",
    )
    args = parser.parse_args()

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id)
        run_id = ensure_run(connection, args.run_id, actor_id, command="init_store.py")

        template_dest = engagement_root / "litestream.yml.template"
        if args.copy_litestream_template and not template_dest.exists():
            shutil.copy2(litestream_template_path(), template_dest)

        meta = {
            "initialized_at": utc_now(),
            "workspace_root": str(resolve_workspace_root(args.workspace)),
            "engagement_root": str(engagement_root),
            "db_path": str(db_path_for_root(engagement_root)),
            "lock_path": str(lock_path_for_root(engagement_root)),
            "litestream_template": str(template_dest) if template_dest.exists() else None,
            "actor_id": actor_id,
            "run_id": run_id,
        }
        (engagement_root / "meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
        emit_json(
            {
                "ok": True,
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
                "meta": meta,
            }
        )


if __name__ == "__main__":
    run_cli(main)
