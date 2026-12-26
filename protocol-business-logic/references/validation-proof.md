# Validation And Proof

## Goal

Turn a suspected protocol-logic flaw into minimal proof that an impossible value-bearing or safety-critical state is reachable.

## 1. Proof Standard

Always:

- name the invariant that broke
- show intended vs abused sequence
- keep deltas small and controlled
- assert the authoritative post-state
- quantify attacker gain, governance gain, or griefing leverage

Do not stop at a surprising return value if the authoritative state did not move.

## 2. Preferred Proof Modes

Use, in order:

1. static reverse trace with targeted `rg` searches and direct file reads
2. exact Foundry unit test for one concrete sequence
3. handler-based invariant test when the bug depends on ordering or repeated actions
4. forked or transaction-level simulation only when chain context matters

## 3. Durable Evidence

Prefer:

- post-state balance changes
- supply, debt, reward, or checkpoint deltas
- consumed vs unconsumed message or claim state
- governance queue or execution state
- readbacks from the protocol's authoritative storage or view functions

## 4. Sequence Validation

For reorder, replay, or race paths:

- pin exact preconditions
- keep the sequence explicit
- measure whether the effect is repeatable
- distinguish duplicate events from duplicate durable state transitions
- check whether a retry, later call, or reconciliation step heals the state

## 5. Impact Framing

State:

- unit value gained, lost, or frozen
- privilege or control gained
- repeatability and maximum plausible scale
- whether the issue is theft, dilution, governance abuse, liveness break, or griefing

## 6. Output

Capture:

- broken invariant
- exact abused sequence
- authoritative pre/post evidence
- prerequisites and limitations
- smallest repro path
