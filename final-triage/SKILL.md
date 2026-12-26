---
name: final-triage
description: "Gate a candidate vulnerability into a submit/no-submit verdict by dispatching it to cold subagents: gate 1 runs the 8-step exploitability protocol (attack vector, access, preconditions, feasibility, live mainnet state, bug-vs-intended, risk acceptance, reversibility), gate 2 runs the pre-submission check (bytecode identity, per-precondition on-chain re-read, funds-at-risk), then two independent refuters try to kill the verdict. A candidate without a concrete, executable attack vector is rejected before gate 1 runs. Only paths live on mainnet at verification time are in scope; anything not exploitable on the live chain now is closed as out of scope. Use before submitting ANY finding, and when deciding whether a suspicion is real or theoretical. The producing agent must never gate its own finding."
---

# Final Triage

Two gates, in order, both run by **agents that did not produce the finding**.

- Gate 1 — `references/exploitability.md` (step 0 attack vector + 8 steps): is
  this a defect, is there a real attack vector, and is it executable?
- Gate 2 — `references/mainnet-verify.md` (Parts A/B/C): is it true on the live
  chain today, and how much money does this specific path reach?

Both files are vendored in this skill, so they read offline with no external
prompt directory. Read them as the authority; this file defines who runs them and
what they return.

## Roles

| Role | Who | Gets | Must return |
|---|---|---|---|
| **Planner** | main agent | the candidate | claim → dispatch → verdict, nothing else |
| **Gate 1** | cold subagent, never the finder | claim sentence + repo root + `exploitability.md` | per-step record written to disk, feasibility class, pass/fail per step |
| **Gate 2** | cold subagent, never the finder | gate-1 record + `mainnet-verify.md` + RPC/explorer access | raw reads with block numbers, funds figure, `EXPLOITABLE NOW` / `LATENT` / `STALE` |
| **Refuter A** | cold subagent | gate-1 + gate-2 records | adversary attempt: does it actually work at this cost |
| **Refuter B** | cold subagent | same | defender attempt: what already stops it |

The planner never grades. Gate-1 receives only the one-sentence claim.

## Sequence

### 1. Planner — state the claim

Write: `when PRECONDITION, ACTION causes IMPACT`. One sentence; if it needs "and
also", split it into two candidates.

ACTION must be a concrete attack vector: who (attacker EOA, attacker contract,
role holder) does what, in what order — an ordered call/transaction sequence
against named entry points that ends at the impact. If you cannot write the
vector as ordered steps, the candidate has no attack vector: close it via
`add_finding.py --status rejected --evidence-summary "no constructible attack
vector"` and spend no subagents on it. A condition, a code smell, or a "could
lead to" is not a vector.

Record it via `add_memory.py`. Attach no assessment, severity guess, or evidence
list.

### 2. Planner — dispatch gate 1

Spawn a subagent with the claim only:

```
Gate this candidate using the 8-step protocol in <path>/references/exploitability.md.

Claim: when <PRECONDITION>, <ACTION> causes <IMPACT>.
Repository: <root>. Relevant path: <file:line> if you can locate it; locate it
yourself otherwise.

Work step 0 first: write the attack vector as the ordered sequence of attacker
actions — for each step the caller, the entry point (Contract.function), and the
value or state that moves — built from the code as written, not from the claim's
wording. If you cannot construct this sequence, record `attack vector: none`,
fail the candidate at step 0, and stop; do not work the remaining steps.

Then work all 8 steps in order. Write your per-step record to
<workspace>/triage/<candidate>-gate1.md as you go, opening with the `Attack
vector` section, then in this shape per step: what you checked, the evidence
(file:line or RPC read with block), and whether the step passes, fails, or is
undecided.

For step 3 assign a feasibility class (a) holds by default, (b) attacker creates
with capital — price it, (c) needs a third party to act. An unclassified
precondition means the analysis is incomplete: say so rather than passing it.

For step 5 check known-issues/, prior audit documents, and the protocol's own docs
before calling it a bug.

Do not look for a reason to pass it and do not look for a reason to fail it.
Report what the evidence supports. If a step cannot be decided from what you can
reach, mark it undecided and say what is missing.
```

Rules for this step:

- Pass no severity, PoC, or earlier reasoning.
- A summary in chat instead of a written record is a failed dispatch — re-dispatch
  with the write made mandatory.
- `attack vector: none` is a fail at step 0. `undecided` is not a pass. Carry it
  forward.

### 3. Planner — dispatch gate 2, only if gate 1 passed

Do not spend gate 2 on a candidate that failed step 0, step 3, or step 5.

```
Run the pre-submission gate in <path>/references/mainnet-verify.md on this candidate.

Gate-1 record: <path to the file written in step 2>. Claim: <one sentence>.

Part A: re-verify every precondition on the live chain at the current block — the
exact value, the role-holder's address and its type (EOA / multisig / timelock),
and the block number for each read. Save the raw RPC responses; a read that cannot
be replayed is not evidence. Confirm the deployed bytecode or verified source still
matches the commit the analysis used.

Part B: quantify what THIS path reaches, not protocol TVL. Read live balances as
ground truth, price each token at a stated source and timestamp, cap at one attack
unless the record demonstrates repetition, then subtract what containment
realistically recovers.

Part C: give one of EXPLOITABLE NOW / LATENT / STALE, with the gate line in the
exact format Part C defines. Only EXPLOITABLE NOW is in scope for submission:
LATENT and STALE mean the path is not live on mainnet now and the candidate is
closed as out of scope.

Write the record to <workspace>/triage/<candidate>-gate2.md.
```

If the subagent cannot reach an RPC or explorer, the result is **unverified**. A repo
read is not a live read.

### 4. Planner — dispatch both refuters in parallel

Two independent attempts to kill the verdict, one lens each:

**Refuter A — adversary.** "You have capital and no privileges. Read the gate records
and the code yourself. First re-walk the attack vector from gate 1 step 0: does
every step actually exist and compose as written, or is the vector itself broken
(entry point unreachable, calls not composable in one transaction or a feasible
chain)? The most common way an exploitable verdict is wrong is that
the stated precondition cannot actually be reached, or reaching it costs more than
the payoff: the role holder does not behave as assumed, the state window never
coincides, the flash loan cannot be composed inside the transaction, the attacker
needs a second party to move first. Estimate the actual cost of the cheapest route
you can find and compare it to the Part B figure."

**Refuter B — defender.** "You are the protocol team reading this report. What
already stops it? A pause reachable faster than the claim assumes, a guard on a path
the records did not walk, a monitoring/response capability that makes the impact
recoverable, an acknowledged design trade-off in the docs or a prior audit. If
nothing stops it, say so plainly — do not manufacture a mitigation."

Both must:

- Return `refuted: true` only if the verdict does not hold up.
- Set `correction` when the finding is real but described inaccurately, and
  `revisedVerdict` when it is real but in the wrong category.
- Cite what they read.

**Either refuter refuting stops the submit.**

### 5. Planner — apply the verdict table

Decide only from the records on disk:

| Gate 1 | Gate 2 Part A | Part B | Refuters | Verdict |
|---|---|---|---|---|
| all pass | `EXPLOITABLE NOW` | above program threshold | neither refuted | **submit** |
| all pass | `EXPLOITABLE NOW` | below threshold | neither refuted | **downgrade then submit**, or close |
| all pass | `LATENT` | any | any | **close — out of scope** (not live on mainnet; evidence summary names the condition that would reopen it) |
| all pass | `STALE` | any | any | **re-run or close — out of scope** if the live code no longer matches |
| any step fails | — | — | — | **close with the failing step** |
| `attack vector: none` at step 0 | — | — | — | **close** — no executable path, reject reason "no constructible attack vector" |
| any step `undecided` | — | — | — | **hold** — unverified, not passed |
| — | — | — | either refuted | **close**, or re-scope to what survived |

Only paths live on mainnet at verification time are in scope. A `LATENT` or
`STALE` verdict is closed as out of scope — the trigger condition goes in the
reject evidence summary, not on a monitoring list.

## Output

Each gate and refutation writes its own file:

```
<workspace>/triage/
├── <candidate>-gate1.md          # attack vector + per-step record, feasibility class, pass/fail
├── <candidate>-gate2.md          # RPC reads + blocks, funds figure, Part C line
├── <candidate>-refute-adversary.md
└── <candidate>-refute-defender.md
```

Then persist into `engagement-memory`:

- `add_finding.py --status validated` for a submit verdict, `rejected` for a close.
- `attach_evidence.py` for the gate records, RPC transcript, fork block, PoC output.
- `add_memory.py` for anything that changes the route.

Rejected candidates are kept as dead ends, never deleted.

## Output locations

| The gate says | Write to instead |
|---|---|
| close the candidate in `audit/REPORT.md` with the reject reason | `add_finding.py --status rejected --evidence-summary "<the failing step, its evidence, and which refuter refuted it>"` |
| record the gate result in `audit/REPORT.md` | `add_finding.py --summary "<Part C gate line + funds figure>"`, plus `add_memory.py` if it changes the route |
| persist the raw evidence into `audit/` | `attach_evidence.py` |
| NOTES §4 (program's severity matrix) | `<workspace>/scope.json` |

`findings` has no `content` or `metadata` column. Prose goes in `--summary` (claim
and gate line) and `--evidence-summary` (reject reason, failing step, proof recap);
`--boundary-crossed` names the impact. `--content` exists only on `add_memory.py`.

Keep `audit/REPORT.md` if the workspace has one.

## Budget

Four subagents per candidate (gate 1 + gate 2 + two refuters). Gate 1 is cheap and
kills most candidates; gate 2 costs RPC and fork time; refuters cost reasoning.
Never batch-dispatch gate 2 before gate 1.

## When subagents are unavailable

Fail closed:

1. Mark the candidate **unverified by this gate**.
2. Record a `memory` with status `unverified` and the reason.
3. Do not submit. Do not relabel self-review as a gate result.

## Rules

- The finder never gates its own finding.
- No attack vector, no gates: a candidate whose attack sequence cannot be written
  as ordered, executable steps is closed, not gated — and never submitted.
- Only live-on-mainnet paths are in scope: dormant, disabled, undeployed, or
  precondition-false paths are closed as out of scope — not parked, not monitored.
- The vector must come from the code as written; the finder's say-so is not a vector.
- Gate records are files on disk. A summary in chat is not a gate.
- Never run gate 2 before gate 1 passes.
- Never report a severity above what Part B's funds figure supports.
- Re-read state at submission time.
- State the limits of what the PoC demonstrated.
- Never transact on mainnet or testnet; fork only.
