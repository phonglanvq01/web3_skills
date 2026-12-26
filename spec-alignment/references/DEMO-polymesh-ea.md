# Demo run — Polymesh external-agents, 2026-11-18

A second worked Phase-2 analysis, on a **checklist-shaped** spec instead of prose.
Target: `docs/spec/05-external-agents.md` §7 against
`pallets/external-agents/src/lib.rs`, reproducing the shape of finding `F-EA-2`.

The document is upstream-authored (PR #1996, `f354a0df`, 2026-08-31), not a
workspace note, so a divergence is a defect in the shipping repo.

## REQ-EA-01 — group mutations must go through `try_mutate_agents_group`

> "`NumFullAgents ≥ 1` for every asset with agents; all group mutations must go
> through `try_mutate_agents_group`."
> — `05-external-agents.md` §7, item 2

**kind:** invariant · **force:** mandatory (checklist item, "must")

**What this demands:** every write to `GroupOfAgent` passes through one function, so
the `NumFullAgents` counter cannot drift from the mapping. A second write path, even
a correct-looking one, breaks the invariant the first path maintains.

**Where enforcement lives:**

```rust
/* lib.rs:L541-L548 */
fn unsafe_change_group(did: EventDid, asset_id: AssetId, agent: IdentityId,
                       group: AgentGroup) -> DispatchResult {
    Self::ensure_agent_group_valid(&asset_id, group)?;
    Self::try_mutate_agents_group(asset_id, agent, Some(group))?;
    ...
}
```

`unsafe_change_group` routes through the required function. ✓

**Paths walked:**

- `base_change_group` (L523) → `unsafe_change_group` → `try_mutate_agents_group`. ✓
- `base_create_and_change_custom_group` (L525) → same. ✓
- `base_remove_agent` (L502) → `try_mutate_agents_group(asset_id, agent, None)`. ✓
- `base_abdicate` (L512) → same. ✓
- `unchecked_add_agent` (L601, per the spec) — called by asset creation,
  ownership transfer, benchmark/test paths. **Not driven by an extrinsic**, so it
  cannot be reached by an attacker; it initialises the first agent before any
  counter exists. ✓ (out of the requirement's scope)
- `GroupPermissions` writes (L496) — a different mapping, not `GroupOfAgent`. N/A.

**Searched:**
- `GroupOfAgent::<T>::insert|mutate|try_mutate` → all sites go through
  `try_mutate_agents_group`; no direct `insert` outside it.
- `inc_full_count` / `dec_full_count` callers → inside `try_mutate_agents_group`
  only, at L573-L580.
- `GroupOfAgent` in other pallets → 0 hits.

**How the verdict was reached:** `implemented`. The spec states the invariant and
the code honours it on every reachable path. This item is *not* where `F-EA-2`
lives — worth stating explicitly, because checking it and moving on would look like
the subsystem was cleared.

**Open questions:** none.

---

## REQ-EA-02 — `change_group` authorization is on the caller only

> "`change_group(4)` | agent | move target to another group; custom group must exist
> (:541-546)"
> — `05-external-agents.md` §4, table of agent-management extrinsics

**kind:** access-control · **force:** descriptive (table row, but the "Who may call"
column is a stated authorization requirement)

**What this demands:** the row names exactly one authorization fact — the caller
must be an agent — and one validation — the target group exists. Read as an
authorization spec, it says *nothing* constrains the `agent` parameter: not that the
target must differ from the caller, not that the target's current group matters, not
that the caller's permissions extend to the target.

That silence is the requirement's content. The question is whether §7's first
checklist item, read together with this row, imposes more than the row says.

```rust
/* lib.rs:L534-L539 */
fn base_change_group(origin, asset_id, agent: IdentityId, group: AgentGroup) -> DispatchResult {
    let did = Self::ensure_perms(origin, &asset_id)?.for_event();
    Self::unsafe_change_group(did, asset_id, agent, group)
}
```

**Paths walked:**

- `ensure_perms` (L634) → `ensure_agent_asset_perms` (L642) →
  `ensure_agent_permissioned(asset_id, data.primary_did)` (L672). **`data.primary_did`
  is the caller**, resolved from `origin`. ✓ — the row's requirement holds.
- → `unsafe_change_group` (L541): `ensure_agent_group_valid` (L554) checks the group
  id against `AGIdSequence`; `try_mutate_agents_group` (L571) checks the *target* has
  a slot (`slot.is_some()`, L577) but never compares it to `did`. ✗ — no self-target
  guard.
- Target's permission set is never read: `agent_permissions` (L684) is called only
  from `ensure_agent_permissioned`, which takes the caller's did.

**Searched:**
- `ensure_perms` callers → `base_remove_agent`, `base_change_group`,
  `base_set_group_permissions`, `base_create_group*`.
- `ensure_asset_perms` callers → `base_abdicate` only (L512). The distinction matters:
  `ensure_perms` = asset permission **+** caller-is-agent; `ensure_asset_perms` = asset
  permission only. §7 item 1 warns about exactly this pair.
- `did == agent`, `!= did`, `ensure!(.*agent.*!=` in `lib.rs` → 0 hits. No guard exists
  anywhere in the pallet.
- `GroupOfAgent` reads in `base_change_group` path → 0. The caller's current group is
  never inspected, so a `Custom` agent with `change_group` in its
  `ExtrinsicPermissions` can move itself to `AgentGroup::Full`.

**How the verdict was reached:** `stronger-than-spec` for §7 item 1, and `partial`
for the §4 row. The §4 row promises only caller authorization and the code delivers
it. What the code *also* does — let an agent retarget its own group, escalating a
`Custom` agent to `Full` — is a consequence §4 does not describe and §7 item 1 does
not forbid. Neither document is contradicted; both are silent about the case that
matters.

This is the `stronger-than-spec` shape from `divergence-rubric.md`: "the code
enforces something no document mentions, so it works today and nothing records that
anything depended on it." Here the unmentioned thing is an *absence* of constraint,
which is why it needs an adversary to see — exactly the case where a spec pass earns
its keep and a code read alone does not.

**Open questions:**
- Does §2 (permissions) impose a constraint on target selection that §4 assumes?
  Not read in this run — the refuter's document lens should check it before this
  survives.
- Exploitability gated on a `Custom` group carrying `change_group` in its permission
  set. That is a chain-censusable precondition, not established here.

---

## Verdict summary

| Req | Verdict | Confidence | Severity if it survives |
|---|---|---|---|
| REQ-EA-01 | `implemented` | high | — |
| REQ-EA-02 | `stronger-than-spec` (§7) / `partial` (§4) | medium | medium — privilege escalation, gated on a census precondition |

## What this demo shows that the Tezos one does not

1. **A checklist item can be `implemented` and still be the wrong place to look.**
   REQ-EA-01 is genuinely satisfied; the finding lives one row up in a table the
   checklist does not reference. Reporting "checklist clear" after item 2 would be
   wrong, and only walking the *table* rows finds it.
2. **The document's own line citations are claims.** §4 cites `:541-546` for the
   group-existence check. L541 is `unsafe_change_group`'s first line;
   `ensure_agent_group_valid` is L554. The citation drifted — as the spec's README
   warns ("symbol name is authoritative"). A reviewer who trusts the citation reads
   the wrong twenty lines.
3. **`stronger-than-spec` is the verdict for "the code does more than the doc
   forbids"**, and it is easy to mislabel as `implemented` because nothing fails.

## Refutation preview — what should kill or shape this

- Code lens — "`try_mutate_agents_group` checks `slot.is_some()`" would be offered as
  a guard. It is not one: it proves the *target is an agent*, not that the caller may
  retarget it. Refutation fails, but the verdict should say `partial` if the record
  overstated it as `absent`.
- Document lens — if `02-permissions.md` states that a Custom group's permissions
  scope which agents it may act on, this is refuted. That file is 203 lines and was
  not read here; it must be read before this survives.
