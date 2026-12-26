# Demo run — Tezos DAL, 2026-11-18

Proof that the method produces a real verdict, not a plausible one. Target:
`docs/ushuaia/dal_support.rst` against `src/proto_alpha/lib_protocol/`,
reproducing the shape of finding `DAL1-1`.

## REQ-DAL-01 — a slot becomes available only if it was committed at that level

> "Therefore, a slot committed (published) at level `n` may become available as
> early as the metadata of the block at level `n + min(ATTESTATION_LAGS)` -- if
> enough bakers attest at the first opportunity -- or as late as level
> `n + ATTESTATION_LAG` (the maximum lag)."
> — dal_support.rst, "Block metadata" section

**kind:** state-machine · **force:** descriptive (prose stating what the system
does, but it presupposes publication as a precondition)

**What this demands:** the set of slots that can ever reach `is_proto_attested`
is bounded by the slots actually published. A slot index that was never committed
at its published level must not accumulate attestations toward the threshold.

**Where enforcement lives:**

The threshold is computed with no reference to published headers:

```ocaml
(* dal_attestations_repr.ml:L578-L579 *)
let is_threshold_reached ~threshold ~number_of_shards ~attested_shards =
  Compare.Int.(attested_shards >= threshold * number_of_shards / 100)
```

The recorder that feeds it takes any in-bounds `slot_index` decoded from the
attestation bitset:

```ocaml
(* dal_attestations_repr.ml:L461-L466 *)
let record_number_of_attested_shards t ~number_of_slots ~attestation_lag ~lags
    ~delegate ~attested_level delegate_attested_slots
    committee_level_to_shard_count =
```

**Paths walked:**

- `finalize_attestation_history` (dal_slot_storage.ml:L675) is the single caller of
  the three sinks below.
- → `merge_attestation_history` (L692): merges every attested slot from the current
  block into stored history and computes `is_proto_attested`. **No `find_slot_headers`
  call anywhere in L142-L262.** ✗ — the gap.
- → `update_skip_list` (L702): **does** call `find_slot_headers ctxt published_level`
  at L321 and returns early when `None`. ✓ — but this is the denunciation skip-list
  sink, not the participation sink.
- → `record_participation` (L718): reads `is_proto_attested` from the merged history
  and credits every attester. **No `find_slot_headers` call in L442-L528.** ✗ — the
  harm lands here.

**Searched:**
- `find_slot_headers` in `dal_slot_storage.ml` → 3 hits: L83 (definition), L321
  (`update_skip_list`), L322-326 (its match arm). **Zero hits in `record_participation`
  or `merge_attestation_history`.**
- `Headers` in `dal_attestations_repr.ml:L461-L558` → 0 hits. The recorder cannot
  see published slots; it is not passed a context.
- `published_slots` in `dal_slot_storage.ml` → only in the `update_skip_list` path.
- `Dal.Slot.Headers` module → declared L31, read via `find_slot_headers` only.
- `is_threshold_reached` callers → `merge_attestation_history` only; no publication
  gate at the call site either.

**How the verdict was reached:** `partial`, not `contradicted`. The requirement
holds for every published slot — the common case, and the one any test exercises —
because published slots dominate the bitset in honest operation. It fails only for
a slot index inside `number_of_slots` that was never published: the index is
in-bounds so it decodes, the recorder stores it, the threshold counts it, and
`record_participation` credits it. `contradicted` would overstate it; `implemented`
would miss the finding entirely. This is the L86-L93 shape from
`worked-example.md`: enforcement present on the path everyone tests, absent on the
one nobody does.

**Open questions:**
- Does `validate_attestations` (dal_apply.ml:L37-L96) reject a bitset naming an
  unpublished slot? Grep showed size / decodability / committee-member checks only;
  needs a full read to close.
- Flag-gated: `dal.feature_enable` — confirm current chain state before severity.

## Verdict summary

| Req | Verdict | Confidence | Severity |
|---|---|---|---|
| REQ-DAL-01 | `partial` | high | high — wrong-reward burn, gated on two flags |

## What this demo proves about the method

The **Searched** list is what makes the verdict usable. "The DAL recorder has no
context argument" is a three-line observation; the six-place sweep is what turns it
into a claim a Tezos engineer cannot dismiss. Without it, this reads as a guess in
citation format.

The refutation pass would have caught two likely false positives here:
- Code lens — "enforcement exists in `update_skip_list` at L321" is a real hit, and
  would refute the claim **if** that were the only sink. Following the call chain
  from `finalize_attestation_history` to the other two sinks is what survives it.
- Document lens — "the sentence is descriptive, not mandatory" lowers severity but
  does not refute: `force: descriptive` still names publication as a precondition.
