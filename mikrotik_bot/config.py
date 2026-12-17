"""Settings from environment variables, and the router list from a TOML file."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

# Device names are typed after a command ("/status_single office"), so no spaces.
NAME_PATTERN = re.compile(r"^[\w\-]{1,32}$")


class ConfigError(SystemExit):
    """Raised for anything wrong in the configuration; ends the program with a clear message."""


@dataclass(frozen=True)
class Device:
    name: str
    host: str
    port: int
    username: str
    password: str = field(repr=False)  # never printed, not even in a traceback
    use_ssl: bool = False
    ssl_verify: bool = True


@dataclass(frozen=True)
class Settings:
    bot_token: str
    allowed_user_ids: frozenset[int]
    devices_file: Path
    notify_chat_id: Optional[str]
    cache_ttl: int
    failure_cache_ttl: int
    user_requests_per_minute: int
    log_file: Optional[Path]


def _int(env: Mapping[str, str], name: str, default: int, minimum: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}.")
    if value < minimum:
        raise ConfigError(f"{name} must be at least {minimum}.")
    return value


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    token = env.get("BOT_TOKEN", "").strip()
    if not token:
        raise ConfigError("BOT_TOKEN is not set. Copy .env.example to .env and fill it in.")

    ids = [p.strip() for p in env.get("ALLOWED_USER_IDS", "").split(",") if p.strip()]
    try:
        allowed = frozenset(int(i) for i in ids)
    except ValueError:
        raise ConfigError("ALLOWED_USER_IDS must be a comma-separated list of numeric Telegram ids.")

    log_file = env.get("LOG_FILE", "mikrotik_bot.log").strip()
    return Settings(
        bot_token=token,
        allowed_user_ids=allowed,
        devices_file=Path(env.get("DEVICES_FILE", "devices.toml")),
        notify_chat_id=env.get("NOTIFY_CHAT_ID", "").strip() or None,
        cache_ttl=_int(env, "CACHE_TTL_SECONDS", 60, 0),
        failure_cache_ttl=_int(env, "FAILURE_CACHE_TTL_SECONDS", 15, 0),
        user_requests_per_minute=_int(env, "USER_REQUESTS_PER_MINUTE", 8, 1),
        log_file=Path(log_file) if log_file else None,
    )


def parse_devices(text: str, env: Mapping[str, str] = os.environ) -> list[Device]:
    """Read the [[device]] tables. A password is never written in the file: `password_env`
    names the environment variable that holds it."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"The devices file is not valid TOML: {exc}")

    entries = data.get("device")
    if not isinstance(entries, list) or not entries:
        raise ConfigError("The devices file must contain at least one [[device]] table.")

    devices: list[Device] = []
    seen: set[str] = set()
    for number, entry in enumerate(entries, 1):
        where = f"[[device]] #{number}"
        name = str(entry.get("name", "")).strip()
        if not NAME_PATTERN.match(name):
            raise ConfigError(f"{where}: name must be 1-32 letters, digits, '_' or '-' (got {name!r}).")
        if name.lower() in seen:
            raise ConfigError(f"{where}: the name {name!r} is used twice.")
        seen.add(name.lower())

        host = str(entry.get("host", "")).strip()
        if not host:
            raise ConfigError(f"{where} ({name}): host is missing.")
        use_ssl = bool(entry.get("use_ssl", False))
        port = entry.get("port", 8729 if use_ssl else 8728)
        if not isinstance(port, int) or not 1 <= port <= 65535:
            raise ConfigError(f"{where} ({name}): port must be a number from 1 to 65535.")

        username = str(entry.get("username", "")).strip()
        if not username:
            raise ConfigError(f"{where} ({name}): username is missing.")
        variable = str(entry.get("password_env", "")).strip()
        if not variable:
            raise ConfigError(f"{where} ({name}): password_env is missing (the name of the environment "
                              "variable that holds the password).")
        password = env.get(variable, "")
        if not password:
            raise ConfigError(f"{where} ({name}): the environment variable {variable} is not set.")

        devices.append(Device(name, host, port, username, password, use_ssl,
                              bool(entry.get("ssl_verify", True))))
    return devices


def load_devices(path: Path, env: Mapping[str, str] = os.environ) -> list[Device]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigError(f"{path} not found. Copy devices.example.toml to {path.name} and edit it.")
    return parse_devices(text, env)
