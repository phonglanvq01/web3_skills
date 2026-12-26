#!/usr/bin/env python3
"""Run WAL checkpoint and optional integrity checks."""

from __future__ import annotations

import argparse

from engagement_store import (
    add_common_arguments,
    add_lock_arguments,
    connect_locked_store,
    emit_json,
    run_cli,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--truncate", action="store_true", help="Use wal_checkpoint(TRUNCATE) instead of PASSIVE.")
    parser.add_argument("--integrity-check", action="store_true", help="Run PRAGMA integrity_check after checkpoint.")
    args = parser.parse_args()

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        mode = "TRUNCATE" if args.truncate else "PASSIVE"
        checkpoint_row = connection.execute(f"PRAGMA wal_checkpoint({mode})").fetchone()
        result = {
            "ok": True,
            "mode": mode,
            "checkpoint": list(checkpoint_row) if checkpoint_row is not None else None,
            "engagement_root": str(engagement_root),
            "lock_path": str(lock_path),
        }
        if args.integrity_check:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()
            result["integrity_check"] = integrity[0] if integrity is not None else None
        emit_json(result)


if __name__ == "__main__":
    run_cli(main)
