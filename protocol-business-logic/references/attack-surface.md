# Attack Surface

## Goal

Model protocol workflows fast enough to derive high-value invariant candidates before writing tests or replaying transactions.

## 1. Workflow Decomposition

Map:

- actors, authorities, and automation roles
- assets, shares, debt, rewards, claims, votes, and queued operations
- state variables, checkpoints, and lifecycle gates
- external dependencies such as oracles, bridges, strategies, relayers, and keepers
- delayed or asynchronous paths such as queue, execute, settle, finalize, retry, and cancel

Prefer a state-machine and ledger view over an ABI-by-ABI inventory.

## 2. Authoritative State

Identify where truth really lives:

- token balances
- total supply and total assets
- debt books and collateral books
- reward indices and cumulative accounting
- governance snapshots, queues, and execution windows
- bridge or message-consumption state

Ask:

- which store decides whether the action is valid
- which store decides whether the value impact is durable
- where cross-module desync could occur

## 3. High-Yield Workflow Classes

Prioritize:

- deposit, mint, withdraw, redeem, borrow, repay, liquidate
- accrue, claim, checkpoint, vest, unlock, settle
- queue, vote, execute, cancel, timelock, pause, unpause
- rebalance, harvest, sweep, bridge finalize, message consume
- relayer, keeper, batch, auction, or delayed settlement flows

## 4. Pressure Axes To Vary

Vary:

- same-block ordering and temporary liquidity
- delayed execution windows and stale checkpoints
- repeated claim, replay, retry, or partial completion
- actor changes across user, relayer, keeper, executor, and governance roles
- cross-module balance mismatches
- chain or domain transitions when messages or signatures are involved

## 5. Outputs

Produce:

- a short state-machine table
- an actor x action x asset matrix
- a list of authoritative ledgers
- the top invariant candidates
- the smallest exploit stories worth proving
