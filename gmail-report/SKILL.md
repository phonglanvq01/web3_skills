---
name: gmail-report
description: "Gmail-only sending, reading, tracking, and in-thread replying for bug bounty and vulnerability disclosure email, plus the writing standard for the disclosure itself (subject rules, 7-section body, email_/poc_ file pair, hard-fail checklist). Use for Gmail SMTP sends, Gmail IMAP reads, checking whether sent reports received replies, listing Gmail X-GM-THRID threads, replying with In-Reply-To/References, .eml prepare runs with SHA-256 approval, attachments, and optional PGP/MIME encryption."
---

# Gmail Report

## Core

Use `scripts/send_gmail.py` to prepare and (after explicit approval) send through Gmail SMTP, and `scripts/read_gmail.py` to read/track threads through Gmail IMAP. Prefer Gmail `X-GM-THRID` for thread inspection, and use RFC headers (`Message-ID`, `In-Reply-To`, `References`) for outbound replies.

Run examples from this skill directory, or replace `./scripts/...` with the absolute path to the skill's `scripts/` directory.

**Sending is approval-gated (fail closed).** With no send flag, `send_gmail.py` only builds the MIME message, writes it as `.eml`, and prints its SHA-256 — no SMTP connection is made. Actual delivery requires BOTH `--send` AND `--approve-sha <hash>` where the hash is the SHA-256 of the prepared `.eml` file named by `--eml`. The send run transmits the exact bytes of that file (it never rebuilds the message), so a draft cannot be silently swapped between approval and send; if the `.eml` changed since approval, the hash no longer matches and the send is refused.

The scripts intentionally hardcode Gmail endpoints: SMTP `smtp.gmail.com:587` with STARTTLS and IMAP `imap.gmail.com:993` with SSL/TLS.

## Config resolution (both scripts, one shared resolver)

`scripts/gmail_config.py` is used by both `send_gmail.py` and `read_gmail.py`. Single documented order, first match wins:

1. explicit `--config <path>` flag (strict: must exist, otherwise fail closed)
2. `CSA_GMAIL_CONFIG` environment variable (strict: must exist)
3. `~/.config/csa/gmail.conf`
4. `~/.agents/.gmail_config` (default)
5. `~/.kimi-code/.gmail_config` (legacy)
6. `~/.codex/.gmail_config` (legacy)

When nothing resolves, the script exits with an error listing every path tried — it never silently picks a different config per script.

```text
sender=sender@gmail.com
app_password=gmail-app-password
```

Keep it private:

```bash
chmod 600 ~/.agents/.gmail_config
```

## Effect labels

Labels follow `csa/contracts/registry.json` (`read` / `local-write` / `tool-state-write` / `target-send` / `external-send`).

| Script / command | Effect | Approval needed |
|---|---|---|
| `send_gmail.py` (default, no `--send`) | `local-write` (writes `.eml` + prints SHA-256) | No |
| `send_gmail.py --send --eml <path> --approve-sha <hash>` | `external-send` (transmits the exact approved `.eml` bytes) | Yes: `--approve-sha` must match the SHA-256 of that `.eml` |
| `send_gmail.py --send` without `--approve-sha` or with a mismatched hash | refused (exit code 2) | — |
| `read_gmail.py latest` | `read` (IMAP readonly + `BODY.PEEK`) | No |
| `read_gmail.py thread` | `read` | No |
| `read_gmail.py thread --prepared` | `read` + `local-write` (writes reply `.eml` + SHA-256) | No (the reply itself is never sent) |
| `read_gmail.py sent-replies` | `read` | No |
| `read_gmail.py sent-replies --prepared` | `read` + `local-write` | No (same) |

Sending mail is an **external-send**: an effect that leaves the local system and the target, so it requires explicit operator approval every time. IMAP reads via `BODY.PEEK` are pure `read` and never mark messages as seen.

## Composing the report

`references/email-disclosure.md` is the writing standard: subject rules, the seven
body sections and their order, the `email_<severity>_<slug>.md` + `poc_<slug>.*`
file pair, the pre-submit checklist, and the hard-fail list. It is vendored in
this skill, so it is readable offline and does not depend on any external prompt
directory.

Read it before drafting. The rules that reject reports most often:

- **One finding per email.** No "related issue", no P.S., no second finding in the
  PoC file.
- **Section 4 is terminal output**, never the PoC source, never a reconstructed
  result. For Unconfirmed, say so and give the code trace.
- **Location is a public permalink.** A local or workspace path is a hard fail.
- **The four scoring values** (Severity, Confidence, Attack Complexity, PoC Status)
  are copied from `../final-triage`, never re-scored while writing. Do not send a
  disclosure for a finding that has not passed that gate: if the gate has not run,
  the honest status is Unconfirmed, not a severity you invented here.
- **Remaining-count in the closing must be arithmetically true.**

The reference has no send path; this skill's `--send --approve-sha` gate is the
operator approval it assumes.

For a Remedy contest target the reference does not apply — use
`references/remedy-submission.md` instead (single self-contained markdown per
finding, RVSS score from the bundled calculator).

## Bounty Flow

1. Pass `../final-triage` first. Its verdict supplies the Severity, Confidence, Attack Complexity, and PoC Status that this flow copies rather than recomputes. No verdict, no disclosure.
2. Draft report/reply text in a file. For protocol-side issues, compose it with `references/email-disclosure.md` (see "Composing the report" below); the finding content baseline is `../web3-pentest/references/finding-deliverable-standard.md`.
3. Confirm scope, impact, proof, and attachment hygiene before sending.
4. Prepare the send (default, no SMTP): the script writes `.eml` and prints `Prepared-SHA256`.
5. Have the operator review the `.eml` and its SHA-256.
6. Deliver with `--send --approve-sha <hash>`; keep the printed `Message-ID`.
7. Check replies with `read_gmail.py sent-replies --reply-command`.
8. Inspect a specific thread with `read_gmail.py thread --message-id ... --body --reply-command`.
9. Use the printed reply command, then replace `reply.txt` with the real reply body.

Prepare (default — writes .eml, no SMTP touch):

```bash
python3 ./scripts/send_gmail.py \
  --to "security@example.com" \
  --subject "[Security Report] Vulnerability title" \
  --body-file report.txt
```

The script prints something like:

```text
Prepared-SHA256: <64-hex>
Wrote prepared email to /path/to/report-<Message-ID>.eml
Effect: local-write (prepared .eml only; no SMTP connection)
Nothing was sent. To deliver this exact message, re-run with --send --approve-sha <64-hex>
```

Deliver after operator review (external-send, explicit approval — same `.eml`, same command, plus the two flags):

```bash
python3 ./scripts/send_gmail.py \
  --to "security@example.com" \
  --subject "[Security Report] Vulnerability title" \
  --body-file report.txt \
  --eml report-<Message-ID>.eml \
  --send \
  --approve-sha <Prepared-SHA256>
```

The send run transmits the exact bytes of the `.eml` named by `--eml` — it does not rebuild the message — and verifies its SHA-256 against `--approve-sha` first. `--send` without `--approve-sha`, without `--eml`, or with a hash that does not match the file, is refused (fail closed, exit code 2).

Check recent sent reports:

```bash
python3 ./scripts/read_gmail.py \
  sent-replies --limit 20 --reply-command
```

Inspect a thread and get the correct reply command:

```bash
python3 ./scripts/read_gmail.py \
  thread --message-id "<message-id>" --body --reply-command
```

Reply in-thread — two steps, never auto-executed:

1. Prepare the reply (writes `reply.eml` + SHA-256; no SMTP):

```bash
python3 ./scripts/read_gmail.py \
  thread --message-id "<message-id>" --reply-command --prepared
```

2. After the operator reviews the recipient (derived from the received mail) and the `.eml`, deliver:

```bash
python3 ./scripts/send_gmail.py \
  --to "security@example.com" \
  --subject "Re: [Security Report] Vulnerability title" \
  --body-file reply.txt \
  --reply-message-id "<latest-message-id>" \
  --references "<existing-references>" \
  --eml reply.eml \
  --send \
  --approve-sha <SHA-256 from step 1>
```

For a direct reply with no existing `References`, use only `--reply-message-id`; the script sets both `In-Reply-To` and `References`.

## Other Commands

List latest headers:

```bash
python3 ./scripts/read_gmail.py \
  latest --mailbox inbox --limit 10
```

Supported mailbox selectors: `inbox`, `sent`, `all`.

Prepare encrypted PGP/MIME (default; add `--send --approve-sha <hash>` to deliver):

```bash
python3 ./scripts/send_gmail.py \
  --to "security@example.com" \
  --subject "[Security Report] Vulnerability title" \
  --body-file report.txt \
  --encrypt \
  --pgp-key-file company-public-key.asc
```

Use `--attach` for attachments, repeat `--to`/`--cc`/`--bcc`/`--attach`/`--pgp-key-file` as needed, and use `--html` only for intentional HTML bodies.

## Safety

- Sending is dry-run by default: no `--send` means no SMTP connection at all.
- Actual sending requires BOTH `--send` and `--approve-sha <hash>` matching the SHA-256 of the prepared `.eml` named by `--eml` (fail closed); the send transmits that file's exact bytes.
- The reply recipient is derived from a received mail; the prepared reply must be operator-approved via the same hash gate before sending — never auto-execute it.
- Do not invent recipients, subjects, or report bodies for real outbound mail.
- BCC is sent through SMTP but omitted from message headers.
- PGP/MIME encrypts body and attachments, not normal email headers.
- Treat `app_password` as a mailbox secret: it can send through SMTP and read through IMAP if the account permits it.
- Do not send a bounty report until the finding has reproducible proof or exact static evidence, scoped impact, and non-secret attachments.
