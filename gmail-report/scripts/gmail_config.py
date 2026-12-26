#!/usr/bin/env python3
"""Shared Gmail config resolution for send_gmail.py and read_gmail.py.

Single documented resolution order (first match wins):

1. explicit ``--config`` flag (strict: must exist, otherwise fail closed)
2. ``CSA_GMAIL_CONFIG`` environment variable (strict: must exist)
3. ``~/.config/csa/gmail.conf``
4. ``~/.agents/.gmail_config`` (default)
5. ``~/.kimi-code/.gmail_config`` (legacy)
6. ``~/.codex/.gmail_config`` (legacy)

When nothing resolves, :func:`resolve_config_path` raises
:class:`FileNotFoundError` listing every path that was tried. Both scripts
must use this resolver so they can never silently pick different configs.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Iterable

ENV_VAR = "CSA_GMAIL_CONFIG"
CONFIG_FILENAME = ".gmail_config"
XDG_CONFIG_RELPATH = ("csa", "gmail.conf")


def _legacy_candidates(home: Path) -> list[Path]:
    return [
        home / ".config" / Path(*XDG_CONFIG_RELPATH),
        home / ".agents" / CONFIG_FILENAME,
        home / ".kimi-code" / CONFIG_FILENAME,
        home / ".codex" / CONFIG_FILENAME,
    ]


def candidate_paths(home: Path | None = None) -> list[Path]:
    """Every default candidate, in resolution order (flag/env excluded)."""
    return _legacy_candidates(home if home is not None else Path.home())


def _missing_error(tried: list[Path], env_value: str | None) -> FileNotFoundError:
    lines = ["No Gmail config found. Tried:"]
    if env_value:
        lines.append(f"  - CSA_GMAIL_CONFIG={env_value}")
    lines.extend(f"  - {path}" for path in tried)
    lines.append(
        "Create one with sender= and app_password= (chmod 600), pass --config, "
        f"or set {ENV_VAR}."
    )
    return FileNotFoundError("\n".join(lines))


def resolve_config_path(
    explicit: str | None = None,
    *,
    env: dict[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Resolve the Gmail config file path; fail closed when nothing resolves."""
    env_map = os.environ if env is None else env
    env_value = env_map.get(ENV_VAR, "").strip() or None

    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return path
        raise FileNotFoundError(
            f"Gmail config not found at --config path: {path}. "
            "An explicit path must exist; no silent fallback."
        )

    if env_value:
        path = Path(env_value).expanduser()
        if path.is_file():
            return path
        raise FileNotFoundError(
            f"Gmail config not found at {ENV_VAR}={env_value}. "
            "An explicit env path must exist; no silent fallback."
        )

    for path in candidate_paths(home):
        if path.is_file():
            return path

    tried = candidate_paths(home)
    raise _missing_error(tried, None)


def parse_config_line(line: str, line_number: int) -> tuple[str, str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    if stripped.startswith("export "):
        stripped = stripped[len("export ") :].strip()
    if "=" not in stripped:
        raise ValueError(f"Invalid config line {line_number}: expected key=value")

    key, value = stripped.split("=", 1)
    key = key.strip().lower().replace("-", "_")
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value.startswith(("'", '"')):
        value = value[1:-1]
    if not key:
        raise ValueError(f"Invalid config line {line_number}: empty key")
    return key, value


def load_config_dict(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise FileNotFoundError(
            f"Missing Gmail config: {path}. Create it with sender= and app_password=."
        )

    config: dict[str, str] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        parsed = parse_config_line(line, line_number)
        if parsed:
            key, value = parsed
            config[key] = value

    if os.name == "posix":
        mode = path.stat().st_mode & 0o777
        if mode & 0o077:
            print(f"warning: {path} should be private; run chmod 600 {path}", file=sys.stderr)
    return config


def first_config_value(config: dict[str, str], keys: Iterable[str]) -> str:
    for key in keys:
        value = config.get(key)
        if value:
            return value
    return ""
