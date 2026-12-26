---
name: spec-alignment
description: "Check an implementation against the document that specifies it: extract checkable requirements verbatim, hunt each one in the code, then have independent agents try to refute every divergence before reporting. Use when a spec, whitepaper, RFC, design doc, protocol documentation or per-module invariant checklist describes intended behaviour and you want to know where the code disagrees — value or authority the document rules out, invariants that hold on tested paths and fail on untested ones, and behaviour no document mentions. Runtime-agnostic: Solidity, Rust/Substrate, OCaml, Go, C, services."
---

# Spec Alignment

Find where a document and its implementation disagree. A port of Trail of Bits'
`spec-to-code-compliance`; the four resource files are vendored verbatim.

## When to use

Both documentation describing intended behaviour and the code implementing it,
where the document is **authoritative** — published by the client, or what they are
audited against.

| Shape | Example |
|---|---|
| Protocol spec per module | Polymesh `docs/spec/*.md` — 22 files, 3,392 lines, each ending in an "Invariants & review checklist" |
| Language semantics doc | Tezos `docs/ushuaia/*.rst` — `dal_support.rst` 197, `consensus.rst` 442, `validation.rst` 450 |
| RFC / standard | Octez HTTP daemons — the pinned cohttp fork vs RFC 9110 §8.6 |
| Whitepaper / design note | `sources/` in any program folder |

Not limited to smart contracts. See `references/domain-notes.md`.

## When NOT to use

- No documentation of intended behaviour.
- General bug hunting. This finds one class only: where code and document disagree.
- Writing or improving documentation.

## Scope discipline

Fan-out defaults to 10 requirements per run, max 30. Judging one requirement means
reading the enforcement, its callees and its callers.

1. **Never point this at a whole documentation tree.** Tezos `docs/` is 240 `.rst` /
   219,581 lines with `rpc.rst` alone at 150,618. Polymesh `docs/spec/` is 22 files /
   3,392 lines. One file per run.
2. **Pick the file the finding lives in** — the spec section it violates is where
   `partial` and `absent` hide.
3. **Budget:** above 30 the checks become plausible rather than real.

### Invariant checklists are a shortcut

A document ending in `- [ ] …` has Phase 1 done: each item is a pre-written
requirement. Polymesh has 137 across 22 files — 14 runs at 10/run. Take the file
whose subsystem the finding touches.

## The three phases

### Phase 1 — Extract

One agent per document, in parallel. Turn the document into individually checkable
claims.

A requirement is any claim that could be true or false of an implementation: an
invariant, a formula, who may do what, the order things must happen in, what must
revert, an economic assumption.

- **Quote verbatim.** A paraphrase substitutes your reading for the requirement.
- **Split compound claims.** "Swaps charge 0.3% and enforce 1% max slippage" is two
  requirements — code can get one right and the other wrong.
- **Do not pad.**
- **Extract vague ones anyway**, and say so in `checkable`.
- **Set `force`** from the document's own language: `mandatory` for MUST / NEVER /
  ALWAYS / "must" in a checklist item, `descriptive` for prose.

Record per requirement: `id`, `quote`, `location` (§number or file:line), `kind`
(invariant | formula | access-control | state-machine | error-handling | ordering |
economic | trust-boundary | other), `force`, `checkable`.

Deduplicate ids: two documents both numbering from `REQ-01` is normal, and left
alone they collide in the report.

### Phase 2 — Align

One agent per requirement. Give it the verbatim quote and the code root, and require
the analysis be **written to disk** in the structure of
`references/analysis-format.md`. Hand the agent that file and make the write
mandatory in its return schema, so a missing analysis is a schema failure.

- **Searched** — every pattern and its result, including searches that found
  something irrelevant. `0 hits` and `6 hits, all in tests` are both evidence;
  "I looked and found nothing" is not.
- **Paths walked** — which paths reach the enforcement and which do not.
- **How the verdict was reached** — why this verdict and not the adjacent one.

Verdicts:

| Verdict | Meaning |
|---|---|
| `implemented` | holds on every path |
| `partial` | holds where anyone would test it, fails on one path nobody did |
| `contradicted` | the code does the opposite |
| `stronger-than-spec` | code enforces something no document mentions |
| `absent` | rests on its `searched` record |
| `undecidable` | too vague to check — a finding about the document |

Also run one agent in the **reverse direction**: behaviour the code has that no
document mentions.

### Phase 3 — Verify

Send each divergence to agents that did not produce it.

Two refuters per divergence, in parallel:

1. **Code lens** — "Read the code yourself before deciding. Enforcement may exist
   somewhere the first agent did not look: a modifier, a base contract, a wrapper, a
   caller that checks before calling, a constructor invariant, a type that makes the
   case impossible."
2. **Document lens** — "Check the reading of the document rather than the code. The
   requirement may not say what the finding claims: a scope limited elsewhere, a
   definition given earlier, a sentence that recommends rather than requires, an
   example that narrows it."

Rules for refuters:

- Refute only if it does not hold up.
- Real but described inaccurately: `refuted: false` plus the accurate version in
  `correction`.
- Real but the wrong category: set `revisedVerdict`.

**Either refuter refuting drops it.**

Track three buckets: `survived`, `dropped`, `unverified` (refuters failed to run).
List requirements never checked. If every check failed, say so.

## Severity

Read `references/divergence-rubric.md`. **Severity is consequence, not distance from
the text.**

## Calibration

Read `references/worked-example.md` before your first run. Three traps:

- `implemented` on arithmetic that looks nothing like the requirement —
  `amountIn * 997 / 1000` satisfies "0.3% fee" and greps for nothing.
- `absent` where the searches are the finding — without the list it is a guess in
  citation format.
- `partial` where the first matching check is the path everyone tests.

## Worked runs on real code

- `references/DEMO-tezos-dal.md` — Tezos prose spec (`dal_support.rst` ↔
  `dal_attestations_repr.ml`, `dal_slot_storage.ml`). **`partial`.**
- `references/DEMO-polymesh-ea.md` — Polymesh checklist spec
  (`05-external-agents.md` §7 ↔ `pallets/external-agents/src/lib.rs`). **`stronger-than-spec`.**

Read the one matching your target's document shape.

## Per-domain mapping

Read `references/domain-notes.md` when the target is not a Solidity contract. Two
rows carry most of this workspace:

- **Services** — Octez (`src/server.ml`, `src/bin_signer/`, `lib_smart_rollup_node/`)
  and any HTTP daemon. Enforcement hides in middleware and bind defaults, not in the
  handler. `rpcr-1` (unbounded header line): RFC 9110 requires a bound, the pinned
  cohttp fork applies it to body but not headers.
- **Rust/Substrate** — Polymesh pallets. Enforcement hides in `ensure_perms` vs
  `ensure_asset_perms` (the latter *skips the group check*), in `.filter()` on the
  caller rather than the target, and in macros that swap call metadata.

## Output

Per-requirement analyses under `<workspace>/.ai/engagement/spec/REQ-xx.md`, plus
`.ai/engagement/spec/REPORT.md` with: the alignment matrix (verdict + confidence per
requirement), surviving divergences with severity, dropped ones with the refutation
that killed them, `notChecked` / `unverified` / `unreadableDocuments`, contradictions
between documents, and the reverse-direction list.

Then:

- `add_memory.py` for each surviving divergence, `--source-refs-json` carrying the
  `file:line` and the quoted requirement location.
- `attach_evidence.py` for the analysis files and any transcript.
- `add_finding.py` only for a divergence with a concrete consequence.
- Feed survivors into `final-triage`.

## Rules

- Cite `file:line` for every claim about code, and quote the document verbatim for
  every claim about intent. Where you cannot cite, say what you could not establish.
- **The document's own line citations are claims, not evidence.** Re-locate by symbol
  name and read what is actually there.
- Judge the code against this requirement only.
- Use only the documentation and code in front of you.
- Cut the hedges: "probably", "seems to", "should be" each become a claim with a line
  number, or an open question.
- Leave a section out only when it is genuinely empty, and say so.
