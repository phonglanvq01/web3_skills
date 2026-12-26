#!/usr/bin/env python3
"""Query records from the engagement store."""

from __future__ import annotations

import argparse

from engagement_store import add_common_arguments, connect_read_store, emit_json, query_page, run_cli


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    parser.add_argument(
        "--entity",
        required=True,
        choices=["attack-surface", "memory", "finding", "evidence", "event", "intent"],
    )
    parser.add_argument("--id")
    parser.add_argument("--status")
    parser.add_argument("--host")
    parser.add_argument("--asset")
    parser.add_argument("--kind")
    parser.add_argument("--bug-class")
    parser.add_argument("--goal-ref")
    parser.add_argument("--owner")
    parser.add_argument("--search")
    parser.add_argument("--limit", type=int, default=50)
    args = parser.parse_args()

    connection, engagement_root = connect_read_store(args.workspace)
    try:
        rows, total, has_more = query_page(
            connection,
            args.entity,
            {
                "id": args.id,
                "status": args.status,
                "host": args.host,
                "asset": args.asset,
                "kind": args.kind,
                "bug_class": args.bug_class,
                "goal_ref": args.goal_ref,
                "owner": args.owner,
                "search": args.search,
                "limit": args.limit,
            },
        )
        emit_json(
            {
                "ok": True,
                "entity": args.entity,
                "count": len(rows),
                "total": total,
                "has_more": has_more,
                "rows": rows,
                "engagement_root": str(engagement_root),
            }
        )
    finally:
        connection.close()


if __name__ == "__main__":
    run_cli(main)
