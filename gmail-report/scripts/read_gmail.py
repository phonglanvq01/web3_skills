#!/usr/bin/env python3
r"""Read Gmail threads and detect replies using Gmail IMAP extensions.

Effect classification (see SKILL.md effect table): every subcommand here is a
pure `read` — IMAP connects read-only and uses BODY.PEEK, so no \Seen flags are
set. Reply commands are printed, never executed. With ``--prepared``, a reply
command is additionally written as an .eml + SHA-256 gate for send_gmail.py;
the operator must run that command with ``--send --approve-sha <hash>`` to
deliver it.
"""

from __future__ import annotations

import argparse
import email
import hashlib
import imaplib
import re
import shlex
import sys
from dataclasses import dataclass
from email.header import decode_header
from email.message import Message
from email.utils import getaddresses, parsedate_to_datetime, parseaddr
from pathlib import Path
from typing import Iterable

from gmail_config import first_config_value, load_config_dict, resolve_config_path

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
IMAP_TIMEOUT = 20
SEND_SCRIPT = Path(__file__).resolve().parent / "send_gmail.py"
HEADER_FIELDS = (
    "DATE FROM TO CC SUBJECT MESSAGE-ID IN-REPLY-TO REFERENCES REPLY-TO"
)


@dataclass
class GmailConfig:
    sender: str
    app_password: str
    config_path: Path


@dataclass
class MailboxInfo:
    name: str
    flags: set[str]


@dataclass
class MessageRecord:
    uid: str
    seq: str
    thread_id: str
    gmail_msg_id: str
    labels: str
    flags: str
    internal_date: str
    date: str
    from_: str
    to: str
    cc: str
    reply_to: str
    subject: str
    message_id: str
    in_reply_to: str
    references: str


def decode_mime(value: str | None) -> str:
    if not value:
        return ""
    parts: list[str] = []
    for chunk, encoding in decode_header(value):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(encoding or "utf-8", errors="replace"))
        else:
            parts.append(chunk)
    return "".join(parts)


def load_config(path: str | None = None) -> GmailConfig:
    config_path = resolve_config_path(path)
    config = load_config_dict(config_path)

    sender = first_config_value(config, ["sender", "from", "gmail_address"])
    app_password = first_config_value(
        config,
        ["app_password", "gmail_app_password", "password"],
    )
    if not sender:
        raise ValueError(f"Set sender= in {config_path}")
    if not app_password:
        raise ValueError(f"Set app_password= in {config_path}")
    return GmailConfig(sender=sender, app_password=app_password, config_path=config_path)


def normalize_message_id(value: str) -> str:
    message_id = value.strip()
    if not message_id:
        raise ValueError("Message-ID must not be empty")
    if not (message_id.startswith("<") and message_id.endswith(">")):
        message_id = f"<{message_id.strip('<>')}>"
    return message_id


def parse_mailbox_line(raw: bytes) -> MailboxInfo | None:
    text = raw.decode("utf-8", errors="replace")
    flags_match = re.search(r"\((.*?)\)", text)
    if not flags_match:
        return None
    flags = {flag.strip().lower() for flag in flags_match.group(1).split() if flag.strip()}
    name_part = text[flags_match.end() :].strip()
    delimiter_match = re.match(r'"[^"]*"\s+(.*)$', name_part)
    if delimiter_match:
        name_part = delimiter_match.group(1).strip()
    if name_part.startswith('"') and name_part.endswith('"'):
        name = name_part[1:-1].replace(r"\"", '"').replace(r"\\", "\\")
    else:
        name = name_part
    return MailboxInfo(name=name, flags=flags)


def quote_mailbox(name: str) -> str:
    if name.upper() == "INBOX":
        return "INBOX"
    escaped = name.replace("\\", "\\\\").replace('"', r"\"")
    return f'"{escaped}"'


def list_mailboxes(imap: imaplib.IMAP4_SSL) -> list[MailboxInfo]:
    status, data = imap.list()
    if status != "OK":
        raise RuntimeError("Unable to list Gmail mailboxes")
    mailboxes: list[MailboxInfo] = []
    for raw in data:
        if isinstance(raw, bytes):
            parsed = parse_mailbox_line(raw)
            if parsed:
                mailboxes.append(parsed)
    return mailboxes


def find_special_mailbox(
    mailboxes: list[MailboxInfo],
    special_flag: str,
    fallbacks: Iterable[str],
) -> str:
    flag = special_flag.lower()
    for mailbox in mailboxes:
        if flag in mailbox.flags:
            return mailbox.name
    names = {mailbox.name.lower(): mailbox.name for mailbox in mailboxes}
    for fallback in fallbacks:
        found = names.get(fallback.lower())
        if found:
            return found
    raise RuntimeError(f"Unable to find Gmail mailbox for {special_flag}")


def resolve_mailbox(imap: imaplib.IMAP4_SSL, selector: str) -> str:
    selector = selector.lower()
    if selector == "inbox":
        return "INBOX"
    mailboxes = list_mailboxes(imap)
    if selector == "sent":
        return find_special_mailbox(
            mailboxes,
            r"\sent",
            ["[Gmail]/Sent Mail", "[Google Mail]/Sent Mail", "Sent Mail", "Sent"],
        )
    if selector == "all":
        return find_special_mailbox(
            mailboxes,
            r"\all",
            ["[Gmail]/All Mail", "[Google Mail]/All Mail", "All Mail"],
        )
    return selector


def select_mailbox(
    imap: imaplib.IMAP4_SSL,
    selector: str,
    *,
    readonly: bool = True,
) -> int:
    mailbox = resolve_mailbox(imap, selector)
    status, data = imap.select(quote_mailbox(mailbox), readonly=readonly)
    if status != "OK":
        raise RuntimeError(f"Unable to select mailbox: {mailbox}")
    return int(data[0] or 0)


def attr_value(prefix: str, name: str) -> str:
    match = re.search(rf"\b{re.escape(name)}\s+([^\s()]+)", prefix)
    return match.group(1) if match else ""


def attr_quoted(prefix: str, name: str) -> str:
    match = re.search(rf'\b{re.escape(name)}\s+"([^"]*)"', prefix)
    return match.group(1) if match else ""


def attr_parens(prefix: str, name: str) -> str:
    match = re.search(rf"\b{re.escape(name)}\s+\((.*?)\)", prefix)
    return match.group(1) if match else ""


def record_from_fetch(prefix: bytes, raw_headers: bytes) -> MessageRecord:
    prefix_text = prefix.decode("utf-8", errors="replace")
    msg = email.message_from_bytes(raw_headers)
    seq_match = re.match(r"(\d+)", prefix_text)
    return MessageRecord(
        uid=attr_value(prefix_text, "UID"),
        seq=seq_match.group(1) if seq_match else "",
        thread_id=attr_value(prefix_text, "X-GM-THRID"),
        gmail_msg_id=attr_value(prefix_text, "X-GM-MSGID"),
        labels=attr_parens(prefix_text, "X-GM-LABELS"),
        flags=attr_parens(prefix_text, "FLAGS"),
        internal_date=attr_quoted(prefix_text, "INTERNALDATE"),
        date=decode_mime(msg.get("Date")),
        from_=decode_mime(msg.get("From")),
        to=decode_mime(msg.get("To")),
        cc=decode_mime(msg.get("Cc")),
        reply_to=decode_mime(msg.get("Reply-To")),
        subject=decode_mime(msg.get("Subject")),
        message_id=decode_mime(msg.get("Message-ID")),
        in_reply_to=decode_mime(msg.get("In-Reply-To")),
        references=decode_mime(msg.get("References")),
    )


def parse_fetch_records(data: list) -> list[MessageRecord]:
    records: list[MessageRecord] = []
    for item in data:
        if isinstance(item, tuple):
            records.append(record_from_fetch(item[0], item[1]))
    return records


def fetch_headers_by_sequence(
    imap: imaplib.IMAP4_SSL,
    sequence: str,
) -> list[MessageRecord]:
    query = (
        f"(UID X-GM-THRID X-GM-MSGID X-GM-LABELS INTERNALDATE FLAGS "
        f"BODY.PEEK[HEADER.FIELDS ({HEADER_FIELDS})])"
    )
    status, data = imap.fetch(sequence, query)
    if status != "OK":
        raise RuntimeError(f"Unable to fetch sequence: {sequence}")
    return parse_fetch_records(data)


def fetch_headers_by_uids(
    imap: imaplib.IMAP4_SSL,
    uids: Iterable[str],
) -> list[MessageRecord]:
    uid_list = [uid for uid in uids if uid]
    if not uid_list:
        return []
    query = (
        f"(UID X-GM-THRID X-GM-MSGID X-GM-LABELS INTERNALDATE FLAGS "
        f"BODY.PEEK[HEADER.FIELDS ({HEADER_FIELDS})])"
    )
    status, data = imap.uid("fetch", ",".join(uid_list), query)
    if status != "OK":
        raise RuntimeError("Unable to fetch Gmail headers by UID")
    return parse_fetch_records(data)


def search_uids(imap: imaplib.IMAP4_SSL, *criteria: str) -> list[str]:
    status, data = imap.uid("search", None, *criteria)
    if status != "OK":
        raise RuntimeError(f"Unable to search Gmail with criteria: {' '.join(criteria)}")
    return data[0].decode("ascii", errors="replace").split() if data and data[0] else []


def find_record_by_message_id(
    imap: imaplib.IMAP4_SSL,
    message_id: str,
) -> MessageRecord:
    normalized = normalize_message_id(message_id)
    select_mailbox(imap, "all")
    uids = search_uids(imap, "HEADER", "Message-ID", f'"{normalized}"')
    if not uids:
        raw_query = f'rfc822msgid:{normalized.strip("<>")}'
        uids = search_uids(imap, "X-GM-RAW", f'"{raw_query}"')
    if not uids:
        raise RuntimeError(f"No Gmail message found for Message-ID: {normalized}")
    records = fetch_headers_by_uids(imap, [uids[-1]])
    if not records:
        raise RuntimeError(f"Unable to fetch message for Message-ID: {normalized}")
    return records[0]


def records_for_thread_id(
    imap: imaplib.IMAP4_SSL,
    thread_id: str,
) -> list[MessageRecord]:
    select_mailbox(imap, "all")
    uids = search_uids(imap, "X-GM-THRID", thread_id)
    records = fetch_headers_by_uids(imap, uids)
    return sorted(records, key=record_sort_key)


def parse_date(value: str):
    try:
        return parsedate_to_datetime(value) if value else None
    except (TypeError, ValueError, IndexError):
        return None


def record_sort_key(record: MessageRecord) -> tuple[int, str]:
    date_value = parse_date(record.date)
    if date_value:
        return (int(date_value.timestamp()), record.uid)
    return (0, record.uid)


def extract_email(value: str) -> str:
    return parseaddr(value)[1].lower()


def is_from_self(record: MessageRecord, sender: str) -> bool:
    return extract_email(record.from_) == sender.lower()


def reply_recipient(record: MessageRecord) -> str:
    addresses = getaddresses([record.reply_to or record.from_])
    for _, address in addresses:
        if address:
            return address
    return record.reply_to or record.from_


def reply_subject(subject: str) -> str:
    stripped = subject.strip()
    if stripped.lower().startswith("re:"):
        return stripped
    return f"Re: {stripped}" if stripped else "Re:"


def record_arrival_key(record: MessageRecord):
    """Sort key for the internal receive time; falls back to Date."""
    parsed = parse_date(record.date)
    if parsed and parsed.tzinfo is not None:
        return (1, parsed.timestamp(), record.uid)
    internal = parse_internaldate(record.internal_date)
    if internal:
        return (1, internal, record.uid)
    return (0, 0.0, record.uid)


def parse_internaldate(value: str):
    if not value:
        return None
    from email.utils import parsedate_tz, mktime_tz

    try:
        return mktime_tz(parsedate_tz(value.replace("_", " ")))
    except (TypeError, ValueError):
        return None


def write_prepared_reply(command: str, eml_path: str) -> str:
    """Build the reply MIME, write it as .eml, and return its SHA-256.

    The operator must run the printed command with --send --approve-sha
    matching this hash; the reply is never executed automatically.
    """
    parts = shlex.split(command)
    if "--body-file" not in parts:
        raise RuntimeError("reply command is missing --body-file")
    index = parts.index("--body-file")
    if index + 1 >= len(parts):
        raise RuntimeError("reply command is missing a --body-file value")
    body_path = Path(parts[index + 1]).expanduser()
    if not body_path.is_file():
        raise RuntimeError(
            f"reply body file not found: {body_path}. "
            "Create it with the reply text, then re-run with --prepared."
        )
    body = body_path.read_text(encoding="utf-8")

    def value_after(flag: str) -> str | None:
        if flag not in parts:
            return None
        flag_index = parts.index(flag)
        if flag_index + 1 >= len(parts):
            return None
        return parts[flag_index + 1]

    to_addr = value_after("--to")
    subject = value_after("--subject")
    reply_message_id = value_after("--reply-message-id")
    references = value_after("--references")

    from email import policy
    from email.message import EmailMessage
    from email.utils import formatdate, make_msgid

    message = EmailMessage(policy=policy.SMTP)
    message["From"] = ""
    message["To"] = to_addr or ""
    message["Subject"] = subject or ""
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid()
    if reply_message_id:
        message["In-Reply-To"] = reply_message_id
    if references:
        message["References"] = references
    message.set_content(body, charset="utf-8", cte="quoted-printable")

    output_path = Path(eml_path).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    mime_bytes = message.as_bytes(policy=policy.SMTP)
    output_path.write_bytes(mime_bytes)
    return hashlib.sha256(mime_bytes).hexdigest()


def shell_reply_command(
    record: MessageRecord,
    body_file: str = "reply.txt",
    *,
    prepared: bool = False,
    eml_path: str | None = None,
) -> str:
    command = [
        "python3",
        str(SEND_SCRIPT),
        "--to",
        reply_recipient(record),
        "--subject",
        reply_subject(record.subject),
        "--body-file",
        body_file,
        "--reply-message-id",
        record.message_id,
    ]
    references = record.references or record.in_reply_to
    if references:
        command.extend(["--references", references])
    if eml_path:
        command.extend(["--eml", eml_path])
    rendered = " ".join(shlex.quote(part) for part in command)
    if not prepared:
        return rendered
    return (
        "# Operator-approved send (external-send): run the command below with "
        "--send --approve-sha <hash from the prepared .eml>. Never auto-execute.\n"
        + rendered
    )


def print_record(record: MessageRecord, *, include_ids: bool = True) -> None:
    print(f"- Date: {record.date}")
    print(f"  From: {record.from_}")
    print(f"  To: {record.to}")
    if record.cc:
        print(f"  Cc: {record.cc}")
    print(f"  Subject: {record.subject}")
    print(f"  Thread-ID: {record.thread_id}")
    if include_ids:
        print(f"  UID: {record.uid}")
        print(f"  Message-ID: {record.message_id}")
        if record.in_reply_to:
            print(f"  In-Reply-To: {record.in_reply_to}")
        if record.references:
            print(f"  References: {record.references}")
    if record.labels:
        print(f"  Labels: {record.labels}")


def fetch_full_message(imap: imaplib.IMAP4_SSL, uid: str) -> Message:
    status, data = imap.uid("fetch", uid, "(BODY.PEEK[])")
    if status != "OK":
        raise RuntimeError(f"Unable to fetch full message UID {uid}")
    for item in data:
        if isinstance(item, tuple):
            return email.message_from_bytes(item[1])
    raise RuntimeError(f"Missing full message payload for UID {uid}")


def text_body_preview(message: Message, limit: int) -> str:
    parts: list[str] = []
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_maintype() == "multipart":
                continue
            if part.get_content_disposition() == "attachment":
                continue
            if part.get_content_type() != "text/plain":
                continue
            payload = part.get_payload(decode=True)
            if payload is not None:
                charset = part.get_content_charset() or "utf-8"
                parts.append(payload.decode(charset, errors="replace"))
    else:
        payload = message.get_payload(decode=True)
        if payload is not None:
            charset = message.get_content_charset() or "utf-8"
            parts.append(payload.decode(charset, errors="replace"))
    body = "\n".join(part.strip() for part in parts if part.strip())
    if len(body) > limit:
        return body[:limit].rstrip() + "\n..."
    return body


def command_latest(args: argparse.Namespace, config: GmailConfig) -> None:
    with imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=IMAP_TIMEOUT) as imap:
        imap.login(config.sender, config.app_password)
        total = select_mailbox(imap, args.mailbox)
        start = max(1, total - args.limit + 1)
        sequence = f"{start}:{total}" if total else "1:0"
        records = fetch_headers_by_sequence(imap, sequence) if total else []
        print(f"{args.mailbox.upper()} total: {total}")
        print(f"Latest {len(records)} message(s), newest first:")
        for record in sorted(records, key=record_sort_key, reverse=True):
            print_record(record)
        imap.logout()


def command_thread(args: argparse.Namespace, config: GmailConfig) -> None:
    with imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=IMAP_TIMEOUT) as imap:
        imap.login(config.sender, config.app_password)
        if args.message_id:
            anchor = find_record_by_message_id(imap, args.message_id)
            thread_id = anchor.thread_id
        else:
            thread_id = args.thread_id
        records = records_for_thread_id(imap, thread_id)
        print(f"Thread-ID: {thread_id}")
        print(f"Messages: {len(records)}")
        for record in records:
            print_record(record)
            if args.body:
                full = fetch_full_message(imap, record.uid)
                preview = text_body_preview(full, args.body_limit)
                if preview:
                    print("  Body:")
                    for line in preview.splitlines():
                        print(f"    {line}")
        if args.reply_command and records:
            latest_external = [
                record for record in records if not is_from_self(record, config.sender)
            ]
            target = latest_external[-1] if latest_external else records[-1]
            eml_path = args.eml_path or "reply.eml" if args.prepared else None
            print("Reply command:")
            print(shell_reply_command(target, args.body_file, eml_path=eml_path))
            if args.prepared:
                print("Prepared reply (local-write; never sent automatically):")
                digest = write_prepared_reply(
                    shell_reply_command(target, args.body_file), str(eml_path)
                )
                print(f"  .eml: {Path(eml_path).expanduser().resolve()}")
                print(f"  SHA-256: {digest}")
                print(
                    "  To send after operator review, run the reply command above "
                    f"with --send --approve-sha {digest}"
                )
        imap.logout()


def command_sent_replies(args: argparse.Namespace, config: GmailConfig) -> None:
    with imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=IMAP_TIMEOUT) as imap:
        imap.login(config.sender, config.app_password)
        total = select_mailbox(imap, "sent")
        start = max(1, total - args.limit + 1)
        sent_records = fetch_headers_by_sequence(imap, f"{start}:{total}") if total else []
        print(f"Sent checked: {len(sent_records)} of {total}")
        for sent in sorted(sent_records, key=record_sort_key, reverse=True):
            thread = records_for_thread_id(imap, sent.thread_id)
            sent_arrival = record_arrival_key(sent)
            external_after: list[MessageRecord] = []
            for record in thread:
                if is_from_self(record, config.sender):
                    continue
                if record_arrival_key(record) > sent_arrival:
                    external_after.append(record)
            print(f"- Sent: {sent.date}")
            print(f"  To: {sent.to}")
            print(f"  Subject: {sent.subject}")
            print(f"  Thread-ID: {sent.thread_id}")
            print(f"  Message-ID: {sent.message_id}")
            if external_after:
                latest = max(external_after, key=record_arrival_key)
                print("  Status: replied")
                print(f"  Latest reply from: {latest.from_}")
                print(f"  Latest reply date: {latest.date}")
                print(f"  Latest reply subject: {latest.subject}")
                print(f"  Latest reply Message-ID: {latest.message_id}")
                if args.reply_command:
                    eml_path = (
                        (args.eml_path or f"reply-{latest.message_id.strip('<>')}.eml")
                        if args.prepared
                        else None
                    )
                    print("  Reply command:")
                    print(f"    {shell_reply_command(latest, args.body_file, eml_path=eml_path)}")
                    if args.prepared:
                        print("  Prepared reply (local-write; never sent automatically):")
                        digest = write_prepared_reply(
                            shell_reply_command(latest, args.body_file), str(eml_path)
                        )
                        print(f"    .eml: {Path(eml_path).expanduser().resolve()}")
                        print(f"    SHA-256: {digest}")
                        print(
                            "    To send after operator review, run the reply command "
                            f"above with --send --approve-sha {digest}"
                        )
            else:
                print("  Status: no reply yet")
        imap.logout()


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read Gmail with IMAP and track Gmail threads/replies (read-only)."
    )
    parser.add_argument(
        "--config",
        help="Explicit Gmail config file; skips the default resolution order",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    latest = subparsers.add_parser("latest", help="List latest message headers")
    latest.add_argument("--mailbox", default="inbox", choices=["inbox", "sent", "all"])
    latest.add_argument("--limit", type=int, default=10)
    latest.set_defaults(func=command_latest)

    thread = subparsers.add_parser("thread", help="Show a Gmail thread")
    thread_target = thread.add_mutually_exclusive_group(required=True)
    thread_target.add_argument("--message-id", help="RFC Message-ID inside the thread")
    thread_target.add_argument("--thread-id", help="Gmail X-GM-THRID")
    thread.add_argument("--body", action="store_true", help="Print text/plain body previews")
    thread.add_argument("--body-limit", type=int, default=2000)
    thread.add_argument(
        "--reply-command",
        action="store_true",
        help="Print a send_gmail.py command to reply to the latest external message",
    )
    thread.add_argument(
        "--prepared",
        action="store_true",
        help="With --reply-command: also write the reply as .eml + SHA-256 for operator approval",
    )
    thread.add_argument(
        "--eml-path",
        default=None,
        help="Path for the prepared reply .eml (default: reply.eml)",
    )
    thread.add_argument("--body-file", default="reply.txt")
    thread.set_defaults(func=command_thread)

    sent_replies = subparsers.add_parser(
        "sent-replies",
        help="Check recent sent messages and whether Gmail threads have replies",
    )
    sent_replies.add_argument("--limit", type=int, default=20)
    sent_replies.add_argument(
        "--reply-command",
        action="store_true",
        help="Print reply commands for sent messages that have received replies",
    )
    sent_replies.add_argument(
        "--prepared",
        action="store_true",
        help="With --reply-command: also write each reply as .eml + SHA-256 for operator approval",
    )
    sent_replies.add_argument(
        "--eml-path",
        default=None,
        help="Path for the prepared reply .eml (default: reply-<message-id>.eml)",
    )
    sent_replies.add_argument("--body-file", default="reply.txt")
    sent_replies.set_defaults(func=command_sent_replies)

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv if argv is not None else sys.argv[1:])
        config = load_config(args.config)
        args.func(args, config)
        return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
