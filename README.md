# web3_skills

Agent skills (agentskills.io format) for web3 / smart-contract security auditing, bug-bounty triage and reporting.

| Skill | Purpose |
|---|---|
| `web3-pentest` | Entry skill + router for web3 attack surfaces (oracles, upgrades, cross-chain, signatures/auth) |
| `protocol-business-logic` | Invariant & business-logic testing for on-chain protocols |
| `spec-alignment` | Compare implementation against spec/docs and rubric divergences |
| `final-triage` | Adjudicate findings before submission — exploitability, mainnet verification, severity |
| `swarm-planner` | Multi-agent intent planning/dispatch scripts |
| `engagement-memory` | Persistent engagement store (SQLite schema + scripts) for attack surface / findings / notes |
| `gmail-report` | Send / read / thread bug-bounty reports through Gmail SMTP+IMAP |

Each skill directory contains `SKILL.md` (frontmatter: name, description) plus `references/`, `scripts/` and `assets/` as needed.

## Install

Copy the skill directories into your agent's skills folder, e.g.:

```bash
cp -r ./* ~/.agents/skills/
```
