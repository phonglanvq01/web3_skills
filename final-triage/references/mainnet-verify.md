# Pre-Submission Gate — E2E Mainnet State Verification & Funds-at-Risk Quantification

Apply this gate to EVERY finding before it is submitted to any platform.
It runs AFTER the 8-step exploitability protocol (`EXPLOITABILITY.en.md`) and after
the PoC is confirmed, and it is the last thing that must pass before the finding
file is finalized. A finding without a passing verification block from this gate
must not be submitted.

---

## Part A — E2E mainnet state verification (re-verify, live, now)

Do not trust the state reads done during earlier analysis — re-verify end to end
at the time of submission. Chain state moves; a finding whose preconditions were
true yesterday may be false today.

For every finding, re-verify on the live chain (read-only RPC / explorer calls,
never transacting on mainnet):

1. **Bytecode identity** — the affected contract at the in-scope address still
   deploys the same bytecode / verified source the analysis assumed. If the
   implementation changed since the analysis, re-run the finding against the new
   code or close it.
2. **Every precondition, one by one, on-chain right now** (NOTES §2 of
   EXPLOITABILITY.en.md):
   - role holders / owners (read the actual `owner()`, `getRoleMember()`, proxy
     admin — name the exact address and whether it is an EOA, multisig, or
     timelock);
   - config values the path depends on (fees, limits, flags, pause state, epochs);
   - token states (allowances, balances at the relevant addresses, fee-on-transfer
     behavior of the actual token);
   - oracle staleness windows (read the latest round timestamps and prices);
   - upstream protocol states the path depends on (not paused, gauge live, pool
     exists with the expected reserves).
   Persist the raw evidence per finding: RPC call transcripts, storage-slot reads,
   explorer links, block numbers, and the timestamp of the read, saved under
   `<program>/audit/findings/F-<n>-mainnet-verify.md` (or appended to the finding
   file's Prerequisites section).
3. **Live exploitability verdict** — state one of:
   - `EXPLOITABLE NOW` — logic unchanged, all preconditions hold on mainnet at
     block <N>; the attacker's next action and its cost are stated concretely;
   - `LATENT` — logic unchanged but precondition(s) currently false and attacker
     cannot create them (feasibility class 3c); list exactly which condition must
     change. The path is not live on mainnet → **out of scope**: close the
     candidate with that condition in the reject evidence summary; do NOT submit
     and do not park on a monitoring list;
   - `STALE` — code changed since analysis (upgraded/paused/removed): re-analyze,
     or close as **out of scope** if the live code no longer matches the analysis.
4. **PoC re-run against the forked CURRENT state** — re-fork at the latest block
   (`anvil --fork-url <rpc>`), re-run the PoC, confirm the output still matches
   the claimed impact at today's state. Update the finding's Expected output if
   values shifted (prices, balances, rates).

---

## Part B — Funds-at-Risk quantification (per finding, before submitting)

Quantify the money affected by THIS finding specifically — the amount that the
exploit path actually reaches, not the protocol's whole TVL.

Compute and record, per finding:

1. **Directly reachable funds** — the exact tokens and amounts the exploit path
   can extract/corrupt/lock in the worst case: read live balances of the affected
   contract(s) at the verification block (on-chain reads, explorer token
   portfolios, DefiLlama per-contract breakdown). Use the on-chain balances as
   ground truth, not dashboard numbers.
2. **Token valuation** — price each affected token at the verification time
   (on-chain oracle read preferred, then CoinGecko/DefiLlama). Record the price
   source and timestamp. Sum to a single USD figure.
3. **Worst-case path scope** — state whether the worst case requires:
   a single attacker transaction (full amount at risk), repeated attacks over
   time (amount per interval × feasibility of repetition), or a privileged/insider
   actor. Cap the number at what one attack actually yields unless repetition is
   demonstrated in the PoC.
4. **No double counting** — if multiple findings touch the same funds, note the
   overlap; each finding's figure is what ITS path reaches alone.
5. **Reverse/containment haircut** — per EXPLOITABILITY step 7: if a pause/
   blacklist/upgrade can claw back the funds, state the realistic recoverable
   fraction and the expected response latency; net impact = at-risk amount minus
   what containment realistically saves.
6. **Output format** — append to the finding file (Impact section or a dedicated
   `Funds at Risk` block):
   ```
   Funds at Risk (verified at block <N>, <UTC timestamp>):
   - <token> <amount> ($<USD> @ <price source>)
   - Worst case per single attack: $<USD>
   - Repetition: [one-shot | repeatable every <interval>]
   - Realistic recovery via <pause/blacklist/upgrade>: ~<x>% within <latency>
   - Net worst case: $<USD>
   ```

---

## Part C — Submission decision

- `EXPLOITABLE NOW` + funds-at-risk quantified + PoC re-run matches → proceed to
  the platform's submission phase (Remedy: `gmail-report/references/remedy-submission.md`;
  other platforms: program-specific flow).
- `LATENT` or funds-at-risk ≈ 0 or PoC no longer reproduces → do NOT submit;
  close the finding as **out of scope** in `audit/REPORT.md` with the verification
  evidence attached. Only paths live on mainnet at verification time are in scope
  for submission.
- If the verified funds-at-risk figure lands below the program's minimum payable
  severity threshold (NOTES §4 reward table), downgrade the expected severity
  before submitting — do not submit a Critical claim backed by a $50 impact.

Record the gate result in `audit/REPORT.md` per finding:
`[MAINNET-VERIFY <date>: EXPLOITABLE NOW | LATENT | STALE — funds at risk $<X> @
block <N> — submitted/not submitted]`
