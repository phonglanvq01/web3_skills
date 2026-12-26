#!/usr/bin/env python3
"""Claim one open intent for this worker, so two agents cannot run the same direction.

Called by the worker itself at the start of its run, never by the planner. The
claim is what makes the frontier truthful: an intent in state 'running' is being
worked, and that statement is backed by a row with this owner's name on it.

  claim_intent.py --id intent_abc --owner worker-3
  claim_intent.py --next --owner worker-3 --priority-min 5

--next claims the highest-priority open intent, which is what a pooled worker
wants. It fails loudly when the claim is already taken instead of silently
overwriting: the second claimant learning it lost is the whole point.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engagement-memory" / "scripts"))

from engagement_store import (  # noqa: E402
    add_common_arguments,
    add_lock_arguments,
    claim_intent,
    connect_locked_store,
    emit_json,
    ensure_actor,
    ensure_run,
    run_cli,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--id", help="Intent id to claim.")
    parser.add_argument("--next", action="store_true", help="Claim the highest-priority open intent.")
    parser.add_argument("--owner", required=True, help="Stable name for this worker, e.g. worker-3.")
    parser.add_argument("--priority-min", type=int, default=0, help="With --next: skip lower priorities.")
    args = parser.parse_args()

    if not args.id and not args.next:
        raise ValueError("pass --id or --next")

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id or args.owner)
        run_id = ensure_run(connection, args.run_id, actor_id, command="claim_intent.py")

        target = args.id
        if target is None:
            row = connection.execute(
                "SELECT id FROM intents WHERE state = 'open' AND priority >= ? "
                "ORDER BY priority DESC, created_at ASC LIMIT 1",
                (args.priority_min,),
            ).fetchone()
            if row is None:
                emit_json(
                    {
                        "ok": True,
                        "claimed": None,
                        "reason": "no open intent matches; the frontier is empty",
                        "engagement_root": str(engagement_root),
                    }
                )
                return
            target = row["id"]

        claimed = claim_intent(connection, target, args.owner, actor_id, run_id)
        emit_json(
            {
                "ok": True,
                "claimed": claimed,
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
            }
        )


if __name__ == "__main__":
    run_cli(main)
