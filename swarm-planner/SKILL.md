---
name: swarm-planner
description: Use when the main agent must act as the planner of a fan-out audit — deciding what to explore next across several independent directions, dispatching each to a cold subagent, and reading the results back from a durable frontier instead of from conversation memory. Especially when the engagement has more than one unexplored surface and a single agent cannot hold them all.
---

# Swarm Planner

You are the planner. Your job is deciding **what to explore next**, not exploring.
Every direction you dispatch goes to an agent that starts cold, does one thing, and
writes its answer into `.ai/engagement/`. You then read the store and decide again.

The store is `engagement-memory`; this skill adds the frontier on top of it:

```
. ./.ai/engagement/                       (engagement-memory: memory, findings, evidence)
   intents table                           (this skill: what is open / in flight / closed)
```

## The one rule that makes this work

**A dispatched intent must be answerable by an agent that has never seen you.**
It gets the rendered prompt and nothing else. So an intent carries its own
justification (`parent_refs`), its own bounds (`scope`), and — non-negotiable — the
test for whether it is finished (`done_criteria`). If you cannot write the
`done_criteria` sentence, the direction is not ready to dispatch; it is a feeling.

## The Loop

Run these four steps, in this order, every round.

### 1. Read the situation — one command, not six

```bash
python3 <skill>/scripts/reap_intents.py         # first: is anything stranded?
python3 <skill>/scripts/overview.py
```

`overview.py` returns the whole picture: frontier (open, by priority), running
(with owner and claim age), recently closed with results, true totals per state,
findings by status, active hypotheses, dead ends, and:

- `warnings` — read these before deciding. They are the things that are wrong.
- `stagnant_directions` — directions retried ≥3 times with no finding produced
  since their first attempt.

Do not call this after dispatching "to check". Call it once per round, at the top.

### 2. Decide — how many intents this round

Read the frontier and answer two questions.

**Is the frontier empty of both open and running intents?** If yes and the goal is
unmet, this round **must** produce at least one intent. Zero open + zero running +
zero new intents is not caution, it is the engagement ending by accident. The
`overview.py` hard-floor warning fires exactly here.

**Otherwise, zero intents is a legitimate outcome — but it needs a stated reason.**
The two acceptable reasons:

- *already covered*: every direction you can name is handled by an intent that is
  still open or running. Re-emitting it in different words is an error, not progress.
- *waiting on a dependency*: the next step needs the output of work that is still
  running. Dispatching it now would leave the downstream spinning without its premise.

"Fewer is safer" is not a reason. While the goal is unmet and untested surfaces
remain in scope, the question is *which deeper play is still uncovered*, not
whether you can stop.

### 3. Dispatch — 2–5 intents, batch, self-contained

```bash
python3 <skill>/scripts/dispatch.py --file /tmp/intents.json
```

```json
[
  {
    "summary": "Test ERC4626 first-depositor inflation by donating to an empty vault",
    "done_criteria": "Either a fork PoC shows >1% share loss for the second depositor, or 3 donation variants revert/no-op",
    "goal_ref": "no unauthorized value extraction",
    "asset": "0xVault",
    "parent_refs": ["mem_687104e10647"],
    "scope": ["only the vault at 0xVault on mainnet fork", "read-only probes against production"],
    "source_refs": ["src/Vault.sol:88"],
    "priority": 9
  }
]
```

Constraints the script enforces for you, and why:

- `done_criteria` required. Without it the worker stops when it gets bored.
- `priority` 0–10. The frontier is ordered by it; everything at 5 means no ordering.
- `parent_refs` should name what this continues from. A direction with no parent is
  a top-level guess — allowed, but it should be deliberate.

`dispatch.py` returns the prompts. **Give the worker the prompt verbatim.** Do not
paraphrase, do not prepend your own context: the prompt is what the store agreed to,
and rewriting it here is how the stored intent and the executed work drift apart.

The rendered prompt already carries the absolute path to every script the worker is
told to run, and it opens with the claim instruction. That ordering is load-bearing:
`settle_intent.py` refuses to close an intent that is not `running`, so a worker
that skips the claim cannot report back at all. Without the claim, an intent never
appears in `running`, `reap_intents.py` finds nothing to reap, and the
`claim_expired` warning never fires — the anti-stall machinery silently stops
existing.

### 4. Fan out, then read back

Launch the workers in parallel — one per intent, each given exactly one rendered
prompt. Then run the loop again from step 1.

## Dispatch mechanics on this host

**Swarm mode on** — one banner per intent, via `AgentSwarm` with `items` = the
rendered prompts. This is the intended path.

**Swarm mode off** — call `Agent` once per intent, sequentially. Correct, just slower.

**No subagents at all** — do the first intent yourself, then the second. The store
does not care who writes; the frontier is the same. What you must not do is decide
"no agents available, so I'll just think about it" and then mark the work done.

Never dispatch more intents than you have workers for *and* leave them open
indefinitely without reaping. An open intent nobody claims is indistinguishable
from a direction nobody has thought of yet — which is why `reap_intents.py` runs
first, not last.

## Which direction to write next

Draw from the same net the `web3-pentest` router uses, but as *questions*, not
checklists. A good intent names a mechanism and a falsifiable outcome:

| Shape | Good | Bad |
|---|---|---|
| Invariant | "Show that `totalAssets` can drop below `sum(shares × price)` by depositing then donating" | "Check the vault" |
| Authority | "Prove the keeper can move funds without the owner's signature by replaying a settlement" | "Look at access control" |
| Accounting | "Find a path where rounding favors the user on both deposit and withdraw" | "Check rounding" |
| Cross-domain | "Replay a signed order on chain B with the same nonce" | "Check signatures" |
| Lifecycle | "Enter claim → emergency-pause → claim again and see if the second claim pays twice" | "Check the workflow" |

The bad column is not a strawman: it is what a planner writes when it has nothing
to say and wants to look busy. The worker will produce a fact that says "checked it,
seems fine", the planner will read that, and nothing will have happened.

## Reading results back — what counts as progress

When a worker closes an intent, it must leave one of:

- `state=done` with a `result` stating what was established (positive *or* negative)
- `state=blocked` / `exhausted` with a reason specific enough to act on

Then judge, from `overview.py`, whether anything actually moved:

1. **A precise negative is progress.** "Tested X by Y, clean" closes a direction.
   Treat it as a result, not a failure. It does not need a re-test.
2. **A vague conclusion is not progress.** "Seems fine" / "no obvious issue" is a
   worker that ran out of ideas. Do not accept it as closing the direction; either
   re-dispatch with a sharper `done_criteria`, or record it as a dead end yourself.
3. **`exhausted` / `blocked` are re-dispatchable, `done` is not.** Read the reason.
   Cut off near a breakthrough → dispatch a continuation with the partial finding as
   `parent_refs`. Never ran at all (dead RPC, missing key) → re-dispatch unchanged.
   Stuck at the same spot twice → change the mechanism, not the wording.

**At most one re-examination per negative direction.** If it stays negative with
reasonable evidence, respect it. Grinding a dead direction is the most common way
an engagement burns its budget while looking active.

## Promotion — the gate you should not route around

When a direction produces something that looks like a real vulnerability:

```bash
python3 <em>/scripts/attach_evidence.py --entity-type memory --entity-id <mem> --file <poc-or-log>
python3 <em>/scripts/promote_memory_to_finding.py \
    --memory-id <mem> --bug-class <class> \
    --boundary-crossed "<what an attacker actually gained>" \
    --repro-status reproduced
```

The promotion gate refuses when:

- the memory is a hypothesis below `high` confidence
- `--boundary-crossed` is empty (impact unstated)
- `--repro-status` claims reproduction but no evidence file is linked
- the memory is a dead end

`--force` overrides all of it, and records the override in the event log. Use it
when the gate is wrong — but if you use it every time, you have removed the gate
and should stop pretending otherwise.

## Failure modes this skill exists to prevent

**The silent stall.** Frontier empty, planner reads "nothing to do", engagement
ends at 30% coverage with no finding. Countered by the hard floor and by
`overview.py` surfacing `active_intents: 0`.

**The stranded claim.** A worker died mid-run; its intent sits in `running`
forever, invisible to the planner and never retried. Countered by `reap_intents.py`
plus the `claim_expired` flag in `overview.py`.

**The grinding loop.** The same direction dispatched five times with different
wording, no finding. Countered by `stagnant_directions` and the one-re-examination rule.

**The cold-start tax.** Each subagent re-reads what the store already knows.
Countered by `parent_refs` and `source_refs` in the rendered prompt, and by
telling workers to query the store before re-deriving.

**The optimistic close.** "done" written because the turn budget ran out. Countered
by the schema demanding a result, and by the distinction between `done` and
`exhausted`.

## Scripts

All under `<skill>/scripts/`, sharing the `engagement-memory` store layer.

| Script | Who calls it | What it does |
|---|---|---|
| `overview.py` | planner, every round | Whole engagement in one response + derived warnings |
| `dispatch.py` | planner | Write intents to the frontier; render worker prompts |
| `claim_intent.py` | worker, at start | Take ownership of one intent; fails if already taken |
| `settle_intent.py` | worker, at end | Close with an outcome; **refuses anything not `running`** |
| `reap_intents.py` | planner, every round | Return abandoned claims to the frontier |

The claim is enforced, not advisory: `engagement_store.settle_intent` raises unless
the intent is in `running`, which can only be reached through `claim_intent.py`.
`--state dropped` is the one exception — a direction can be withdrawn before
anyone works it.

Store layer additions live in `engagement-memory/scripts/engagement_store.py`
(`upsert_intent`, `claim_intent`, `settle_intent`, `reap_expired_claims`) and the
`intents` table in `engagement-memory/assets/engagement.sql`. Existing stores pick
the table up on the next `init_store.py`; no migration is needed because the table
did not exist before, and `if not exists` leaves every existing row alone.

## Before you start

```bash
python3 <em>/scripts/init_store.py       # once per workspace; adds the intents table
```

`overview.py` warns you if the table is missing rather than failing, so a store
that has never run the new init still gives you a usable picture — you just have
no frontier yet.

## Rules

- Decide from `overview.py`, not from memory of the last round. The store is the
  truth; your context is a cache that decays.
- One intent per worker. Bundling two questions into one prompt produces one
  answered question and one forgotten one.
- Write the `done_criteria` before the summary. If you cannot, the direction is
  not ready.
- Never dispatch a direction already covered by an open or running intent. Compare
  by target and mechanism, not by sentence shape.
- When a worker's result is vague, that is your problem, not theirs: the
  `done_criteria` you wrote allowed it.
