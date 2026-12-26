#!/usr/bin/env python3
"""Export current-state tables as JSONL files."""

from __future__ import annotations

import argparse
import json

from engagement_store import add_common_arguments, connect_read_store, export_rows, run_cli


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    parser.add_argument(
        "--entities",
        nargs="+",
        choices=["attack-surface", "memory", "finding", "evidence", "event"],
        default=["attack-surface", "memory", "finding"],
        help="Entity types to export. Defaults to attack-surface memory finding.",
    )
    args = parser.parse_args()

    connection, engagement_root = connect_read_store(args.workspace)
    try:
        exports_root = engagement_root / "exports"
        exports_root.mkdir(parents=True, exist_ok=True)
        written: dict[str, str] = {}
        for entity in args.entities:
            rows = export_rows(connection, entity)
            out_path = exports_root / f"{entity}.jsonl"
            with out_path.open("w", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(row, sort_keys=True, ensure_ascii=True) + "\n")
            written[entity] = str(out_path)
        print(json.dumps({"ok": True, "exports": written, "engagement_root": str(engagement_root)}, indent=2))
    finally:
        connection.close()


if __name__ == "__main__":
    run_cli(main)
