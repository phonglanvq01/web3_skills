#!/usr/bin/env python3
"""Close an intent with an outcome, optionally linking what it produced.

The states here are deliberately not interchangeable:

  done       the work reached the done-criteria
  blocked    an external obstacle stopped it (missing access, dead RPC, no source)
  exhausted  the budget ended before the question was answered
  dropped    the direction was withdrawn; it no longer applies

'exhausted' and 'blocked' are honesty states, not failures — a direction that was
cut off mid-way is re-dispatchable, while one marked 'done' is closed. Writing
'done' because the worker stopped is the single easiest way to lose a thread, so
'done' requires a result that states what was learned.

  settle_intent.py --id intent_abc --state done --result "no reentrancy: all state writes precede the call"
  settle_intent.py --id intent_abc --state blocked --blocked-reason "archive RPC does not serve block 19_000_000"
  settle_intent.py --id intent_abc --state done --result "..." --link finding:finding_123:produced
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engagement-memory" / "scripts"))

from engagement_store import (  # noqa: E402
    INTENT_TERMINAL_STATES,
    add_common_arguments,
    add_lock_arguments,
    apply_links,
    connect_locked_store,
    emit_json,
    ensure_actor,
    ensure_run,
    fetch_one,
    parse_links,
    run_cli,
    settle_intent,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--id", required=True)
    parser.add_argument("--state", required=True, choices=list(INTENT_TERMINAL_STATES))
    parser.add_argument("--result", help="One sentence: what this direction established.")
    parser.add_argument("--blocked-reason", help="Why it could not finish. Required for blocked/exhausted.")
    args = parser.parse_args()

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id)
        run_id = ensure_run(connection, args.run_id, actor_id, command="settle_intent.py")
        settled = settle_intent(
            connection,
            args.id,
            args.state,
            args.result,
            args.blocked_reason,
            actor_id,
            run_id,
        )
        links = parse_links(args.link)
        if links:
            with connection:
                apply_links(connection, "intent", args.id, links)
        emit_json(
            {
                "ok": True,
                "intent": settled,
                "linked": len(links),
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
            }
        )


if __name__ == "__main__":
    run_cli(main)
