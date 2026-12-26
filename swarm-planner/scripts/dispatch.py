#!/usr/bin/env python3
"""Record exploration intents and render them as self-contained worker prompts.

Two jobs, one script, because they must not drift apart: what gets stored is what
gets rendered. A subagent starts cold — it has not seen the planner's reasoning,
the overview, or the conversation that produced this direction. The rendered
prompt is therefore the whole briefing, and it is built from the stored row, not
from a string the planner typed twice.

Usage:
  dispatch.py --file intents.json          # batch: [{"summary": ..., ...}, ...]
  dispatch.py --summary "..." --done-criteria "..." --asset 0xabc ...

Rendering without writing (to preview what a worker would receive):
  dispatch.py --render-only --file intents.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engagement-memory" / "scripts"))

from engagement_store import (  # noqa: E402
    add_common_arguments,
    add_lock_arguments,
    connect_locked_store,
    emit_json,
    ensure_actor,
    ensure_run,
    parse_links,
    run_cli,
    upsert_intent,
)

REQUIRED_FIELDS = ("summary", "done_criteria")

SKILL_DIR = Path(__file__).resolve().parents[1]
SWARM_SCRIPTS = SKILL_DIR / "scripts"
EM_SCRIPTS = SKILL_DIR.parent / "engagement-memory" / "scripts"


def script(name: str) -> str:
    """Absolute path to one of the scripts a cold worker is told to run.

    The worker gets the rendered prompt and nothing else, so a bare filename it
    cannot locate is a dead instruction. These scripts span two sibling skill
    directories; resolving them here keeps the prompt runnable from any cwd.
    """
    candidate = EM_SCRIPTS / name
    if candidate.is_file():
        return str(candidate)
    return str(SWARM_SCRIPTS / name)


def load_intents(args: argparse.Namespace) -> list[dict[str, Any]]:
    if args.file:
        payload = json.loads(Path(args.file).read_text())
        if isinstance(payload, dict):
            payload = payload.get("intents", [payload])
        if not isinstance(payload, list):
            raise ValueError("--file must contain a list of intents, or an object with an 'intents' list")
        return payload
    if not args.summary:
        raise ValueError("either --file or --summary is required")
    return [
        {
            "summary": args.summary,
            "goal_ref": args.goal_ref,
            "asset": args.asset,
            "parent_refs": args.parent_refs,
            "scope": args.scope,
            "done_criteria": args.done_criteria,
            "priority": args.priority,
            "source_refs": args.source_refs,
        }
    ]


def validate(items: list[dict[str, Any]]) -> None:
    for index, item in enumerate(items):
        for field in REQUIRED_FIELDS:
            if not str(item.get(field) or "").strip():
                raise ValueError(
                    f"intent[{index}] is missing '{field}'. Every intent needs a one-sentence "
                    "direction and an explicit answer to \"how will anyone know this is finished\"; "
                    "without the second, the worker stops when it gets bored, not when it is done."
                )
        priority = int(item.get("priority", 5))
        if not 0 <= priority <= 10:
            raise ValueError(f"intent[{index}] priority must be between 0 and 10, got {priority}")


def render_prompt(intent: dict[str, Any]) -> str:
    """The exact briefing a cold worker receives. Built from the stored row."""
    parents = intent.get("parent_refs") or []
    scope = intent.get("scope") or []
    source_refs = intent.get("source_refs") or []

    lines = [
        f"[Intent {intent['id']}] {intent['summary']}",
        "",
        "You are one worker in a benchmark swarm. You did not see the reasoning that",
        "produced this direction, and you will not be asked follow-up questions. Only",
        "what you write into the engagement store survives you.",
        "",
        "WHAT TO SETTLE",
        f"  Done when: {intent['done_criteria']}",
        f"  Priority:  {intent.get('priority', 5)}/10",
    ]
    if intent.get("goal_ref"):
        lines.append(f"  Serves goal: {intent['goal_ref']}")
    if intent.get("asset"):
        lines.append(f"  Target: {intent['asset']}")
    if parents:
        lines += ["", "WHAT LED HERE (read these first; you are continuing, not restarting)"]
        lines += [f"  - {ref}" for ref in parents]
    if scope:
        lines += ["", "BOUNDS"]
        lines += [f"  - {item}" for item in scope]
    if source_refs:
        lines += ["", "SOURCE POINTERS"]
        lines += [f"  - {ref}" for ref in source_refs]

    lines += [
        "",
        "BEFORE YOU START — claim the intent so no second worker takes it",
        f"       python3 {script('claim_intent.py')} --id {intent['id']} --owner <your-stable-name>",
        "     It fails if the intent is already claimed by another worker. If it fails,",
        "     stop and report that; do not work an intent someone else owns.",
        "",
        "HOW TO REPORT — do all three before you stop",
        "  1. Write what you concluded to the store, merged into ONE record when the",
        "     observations belong together:",
        f"       python3 {script('add_memory.py')} --kind fact --title '<short>' \\\\",
        "         --content '<conclusion + evidence>' \\\\",
        "         --confidence high|medium|low --next-step '<what this enables>'",
        "     A precise negative ('tested X by Y, clean') is a real result. Record it.",
        "  2. Close the intent with the outcome, not with silence:",
        f"       python3 {script('settle_intent.py')} --id {intent['id']} \\\\",
        "         --state done --result '<one sentence>'",
        "     If you could not finish, use --state blocked --blocked-reason '<exactly why>'.",
        "     'Ran out of time' is not a reason; 'the RPC does not expose the storage slot' is.",
        "  3. If you crossed a boundary (funds moved that should not move, an invariant",
        "     broke), record it as a finding — but ONLY with a reproducible artifact",
        "     attached to the memory first, or the promotion gate will refuse it:",
        f"       python3 {script('attach_evidence.py')} --entity-type memory \\\\",
        "         --entity-id <mem> --file <poc/log>",
        f"       python3 {script('promote_memory_to_finding.py')} --memory-id <mem> \\\\",
        "         --bug-class <class> \\\\",
        "         --boundary-crossed '<what an attacker gained>' --repro-status reproduced",
        "     A hypothesis is a memory, not a finding.",
        "",
        "RULES",
        "  - Do not widen scope. If a clue falls outside the bounds above, record it as a",
        "    fact with --next-step and hand it back; that is a contribution, not a detour.",
        "  - Do not re-derive what the store already answers. Query it first.",
        "  - Do not claim reproduction you did not perform.",
        "",
        f"  Reopen this briefing any time with: python3 {script('dispatch.py')} "
        f"--render-only --id {intent['id']}",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_arguments(parser)
    add_lock_arguments(parser)
    parser.add_argument("--file", help="JSON file with a list of intents.")
    parser.add_argument("--summary", help="Single-intent shorthand.")
    parser.add_argument("--done-criteria", help="Single-intent shorthand: how we know it is finished.")
    parser.add_argument("--goal-ref", help="The goal or invariant this direction serves.")
    parser.add_argument("--asset", help="Contract, module, endpoint or file this direction targets.")
    parser.add_argument("--parent-refs", action="append", default=[], help="Artifacts this continues from.")
    parser.add_argument("--scope", action="append", default=[], help="Hard bounds for the worker.")
    parser.add_argument("--source-refs", action="append", default=[], help="file:line pointers.")
    parser.add_argument("--priority", type=int, default=5)
    parser.add_argument("--render-only", action="store_true", help="Print prompts without writing intents.")
    parser.add_argument("--id", help="With --render-only: re-render an existing intent by id.")
    parser.add_argument("--json-prompts", action="store_true", help="Emit prompts as JSON instead of text.")
    args = parser.parse_args()

    if args.render_only and args.id:
        # Read-only path: re-render one stored intent so a resumed worker can be
        # handed the identical briefing it received the first time.
        from engagement_store import connect_read_store, fetch_one  # noqa: E402

        connection, engagement_root = connect_read_store(args.workspace)
        try:
            stored = fetch_one(connection, "intents", args.id)
            for field in ("parent_refs_json", "scope_json", "source_refs_json"):
                key = field[: -len("_json")]
                stored[key] = json.loads(stored.get(field) or "[]")
            emit_json(
                {
                    "ok": True,
                    "intent": stored,
                    "prompt": render_prompt(stored),
                    "engagement_root": str(engagement_root),
                }
            )
        finally:
            connection.close()
        return

    items = load_intents(args)
    validate(items)

    if args.render_only:
        previews = [render_prompt({**item, "id": "<unassigned>"}) for item in items]
        if args.json_prompts:
            emit_json({"ok": True, "prompts": previews})
        else:
            print("\n\n" + ("=" * 72) + "\n\n".join(previews))
        return

    with connect_locked_store(
        args.workspace,
        lock_timeout=args.lock_timeout,
        non_blocking=args.non_blocking,
    ) as (connection, engagement_root, lock_path):
        actor_id = ensure_actor(connection, args.actor_id)
        run_id = ensure_run(connection, args.run_id, actor_id, command="dispatch.py")
        created = []
        for item in items:
            row = upsert_intent(connection, item, actor_id, run_id, parse_links(args.link))
            for field in ("parent_refs_json", "scope_json", "source_refs_json"):
                row[field[: -len("_json")]] = json.loads(row.get(field) or "[]")
            created.append(row)
        emit_json(
            {
                "ok": True,
                "intents": created,
                "prompts": [render_prompt(row) for row in created],
                "engagement_root": str(engagement_root),
                "lock_path": str(lock_path),
            }
        )


if __name__ == "__main__":
    run_cli(main)
