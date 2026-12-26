# Email Disclosure Phase — Phase 5 for non-Remedy programs

Use this phase as Phase 5 when the engagement target is a private email disclosure
(security@, Immunefi, Cantina Hub, HubSpot, or any program that is not Remedy).

Do not use this phase for Remedy contests. Use `remedy-submission.md` in this
same directory instead.

This phase produces files only. It does not send email. Sending is the owner's job.

---

## Hard stop — do not start this phase unless all of the following are true

1. Phase 4.5 has a finalized finding list. There is no other source of findings.
2. Every finding on that list has already passed `EXPLOITABILITY.en.md` (all 8 steps)
   and `MAINNET-VERIFY.en.md` with a recorded verdict.
3. The program is not a Remedy contest.
4. Recipient, reporter name, and contact are known from this workspace
   (`NOTES.md`, `instructions.txt`, or the program's security page). Do not invent them.

If any item is false, stop. Write nothing under `report/`.

---

## Absolute rules

- One finding = one email file. Never combine findings. Never attach a second
  finding as a "related issue", "also note", or P.S.
- Never write a finding that is absent from the Phase 4.5 finalized list.
- Never upgrade, downgrade, or rename severity relative to Phase 4.5.
- Never invent PoC output. Section 4 may only contain terminal output that was
  actually produced by running the attached PoC, or an explicit Unconfirmed reason.
- Never use local paths, relative paths, or workspace paths in the email.
  Location must be a GitHub permalink (or explorer verified-source URL if there
  is no public repo — still a public URL, never a local path).
- Never transact on mainnet or testnet. PoCs run on a local fork only.
- Never send, SMTP, or open a mail client. Files on disk only.
- English only in both email and PoC. No Vietnamese in the deliverable files.
- No bullets as symbols, no arrows, no emoji, no decorative characters.
  Lists use numbers or a single hyphen.
- No template voice. Write as a real person. No "I hope this email finds you well."
- Fill every section. Empty sections and leftover placeholders (`[Name]`, `TODO`,
  `TBD`, `xxx`) are a hard fail.
- Do not create a cover letter, index email, or ZIP README. Only the per-finding
  pairs defined below.

---

## Output directory

  [PROJECT_NAME]_[YYYYMMDD]/report/

Create the directory once. Write only into `report/`. Do not modify
`repos/`, `sources/`, `NOTES.md`, `scope.json`, `instructions.txt`, or
`known-issues/`.

---

## Files per finding

For every finding on the Phase 4.5 list, create:

  (1) email_<severity>_<finding_slug>.md

For a finding whose PoC Status is Confirmed or Partial, also create:

  (2) poc_<finding_slug>.<ext>

If PoC Status is Unconfirmed, do not create a PoC file. Say so in Section 6.

Severity in the filename is lowercase: `critical` | `high` | `medium` | `low` | `informational`.

`<finding_slug>` is snake_case, derived from the Phase 4.5 title, ASCII only,
no severity word in the slug (severity already sits in the filename).

Examples:

  email_critical_reentrancy_vault_withdraw.md
  poc_reentrancy_vault_withdraw.t.sol
  email_high_access_control_setowner.md
  poc_access_control_setowner.t.sol
  email_medium_rounding_share_calculation.md
  (no poc_ file — Unconfirmed)

---

## Creation order (mandatory)

1. Sort findings by severity: Critical, then High, then Medium, then Low, then Informational.
2. Inside the same severity, sort by Attack Complexity: LOW, then MEDIUM, then HIGH.
3. Write files in that order. Finish finding N (email + PoC if required + checklist)
   before starting finding N+1.
4. Do not skip a finding on the Phase 4.5 list. If a finding cannot be packaged,
   stop and record the blocker; do not silently drop it.

---

## FILE 1 — email_<severity>_<finding_slug>.md

Entire file is English. Tone is a person writing, not a generated template.
Professional, direct, not ornate, not over-formatted.

The first line of the file is the subject, prefixed with `Subject: `.
Then a blank line. Then the body.

### Subject line

No rigid template. The subject MUST satisfy all of:

- states this is a security disclosure or vulnerability report
- names the affected project or protocol
- names or briefly describes THIS finding only
- states THIS finding's severity
- is specific enough that the recipient knows what it is without opening the body
- is not long-winded and does not use spare buzzwords

Valid examples:

  Subject: Security Report — [Project]: Critical Reentrancy in Vault.withdraw()
  Subject: Vulnerability Disclosure — [Project] [High] Unprotected setOwner() in Registry

Invalid: missing severity, missing project, "several issues", "security findings"
(plural), or a subject that could apply to more than one finding on the list.

### Body — exact section order, no extra sections, no omitted sections

Dear [Recipient from NOTES/instructions, or "Security Team"],

Opening paragraph (short, natural). Must include:

- who you are (reporter name from workspace; do not invent a persona)
- what was reviewed, over what period, at which commit hash or deployed version
- that this is one of several findings and each is sent separately so they can
  be tracked independently
- that the purpose is to give the team time to fix before anything goes public

Do not paste the sample below verbatim. It is tone only:

  "Dear [Name],

  My name is [Name] — I've been reviewing the [Project] codebase at commit [hash]
  and found a number of issues. I'm sending each one separately so they're easier
  to track and prioritize. This one is [severity] and needs attention first.
  Sending privately to give you time to fix before anything goes public."


1. Summary

  One or two sentences. What is broken, where, what happens.
  A reader who stops here must still understand the issue.


2. Vulnerability Details

  Severity            : [Critical / High / Medium / Low / Informational]
  Confidence          : [HIGH / MEDIUM / LOW]
  Attack Complexity   : [LOW / MEDIUM / HIGH]
  PoC Status          : [Confirmed / Unconfirmed / Partial]

  These four values MUST match Phase 4.5 exactly. Do not re-score here.

  Description
    Full technical explanation: root cause, trigger mechanism, why the current
    code does not stop the exploit. A Solidity developer must be able to
    reproduce from this section without asking questions. Write as if briefing
    a colleague. No marketing language. No "could potentially" hedges when the
    PoC already proves the impact.

  Location
    Affected contract and function as a public permalink, not a local path.
    Format: [ContractName.sol, functionName(), line N](permalink)
    If no public repo exists, use the explorer verified-source URL for that
    exact line. If the line cannot be linked, still give contract, function,
    line, address, and explorer URL — never a workspace path.

  Preconditions
    Every condition required for a successful exploit: capital, role, timing,
    external state. If none: write exactly "No preconditions required."
    Do not hide a required role or flash loan here.

  Impact
    Concrete. Not vague. Quantify when the MAINNET-VERIFY gate produced a
    number: TVL fraction, DoS duration, scope of unauthorized access.
    State whether the impact is reversible.
    Do not claim more than the PoC (or the code trace, if Unconfirmed) shows.

  Exploit Cost
    Gas estimate and required capital (flash loan, collateral, etc.).
    If negligible, say so and why.


3. Steps to Reproduce

  Conceptual ordered steps for the exploit.
  Full executable code lives only in the PoC file, not in this section.


4. Proof-of-Concept Result

  If Confirmed or Partial:
    Paste the terminal output from the actual PoC run. Not the PoC source.
    Name the PoC file.
    Partial: also state what the PoC does not prove.

  If Unconfirmed:
    Do not invent output. State why there is no executable PoC, and what was
    verified by code trace. This is the only allowed substitute for output.


5. Suggested Fix

  Short and practical. A patched snippet is preferred when the fix is local.
  If a larger refactor is required, describe the direction, not a rewrite.
  Name the relevant standard or pattern when one exists
  (checks-effects-interactions, OpenZeppelin AccessControl, etc.).


6. Attachment

  If Confirmed or Partial:
    File PoC attached: [filename] — [one sentence: what this PoC proves]

  If Unconfirmed:
    Write exactly: "No PoC attachment — see code trace in Section 4."


7. Closing

  Short. Offer to answer questions. Leave the real contact from the workspace.
  State how many other findings will be sent separately, or that this is the last.

  Remaining count is (total Phase 4.5 findings minus this one, minus any already
  packaged in this run). Count must be arithmetically correct.

  If this is not the last:

    "Happy to answer questions or jump on a call if anything needs clarification.
    You can reach me at [contact]. I'll be sending [N] more reports separately —
    this one is the most urgent."

  If this is the last:

    "This is the last of [total N] reports. Thanks for taking the time to look into these."

  Do not copy those closings verbatim unless they fit. The count and the
  "last / not last" claim must be true.

---

## FILE 2 — poc_<finding_slug>.*

Create this file only when PoC Status is Confirmed or Partial.
Extension matches the chosen framework (`.t.sol` for Foundry, etc.).

### Header comment — all fields required, no blanks

  Target contract   : [Name and on-chain address if known]
  Vulnerability     : [Class — e.g. reentrancy, integer overflow, access control bypass]
  Severity          : [Critical / High / Medium / Low]
  How to run        : [Exact command]
  Expected output   : [Short description of success]
  Dependencies      : [Package-manager install command, or "none beyond foundry"]

### Body requirements — all mandatory

- Self-contained. After cloning the public repo (or using the public verified
  source) and running the header install command, the PoC runs.
- No hardcoded local paths of any kind (`/home/...`, `C:\...`, workspace-relative
  paths that only exist on this machine).
- Every dependency resolves from a public registry.
- Setup reproduces the relevant production state (fork pin, storage, roles).
- Test function name starts with `testExploit_` or `testPoC_`.
- Assertions compare concrete pre/post state that proves impact.
- Comments are English and explain steps, not narrate the author's process.
- Do not broadcast. Fork only (`vm.createSelectFork` / `anvil --fork-url`).
- Do not include a second finding's exploit in the same file.

If the Phase 4 PoC already exists under `audit/` and it already satisfies these
rules, copy it into `report/` under the required name and strip local paths.
Do not rewrite a passing PoC for style.

---

## Forbidden content (hard fail)

- Second finding, "related issue", or extra vulnerability in the same email or PoC
- Subject that describes a class of bugs instead of this finding
- Local path in Location, Attachment, How to run, or PoC source
- Placeholder text left in the file
- PoC terminal output that was not produced by running that PoC
- Claimed funds-at-risk that does not match MAINNET-VERIFY
- Vietnamese, emoji, markdown tables, nested heading trees inside the email
- Instructions to the recipient on how to pay a bounty
- Public gist, tweet, or "I will disclose in X days" ultimatum unless the
  program's own policy in `instructions.txt` requires a deadline line

---

## Pre-submit checklist — run on every pair before touching the next finding

  Filename matches email_<severity>_<finding_slug>.md
  This finding is on the Phase 4.5 finalized list
  Severity / Confidence / Attack Complexity / PoC Status match Phase 4.5
  Subject satisfies all six subject rules and names only this finding
  Every body section is present, in order, and non-empty
  Location is a public permalink or explorer URL, never a local path
  Section 4 is terminal output (Confirmed/Partial) or an Unconfirmed code-trace
  Section 4 does not contain the PoC source
  Closing remaining-count is correct, or the last-of-N sentence is correct
  If Confirmed or Partial: poc_<finding_slug>.* exists, header complete,
    compiles, test name is testExploit_* or testPoC_*, and the email's
    Section 4 output matches a real run of that file
  If Unconfirmed: no poc_ file, Section 6 is the exact Unconfirmed sentence
  No second finding appears in email or PoC

A single failed checkbox means the pair is not done. Fix it before the next finding.

---

## After the last finding

Do not write a summary email.
Do not create `report/README.md` unless the owner asked for it.
Leave `report/` containing only the email_ and poc_ files required above.
