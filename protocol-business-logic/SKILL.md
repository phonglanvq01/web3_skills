---
name: protocol-business-logic
description: Use when a web3 target looks workflow-heavy or economically stateful and the strongest hypothesis is that a valid sequence of protocol actions can violate value, eligibility, accounting, timing, or lifecycle invariants without breaking low-level cryptography.
---

# Protocol Business Logic

Use this skill when the core risk is a broken protocol workflow or economic state machine rather than a single trust-boundary mistake.

## What To Optimize For

- reward over-accrual, double-claim, or wrong-beneficiary payout
- share, debt, or collateral accounting that can drift into impossible state
- liquidation, redemption, queue, or settlement logic that can be bypassed or reordered
- governance, timelock, or executor workflow abuse
- claim, vest, unlock, epoch, or checkpoint logic that can be replayed or raced
- relayer, keeper, or backend-assisted flows that preserve a valid signature but violate protocol intent

## When To Use

Use this skill after the slice is already known to be value-bearing or workflow-heavy. Strong candidates include:

- ERC-4626 vaults, share issuance, rebases, and fee accrual
- lending, borrowing, liquidation, bad-debt, and collateral transitions
- staking, rewards, referrals, points, vesting, and emissions logic
- restaking, LST/LRT share-rate, withdrawal queue, operator allocation, and slashing logic
- perps, options, funding, PnL, margin, ADL, and settlement logic
- intents, RFQ, solver settlement, partial-fill, surplus, and order invalidation logic
- NFT/game mint, reveal, randomness, marketplace, rental, royalty, and item lifecycle logic
- governance proposal, voting, queue, execute, cancel, and timelock flows
- bridge, message settlement, or cross-domain finalize / replay protection
- keeper, relayer, auction, batch, rebalance, and delayed-execution paths

If the strongest issue is domain binding, signatures, admin takeover, oracle correctness, or upgrade control, start with `web3-pentest`.

## You are the fallback for accounting and lifecycle

This pack ships no accounting, oracle, bridge, signature, or upgrade specialist.
When a target needs one and no specialist is installed at `~/.agents/skills/`,
this skill carries the work:

- share, debt, reward, or collateral invariants -> §1–§2 and `references/invariants-patterns.md`
- one-time claim, nonce, or message consumption -> the single-use patterns
- eligibility, queue, epoch, or vesting lifecycle -> the lifecycle guards
- cross-module desync (vault vs strategy, debt vs collateral) -> the consistency checks

Say plainly that the specialist was unavailable and which checklist you used
instead. That is honest coverage, not a substitute for the class-specific review.

## Workflow

1. Map the workflow and authoritative state:
- actors and privileged roles
- assets, shares, debt, rewards, queued operations, and checkpoints
- state transitions and lifecycle guards
- authoritative ledgers and cross-module dependencies
- synchronous and asynchronous steps, including retries or delayed execution

2. Persist the workflow slice in `engagement-memory` once it looks real:
- record the workflow components, actors, ledgers, and checkpoints with `add_attack_surface.py`
- record the candidate invariant, abuse family, or branch decision with `add_memory.py`
- keep stable file/line refs and local proof artifacts ready for later evidence links

3. Derive the governing invariants:
- conservation, solvency, and bounded dilution
- single-use claims, messages, permits, or settlement paths
- monotonic accrual, nonce, epoch, or checkpoint progression
- eligibility gates for redeem, claim, liquidate, vote, execute, or withdraw
- consistency between internal accounting and external token balances
- reachability constraints for queue, finalize, cancel, pause, and upgrade state machines

4. Choose the highest-risk abuse family:
- step skipping, reordering, or replay
- same-block or delayed race
- stale snapshot, stale checkpoint, or stale eligibility reuse
- cap, threshold, health-factor, or quota bypass
- partial settlement or partial completion abuse
- cross-module desync such as vault vs strategy, debt vs collateral, or totalAssets vs totalSupply

5. Prove the smallest durable abuse path:
- preserve the exact sequence and preconditions
- compare intended vs abused transition
- assert the broken invariant in the authoritative state
- quantify value gain, privilege gain, griefing leverage, or safety loss

6. Preserve handoff state in `engagement-memory`:
- broken invariant
- precise abused sequence
- authoritative pre/post state
- prerequisites and limits
- best next proof path or escalation chain
- attach local traces, test outputs, and repro artifacts with `attach_evidence.py`
- promote the record into a finding candidate when the impossible state is proven

## Reference Routing

Read [attack-surface.md](references/attack-surface.md) when:

- you need to map actors, ledgers, checkpoints, queues, or delayed execution paths
- the protocol spans multiple modules or off-chain automation

Read [invariants-patterns.md](references/invariants-patterns.md) when:

- you need invariant candidates for accounting, eligibility, replay, share math, or governance lifecycle
- you are deciding what should be encoded as a Foundry invariant or handler assertion

Read [validation-proof.md](references/validation-proof.md) when:

- you need the cheapest proof standard for a suspected protocol-logic break
- you are deciding between static evidence, exact exploit tests, and handler-based invariant testing

Read [chains-false-positives.md](references/chains-false-positives.md) when:

- the signal might chain into stronger impact
- you need to separate intended tokenomics from a reportable invariant failure

Read `../engagement-memory/SKILL.md` when:

- multiple workflow branches, checkpoints, or proof attempts need durable state
- you want the invariant, abused sequence, and evidence preserved under `.ai/engagement/`
- another agent should be able to resume from the current protocol-logic hypothesis without reconstructing context

## Rules

- Describe the broken protocol invariant, not just the callable function.
- Start from ledgers, checkpoints, and authoritative state, not from UI or ABI inventory.
- Treat time, ordering, and same-block liquidity as first-class attack axes.
- Compare internal accounting against external balances whenever value is involved.
- Distinguish a weird outcome from an impossible state with durable impact.
- Use Foundry invariants or handler-driven stateful tests when a single unit test hides the real bug.
- Persist the workflow, invariant, and proof artifacts in `engagement-memory` as soon as they become actionable.
- Only call it a finding when the abusive state survives normal protocol accounting or produces concrete attacker leverage.
- For reportable findings, follow `../web3-pentest/references/finding-deliverable-standard.md`.

## Deliverable Standard

A useful result should state:

- the asset, privilege, or safety property at risk
- the exact workflow or lifecycle transition that broke
- the invariant that should have held
- the smallest reproducible proof path
- whether the failure is on-chain, off-chain-assisted, or cross-module
- the concrete value impact, governance impact, or griefing leverage
- the engagement-memory records or evidence handles that preserve the handoff state
