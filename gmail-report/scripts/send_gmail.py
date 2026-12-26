#!/usr/bin/env python3
"""Prepare Gmail messages (default) and send them only after explicit approval.

Effect classification (see SKILL.md effect table and csa/contracts/registry.json):

- default run (no --send):        local-write (writes .eml + SHA-256 receipt)
- ``--send`` without approval:    refused, exit code 2
- ``--send --approve-sha <hash>`` matching the prepared .eml: external-send

Sending always transmits the exact bytes of the prepared ``.eml`` file named by
``--eml`` (or ``--dry-run-eml``): the file must exist and its SHA-256 must equal
``--approve-sha``. Because ``Date`` and ``Message-ID`` are generated at prepare
time, a send run never rebuilds the message from scratch — an approved draft
cannot be silently swapped between approval and send.
"""

from __future__ import annotations

import argparse
import email
import hashlib
import mimetypes
import os
import shutil
import smtplib
import subprocess
import sys
import tempfile
from email import policy
from email.message import EmailMessage
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.utils import formatdate, getaddresses, make_msgid
from pathlib import Path

from gmail_config import (
    first_config_value,
    load_config_dict,
    resolve_config_path,
)

BODY_ENCODING = "utf-8"
CHARSET = "utf-8"
GPG_BIN = "gpg"
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
SMTP_TIMEOUT = 30.0

EXIT_ERROR = 1
EXIT_APPROVAL_REFUSED = 2


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def send_prepared_eml(eml_path: Path) -> tuple[bytes, str, object]:
    """Read a prepared .eml, return (bytes, sha256, parsed message)."""
    approved_bytes = eml_path.read_bytes()
    return approved_bytes, sha256_bytes(approved_bytes), email.message_from_bytes(
        approved_bytes, policy=policy.SMTP
    )


def apply_config(args: argparse.Namespace) -> None:
    config_path = resolve_config_path(getattr(args, "config", None))
    config = load_config_dict(config_path)

    args.config_path = config_path
    args.sender = first_config_value(config, ["sender", "from", "gmail_address"])
    if not args.sender:
        raise ValueError(f"Set sender= in {config_path}")

    args.app_password = first_config_value(
        config,
        ["app_password", "gmail_app_password", "password"],
    )


def split_addresses(values) -> list[str]:
    if not values:
        return []
    parsed = getaddresses(values)
    addresses = [email for _, email in parsed if email]
    if not addresses:
        raise ValueError(f"No valid email addresses found in: {values}")
    return addresses


def sanitize_header_value(value: str, field_name: str) -> str:
    if "\r" in value or "\n" in value:
        raise ValueError(f"{field_name} must not contain newlines")
    return value.strip()


def normalize_message_id(value: str, field_name: str) -> str:
    message_id = sanitize_header_value(value, field_name)
    if not message_id:
        raise ValueError(f"{field_name} must not be empty")
    if not (message_id.startswith("<") and message_id.endswith(">")):
        message_id = f"<{message_id.strip('<>')}>"
    return message_id


def build_references_header(
    references: str | None,
    reply_message_id: str | None,
) -> str | None:
    if references:
        base = sanitize_header_value(references, "--references")
        if reply_message_id and reply_message_id not in base:
            return f"{base} {reply_message_id}"
        return base
    return reply_message_id


def unique_preserve_order(values) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def read_body(args: argparse.Namespace) -> str:
    if args.body and args.body_file:
        raise ValueError("Use only one of --body or --body-file")
    if args.body_file:
        return Path(args.body_file).read_text(encoding=BODY_ENCODING)
    if args.body is not None:
        return args.body
    if not sys.stdin.isatty():
        return sys.stdin.read()
    raise ValueError("Provide --body, --body-file, or pipe the body on stdin")


def add_attachments(message: EmailMessage, paths: list[str]) -> None:
    for raw_path in paths:
        path = Path(raw_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Attachment not found or not a file: {path}")
        content_type, _ = mimetypes.guess_type(str(path))
        if content_type:
            maintype, subtype = content_type.split("/", 1)
        else:
            maintype, subtype = "application", "octet-stream"
        message.add_attachment(
            path.read_bytes(),
            maintype=maintype,
            subtype=subtype,
            filename=path.name,
        )


def set_common_headers(
    message,
    *,
    sender: str,
    to_addrs: list[str],
    cc_addrs: list[str],
    subject: str,
    reply_to: str | None,
    reply_message_id: str | None,
    references: str | None,
) -> None:
    message["From"] = sender
    message["To"] = ", ".join(to_addrs)
    if cc_addrs:
        message["Cc"] = ", ".join(cc_addrs)
    if reply_to:
        message["Reply-To"] = reply_to
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid()
    if reply_message_id:
        message["In-Reply-To"] = reply_message_id
    if references:
        message["References"] = references


def build_inner_message(args: argparse.Namespace, body: str) -> EmailMessage:
    message = EmailMessage(policy=policy.SMTP)
    if args.html:
        message.set_content(
            body,
            subtype="html",
            charset=CHARSET,
            cte="quoted-printable",
        )
    else:
        message.set_content(body, charset=CHARSET, cte="quoted-printable")
    add_attachments(message, args.attach or [])
    return message


def build_plain_message(
    args: argparse.Namespace,
    body: str,
    to_addrs: list[str],
    cc_addrs: list[str],
) -> EmailMessage:
    message = build_inner_message(args, body)
    set_common_headers(
        message,
        sender=args.sender,
        to_addrs=to_addrs,
        cc_addrs=cc_addrs,
        subject=args.subject,
        reply_to=args.reply_to,
        reply_message_id=args.reply_message_id,
        references=args.references,
    )
    return message


def require_gpg(gpg_bin: str) -> str:
    resolved = shutil.which(gpg_bin) if os.path.basename(gpg_bin) == gpg_bin else gpg_bin
    if not resolved:
        raise RuntimeError(f"gpg binary not found on PATH: {gpg_bin}")
    return resolved


def first_fingerprint_from_key_file(gpg_bin: str, key_file: str) -> str:
    key_path = Path(key_file).expanduser().resolve()
    if not key_path.is_file():
        raise FileNotFoundError(f"PGP public key file not found: {key_path}")
    result = subprocess.run(
        [
            gpg_bin,
            "--batch",
            "--with-colons",
            "--import-options",
            "show-only",
            "--import",
            str(key_path),
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Unable to inspect PGP key file: {result.stderr.strip()}")
    for line in result.stdout.splitlines():
        fields = line.split(":")
        if fields and fields[0] == "fpr" and len(fields) > 9 and fields[9]:
            return fields[9]
    raise RuntimeError(f"No fingerprint found in PGP key file: {key_path}")


def run_gpg_encrypt(
    *,
    gpg_bin: str,
    plaintext: bytes,
    recipients: list[str],
    homedir: str | None = None,
) -> str:
    if not recipients:
        raise ValueError("At least one PGP recipient is required")
    command = [
        gpg_bin,
        "--batch",
        "--yes",
        "--trust-model",
        "always",
        "--armor",
        "--encrypt",
        "--output",
        "-",
    ]
    for recipient in recipients:
        command.extend(["--recipient", recipient])
    if homedir:
        command[1:1] = ["--homedir", homedir]
    result = subprocess.run(
        command,
        input=plaintext,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"gpg encryption failed: {stderr}")
    return result.stdout.decode("utf-8", errors="replace")


def encrypt_payload(args: argparse.Namespace, plaintext: bytes) -> str:
    gpg_bin = require_gpg(GPG_BIN)
    if not args.pgp_recipient and not args.pgp_key_file:
        raise ValueError("--encrypt requires --pgp-recipient or --pgp-key-file")

    pgp_recipients = list(args.pgp_recipient or [])
    if args.pgp_key_file:
        key_paths = []
        for key_file in args.pgp_key_file:
            key_path = str(Path(key_file).expanduser().resolve())
            key_paths.append(key_path)
            pgp_recipients.append(first_fingerprint_from_key_file(gpg_bin, key_file))
        pgp_recipients = unique_preserve_order(pgp_recipients)
        with tempfile.TemporaryDirectory(prefix="kimi-gpg-") as homedir:
            for key_path in key_paths:
                import_result = subprocess.run(
                    [gpg_bin, "--homedir", homedir, "--batch", "--import", key_path],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,
                )
                if import_result.returncode != 0:
                    stderr = import_result.stderr.decode(
                        "utf-8", errors="replace"
                    ).strip()
                    raise RuntimeError(f"gpg key import failed: {stderr}")
            return run_gpg_encrypt(
                gpg_bin=gpg_bin,
                plaintext=plaintext,
                recipients=pgp_recipients,
                homedir=homedir,
            )

    return run_gpg_encrypt(
        gpg_bin=gpg_bin,
        plaintext=plaintext,
        recipients=unique_preserve_order(pgp_recipients),
    )


def build_encrypted_message(
    args: argparse.Namespace,
    body: str,
    to_addrs: list[str],
    cc_addrs: list[str],
) -> MIMEMultipart:
    inner = build_inner_message(args, body)
    encrypted_text = encrypt_payload(args, inner.as_bytes(policy=policy.SMTP))

    outer = MIMEMultipart(
        _subtype="encrypted",
        protocol="application/pgp-encrypted",
        policy=policy.SMTP,
    )
    outer.preamble = "This is an OpenPGP/MIME encrypted message (RFC 3156)."
    set_common_headers(
        outer,
        sender=args.sender,
        to_addrs=to_addrs,
        cc_addrs=cc_addrs,
        subject=args.subject,
        reply_to=args.reply_to,
        reply_message_id=args.reply_message_id,
        references=args.references,
    )

    version = MIMEBase("application", "pgp-encrypted", policy=policy.SMTP)
    version.set_payload("Version: 1\r\n")
    version["Content-Transfer-Encoding"] = "7bit"

    encrypted_part = MIMEBase(
        "application",
        "octet-stream",
        name="encrypted.asc",
        policy=policy.SMTP,
    )
    encrypted_part.set_payload(encrypted_text)
    encrypted_part["Content-Description"] = "OpenPGP encrypted message"
    encrypted_part["Content-Disposition"] = 'inline; filename="encrypted.asc"'
    encrypted_part["Content-Transfer-Encoding"] = "7bit"

    outer.attach(version)
    outer.attach(encrypted_part)
    return outer


def send_message(args: argparse.Namespace, message, recipients: list[str]) -> None:
    if not args.app_password:
        raise ValueError(f"Set app_password= in {args.config_path}")
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.ehlo()
        smtp.login(args.sender, args.app_password)
        smtp.send_message(message, from_addr=args.sender, to_addrs=recipients)


def write_dry_run(path: str, message) -> str:
    output_path = Path(path).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    mime_bytes = message.as_bytes(policy=policy.SMTP)
    output_path.write_bytes(mime_bytes)
    print(f"Wrote prepared email to {output_path}")
    return sha256_bytes(mime_bytes)


def print_tracking_headers(message) -> None:
    print(f"Message-ID: {message.get('Message-ID', '')}")
    if message.get("In-Reply-To"):
        print(f"In-Reply-To: {message['In-Reply-To']}")
    if message.get("References"):
        print(f"References: {message['References']}")


def print_effect_line(args: argparse.Namespace) -> None:
    if args.send:
        print("Effect: external-send (approved; actual SMTP delivery)")
    else:
        print("Effect: local-write (prepared .eml only; no SMTP connection)")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Prepare a Gmail message as .eml + SHA-256 (default), or send it "
            "after explicit approval (--send --approve-sha <hash>)."
        )
    )
    parser.add_argument("--to", action="append", required=True, help="Recipient address")
    parser.add_argument("--cc", action="append", help="CC address")
    parser.add_argument("--bcc", action="append", help="BCC address")
    parser.add_argument("--reply-to")
    parser.add_argument(
        "--reply-message-id",
        help="Original Message-ID being replied to; sets In-Reply-To and References",
    )
    parser.add_argument(
        "--references",
        help="Existing References header to preserve when replying to a thread",
    )
    parser.add_argument("--subject", required=True)
    parser.add_argument("--body", help="Message body text")
    parser.add_argument("--body-file", help="Read message body from a file")
    parser.add_argument("--html", action="store_true", help="Treat body as HTML")
    parser.add_argument("--attach", action="append", help="Attachment path; repeatable")
    parser.add_argument("--encrypt", action="store_true", help="Encrypt body and attachments")
    parser.add_argument(
        "--pgp-recipient",
        action="append",
        help="GnuPG recipient key id/email/fingerprint; repeatable",
    )
    parser.add_argument(
        "--pgp-key-file",
        action="append",
        help="ASCII-armored PGP public key file; repeatable",
    )
    parser.add_argument(
        "--eml",
        default=None,
        metavar="PATH",
        help=(
            "Path for the prepared .eml file (default: report-<Message-ID>.eml "
            "in the current directory). Written on every run."
        ),
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help=(
            "Actually deliver via Gmail SMTP (effect: external-send). Requires "
            "--approve-sha matching the prepared MIME hash."
        ),
    )
    parser.add_argument(
        "--approve-sha",
        metavar="SHA256",
        help=(
            "SHA-256 of the prepared MIME bytes, exactly as printed by the "
            "prepare run. Required whenever --send is given."
        ),
    )
    parser.add_argument(
        "--config",
        help="Explicit Gmail config file; skips the default resolution order",
    )
    parser.add_argument(
        "--dry-run-eml",
        metavar="PATH",
        help="Deprecated alias for --eml; still writes the prepared .eml and skips SMTP",
    )
    args = parser.parse_args(argv)

    if args.dry_run_eml:
        if args.eml:
            parser.error("use only one of --eml or --dry-run-eml")
        args.eml = args.dry_run_eml
    if args.send and not args.approve_sha:
        parser.error(
            "--send requires --approve-sha <hash> from a prepared run "
            "(fail closed: no hash, no send)"
        )
    return args


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv if argv is not None else sys.argv[1:])
        apply_config(args)
        if args.reply_message_id:
            args.reply_message_id = normalize_message_id(
                args.reply_message_id,
                "--reply-message-id",
            )
        args.references = build_references_header(args.references, args.reply_message_id)
        to_addrs = split_addresses(args.to)
        cc_addrs = split_addresses(args.cc)
        bcc_addrs = split_addresses(args.bcc)
        recipients = to_addrs + cc_addrs + bcc_addrs

        if args.send:
            # The approved .eml is the exact artifact to transmit; the message
            # is never rebuilt on the send path, so approved bytes are what
            # goes on the wire.
            eml_path = Path(args.eml).expanduser().resolve() if args.eml else None
            if eml_path is None or not eml_path.is_file():
                print(
                    "error: --send requires --eml <path> naming the prepared .eml file "
                    "to transmit. Re-run with the .eml from the prepare run.",
                    file=sys.stderr,
                )
                return EXIT_APPROVAL_REFUSED

            approved_bytes, approved_hash, message = send_prepared_eml(eml_path)
            approval = (args.approve_sha or "").strip().lower()
            if approval != approved_hash:
                print(
                    f"error: --approve-sha does not match {eml_path} "
                    f"(expected {approved_hash}, got {approval or '<none>'}). "
                    "The .eml changed since approval, or the hash is wrong; refusing to send. "
                    "Re-prepare and re-approve if intended.",
                    file=sys.stderr,
                )
                return EXIT_APPROVAL_REFUSED

            send_message(args, message, recipients)
            print(
                f"Sent email to {', '.join(to_addrs)}"
                f"{' using PGP/MIME encryption' if args.encrypt else ''}."
            )
            print(f"Sent-SHA256: {approved_hash}")
            print_effect_line(args)
            return 0

        body = read_body(args)
        if args.encrypt:
            message = build_encrypted_message(args, body, to_addrs, cc_addrs)
        else:
            message = build_plain_message(args, body, to_addrs, cc_addrs)

        output_path = args.eml or f"report-{message.get('Message-ID', '').strip('<>')}.eml"
        write_dry_run(output_path, message)
        written_hash = sha256_bytes(
            Path(output_path).expanduser().resolve().read_bytes()
        )
        print(f"Prepared-SHA256: {written_hash}")
        print_tracking_headers(message)
        print_effect_line(args)
        print(
            "Nothing was sent. To deliver this exact message, re-run with "
            f"--send --approve-sha {written_hash}"
        )
        return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
