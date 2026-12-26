#!/usr/bin/env python3
"""Return abandoned intent claims to the frontier.

A worker that crashes, runs out of context, or is killed leaves its intent in
state 'running'. Nothing is working on it, but the planner sees it as live — so
the direction is silently lost while the overview says work is in flight. This is
the failure mode that looks like progress.

Run it at the start of every planning round. It is cheap and idempotent.

  reap_intents.py                 # default TTL
  reap_intents.py --ttl 900       # shorter lease, for small fast directions
  reap_intents.py --dry-run       # show what would be returned, change nothing

The TTL should exceed the longest honest worker run, because reaping a live claim
lets two agents write the same direction. Default is one hour.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engagement-memory" / "scripts"))

from engagement_store import (  # noqa: E402
    INTENT_CLAIM_TTL_SECONDS,
    add_common_arguments,
    add_lock_arguments,
    connect_locked_store,
    emit_json,
    ensure_actor,
    ensure_run,
    reap_expired_claims,
    run_cli,
    utc_now,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--ttl", type=int, default=INTENT_CLAIM_TTL_SECONDS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.dry_run:
        # Read path: never take the write lock, never run the schema. A dry run that
        # opens the write store would create the intents table and bump meta rows as
        # a side effect of merely looking — on a store the caller only meant to inspect.
        from datetime import datetime, timedelta, timezone

        from engagement_store import connect_read_store, table_exists

        connection, engagement_root = connect_read_store(args.workspace)
        try:
            if not table_exists(connection, "intents"):
                emit_json(
                    {
                        "ok": True,
                        "dry_run": True,
                        "would_reap": [],
                        "count": 0,
                        "note": "this store has no intents table yet; nothing to reap. "
                        "Run init_store.py when you want to start planning here.",
                        "checked_at": utc_now(),
                        "engagement_root": str(engagement_root),
                    }
                )
                return
            cutoff = (
                datetime.now(timezone.utc) - timedelta(seconds=args.ttl)
            ).replace(microsecond=0).isoformat()
            stranded = [
                {"id": r["id"], "previous_owner": r["owner"], "claimed_at": r["claimed_at"]}
                for r in connection.execute(
                    "SELECT id, owner, claimed_at FROM intents WHERE state = 'running' "
                    "AND (claimed_at IS NULL OR claimed_at < ?)",
                    (cutoff,),
                )
            ]
            emit_json(
                {
                    "ok": True,
                    "dry_run": True,
                    "would_reap": stranded,
                    "count": len(stranded),
                    "checked_at": utc_now(),
                    "engagement_root": str(engagement_root),
                }
            )
        finally:
            connection.close()
        return

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id)
        run_id = ensure_run(connection, args.run_id, actor_id, command="reap_intents.py")

        reaped = reap_expired_claims(connection, args.ttl, actor_id, run_id)
        emit_json(
            {
                "ok": True,
                "reaped": reaped,
                "count": len(reaped),
                "checked_at": utc_now(),
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
            }
        )


if __name__ == "__main__":
    run_cli(main)
