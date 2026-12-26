# Chains And False Positives

## Goal

Escalate real protocol-logic signals into reportable impact and reject noise that comes from intended tokenomics or temporary anomalies.

## 1. Common Chains

Look for:

- business logic plus same-block liquidity
- business logic plus stale oracle or stale checkpoint
- business logic plus replay or delayed settlement
- business logic plus governance timing mismatch
- business logic plus relayer or keeper trust assumptions
- business logic plus accounting desync across modules

Ask:

- can the state be repeated or amplified
- does it unlock theft, dilution, governance capture, or insolvency
- can another role or channel finish the exploit path

## 2. Keep The Signal Only If

- the invariant is actually broken
- the resulting state is durable or operationally meaningful
- attacker gain or victim harm is concrete
- the proof is reproducible with explicit preconditions

## 3. Reject Or Downgrade

Reject or downgrade:

- intended tokenomics with documented dilution or fee behavior
- UI-only inconsistencies with no authoritative state impact
- transient states that self-heal before an attacker gains anything
- privileged admin or governance powers that are already explicitly intended
- rounding artifacts with no exploitable amplification path

## 4. Impact Framing

Frame the issue around:

- value gained without intended cost
- dilution or insolvency introduced without intended risk transfer
- governance or execution controls bypassed
- claim, message, or settlement path reused
- liveness or safety guarantees broken in a way that matters
