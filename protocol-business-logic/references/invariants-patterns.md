# Invariant Patterns

## Goal

Derive protocol invariants that are strong enough to guide static review and stateful tests.

## 1. Conservation And Solvency

Check:

- assets should not disappear or appear without an allowed transition
- liabilities should remain bounded by assets plus explicitly modeled loss
- user claims plus protocol fees should reconcile with total balances
- bad debt should only emerge through intended liquidation failure modes

## 2. Share And Accounting Consistency

Check:

- share issuance and burn math stays consistent with total assets
- `totalAssets`, `totalSupply`, exchange rates, and internal ledgers remain aligned
- donations, dust, rebases, and rounding cannot create attacker-favorable dilution
- per-user accounting cannot diverge from aggregate accounting

## 3. Eligibility And Lifecycle

Check:

- only unhealthy positions can be liquidated
- only matured or eligible claims can be redeemed
- cancelled, expired, or already-executed actions cannot be reused
- paused or queued states enforce the intended reachable transitions

## 4. Single-Use And Replay

Check:

- claims, messages, permits, and settlement identifiers are consumed once
- retries cannot double-apply the same value transition
- checkpoint, epoch, or nonce progression is monotonic
- cross-domain finalization cannot be repeated under a different path

## 5. Governance And Timelock

Check:

- propose, queue, execute, and cancel preserve intended ordering
- voting power snapshots cannot be reused outside the intended window
- timelock delays and grace periods cannot be bypassed or reset incorrectly
- emergency roles do not silently bypass protections meant for normal governance

## 6. Good Foundry Targets

Encode invariants such as:

- `assets >= liabilities`
- `sum(userShares) == totalSupply`
- claimable rewards never exceed funded rewards
- a consumed message or claim cannot be consumed again
- queue or execute state advances monotonically
- liquidation only succeeds when the health condition is violated

Use handler-based stateful testing when a naive invariant mostly reverts and hides the workflow bug.
