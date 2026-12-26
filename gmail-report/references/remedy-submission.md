# Remedy Submission Phase — replaces Phase 5 when the engagement target is a Remedy contest

Use this phase INSTEAD of Phase 5 when the engagement target is a Remedy contest.

Do not create a disclosure email. Do not create separate PoC files.
Instead, produce a single self-contained markdown file per finding.

All findings must come from the finalized list of Phase 4.5.
Never submit a finding that has not passed every triage gate and holds
PoC Status = Confirmed or Partial.

---

## Output directory

  [PROJECT_NAME]_[YYYYMMDD]/remedy/

## File naming rule

  <severity>_<finding_slug>.md
  Examples:
    critical_reentrancy_vault_withdraw.md
    high_access_control_setowner.md
    medium_rounding_error_share_calculation.md

---

## Per-finding file template

For each finding, produce exactly one file following the template below.
Fill every section. Leave no section empty and no placeholder text anywhere.
The file must be fully self-contained.

The title field at the top of the file must be at most 150 characters.
The entire report body must be at most 15,000 characters.
Count characters before finalizing. If over the limit, shrink the Proof of
Concept section first, then Bug Description, while preserving technical accuracy.

The RVSS 1.0 score must be computed with rvss_calculator.py (see "How to compute
the RVSS 1.0 Score") before writing the file. Never estimate or guess the score.
Do not proceed until a computed value exists.

------- TEMPLATE START -------

# [Finding Title — max 150 characters]

**Severity:** [Critical / High / Medium / Low / Informational]

**Assets:** [Affected contract and function names]

**Code Repository:** [GitHub permalink to the affected file — omit if none]

**Line Number:** [Line number of the root cause — omit if none]

---

## Bug Description

Write a clear and concise description of the vulnerability.
State what the flaw is, where it lives in the code,
and which conditions allow it to be triggered.
No unnecessary background. Direct and technical.
Limit to the information essential to understand the issue.

---

## Impact

Describe the concrete worst case for the protocol and its users if the
vulnerability is exploited. Quantify where possible: funds at risk,
percentage of TVL, duration of DoS, scope of unauthorized access.
State explicitly whether the impact is reversible.
Do not extrapolate beyond what the PoC confirms.

---

## Risk Breakdown

Difficulty to Exploit: [Easy / Medium / Hard]
Weakness: [Short label for the vulnerability class — e.g. Reentrancy, Access Control, Integer Overflow]
Remedy Vulnerability Scoring System 1.0 Score: [Score computed by the script]

---

## Recommendation

Briefly describe how to fix the vulnerability.
If a specific code change is simple, include a corrected code snippet.
If the fix requires a broader architectural change, describe a clear path forward.
If a known standard or pattern resolves the issue, reference it by name.

---

## References

List relevant external references supporting the finding:
- [Any SWC registry entry, EIP, academic paper, or prior disclosure related to the vulnerability class]
Omit this section entirely if there are no meaningful external references.

---

## Proof of Concept

Embed the complete, self-contained PoC directly in this section.
Use a fenced code block with an appropriate language tag.

````solidity
// [PoC code here]
````

How to run:
  [Exact command to run the PoC]

Expected output:
  [Short description of the result when the PoC succeeds]

Prerequisites:
  [Setup steps, dependency install commands, or environment conditions required]

------- TEMPLATE END -------

---

## Difficulty to Exploit assignment rules

  Easy    — no special conditions required, economic motive exists, reachable by any
            external actor with basic tooling and no privileged access
  Medium  — some preconditions are needed (specific role, timing window, capital
            threshold) but they are realistic and attainable by a motivated attacker
  Hard    — multiple difficult conditions must align, privileged insider access is
            required, or highly complex coordination is needed

---

## How to compute the RVSS 1.0 Score

Use the following script — save it as
[PROJECT_NAME]_[YYYYMMDD]/rvss_calculator.py and run it:

````python
import math, sys

WEIGHTS = {
    'AV':  {'N': 0.85, 'A': 0.62, 'L': 0.55, 'P': 0.2,  'X': 1.0},
    'AC':  {'L': 0.77, 'H': 0.44, 'X': 1.0},
    'PR':  {
        'U': {'N': 0.85, 'L': 0.62, 'H': 0.27, 'X': 1.0},
        'C': {'N': 0.85, 'L': 0.68, 'H': 0.50, 'X': 1.0},
    },
    'UI':  {'N': 0.85, 'R': 0.62, 'X': 1.0},
    'CIA': {'N': 0.0,  'L': 0.22, 'H': 0.56, 'X': 1.0},
    'REQ': {'X': 1.0,  'H': 1.5,  'M': 1.0,  'L': 0.5},
}

def roundup_exact(val):
    t = round(val * 100000)
    return t / 100000.0 if t % 10000 == 0 else (math.floor(t / 10000) + 1) / 10.0

def severity(s):
    if s == 0: return 'None'
    if s <= 3.9: return 'Low'
    if s <= 6.9: return 'Medium'
    if s <= 8.9: return 'High'
    return 'Critical'

def calculate_rvss(vector_string):
    parts = vector_string.replace("RVSS:1.0/", "").split("/")
    vec = {p.split(":")[0]: p.split(":")[1] for p in parts if ":" in p}
    for m in ['MAV','MAC','MPR','MUI','MS','MC','MI','MA']:
        if m in vec and m[1:] not in vec:
            vec[m[1:]] = vec[m]
    ms = vec.get('MS', 'X'); s = vec.get('S', 'U')
    sc = (ms == 'C') if ms != 'X' else (s == 'C')
    mc = WEIGHTS['CIA'][vec['MC'] if vec.get('MC','X') != 'X' else vec['C']]
    mi = WEIGHTS['CIA'][vec['MI'] if vec.get('MI','X') != 'X' else vec['I']]
    ma = WEIGHTS['CIA'][vec['MA'] if vec.get('MA','X') != 'X' else vec['A']]
    cr = WEIGHTS['REQ'][vec.get('CR','X')]
    ir = WEIGHTS['REQ'][vec.get('IR','X')]
    ar = WEIGHTS['REQ'][vec.get('AR','X')]
    f  = min(1 - (1 - mc*cr)*(1 - mi*ir)*(1 - ma*ar), 0.915)
    mav = WEIGHTS['AV'][vec['MAV'] if vec.get('MAV','X') != 'X' else vec['AV']]
    mac = WEIGHTS['AC'][vec['MAC'] if vec.get('MAC','X') != 'X' else vec['AC']]
    mui = WEIGHTS['UI'][vec['MUI'] if vec.get('MUI','X') != 'X' else vec['UI']]
    pr  = vec['MPR'] if vec.get('MPR','X') != 'X' else vec['PR']
    mpr = WEIGHTS['PR']['C' if sc else 'U'][pr]
    ess = 8.22 * mav * mac * mpr * mui
    iss = (7.52*(f-0.029) - 3.25*math.pow(0.9731*f-0.02, 13)) if sc else 6.42*f
    if iss <= 0: return 0.0, 'None'
    raw = min(1.08*(iss+ess), 10.0) if sc else min(iss+ess, 10.0)
    score = roundup_exact(roundup_exact(raw))
    return score, severity(score)

if __name__ == "__main__":
    v = sys.argv[1] if len(sys.argv) > 1 else input("Vector: ").strip()
    score, sev = calculate_rvss(v)
    print(f"Score: {score}  |  Severity: {sev}")
````

Usage: python3 rvss_calculator.py "RVSS:1.0/CR:X/IR:X/AR:X/MAV:N/MAC:L/MPR:N/MUI:N/MS:C/MC:H/MI:H/MA:H"
Record the exact score as printed by the script. Never round manually.
The score must appear in the Risk Breakdown section before the file is finalized.

---

## Pre-submission checklist

  Every finding file follows the exact template structure above.
  Title is at most 150 characters.
  Entire file content is at most 15,000 characters.
  No section is left empty or contains placeholder text.
  RVSS 1.0 score is present and was computed by rvss_calculator.py.
  Difficulty to Exploit is consistent with the preconditions documented in the PoC.
  Code Repository link uses a GitHub permalink, not a local path.
  The PoC block has actually been run and its output matches the claimed impact.
  If PoC Status from Phase 4 is Partial, the limitation is stated under Prerequisites.
  No finding is submitted that is absent from the Phase 4.5 finalized list.
  No duplicate findings — one file per root cause.
  Files are named per the convention: <severity>_<finding_slug>.md
