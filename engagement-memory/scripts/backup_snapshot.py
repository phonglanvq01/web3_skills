#!/usr/bin/env python3
"""Create a point-in-time SQLite snapshot with the backup API."""

from __future__ import annotations

import argparse
import sqlite3
import shutil
from pathlib import Path

from engagement_store import (
    add_common_arguments,
    add_lock_arguments,
    connect_locked_store,
    db_path_for_root,
    emit_json,
    run_cli,
    utc_now,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--destination", help="Optional explicit snapshot destination path.")
    args = parser.parse_args()

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        backups_root = engagement_root / "backups"
        timestamp = utc_now().replace(":", "").replace("+00:00", "Z")
        snapshot_path = backups_root / f"snapshot-{timestamp}.sqlite"
        if args.destination:
            snapshot_path = Path(args.destination).resolve()
            snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        destination = sqlite3.connect(str(snapshot_path))
        try:
            connection.backup(destination)
        finally:
            destination.close()
        latest_path = backups_root / "latest.snapshot.sqlite"
        if latest_path.exists():
            latest_path.unlink()
        shutil.copy2(snapshot_path, latest_path)
        emit_json(
            {
                "ok": True,
                "db_path": str(db_path_for_root(engagement_root)),
                "snapshot_path": str(snapshot_path),
                "latest_path": str(latest_path),
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
            }
        )


if __name__ == "__main__":
    run_cli(main)
