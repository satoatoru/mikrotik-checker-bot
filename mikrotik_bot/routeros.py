"""Reading a router through the RouterOS API (blocking; the service runs it in a thread)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .config import Device

log = logging.getLogger(__name__)


class DeviceError(Exception):
    """The router could not be read. The text is safe to show to a chat user."""


@dataclass(frozen=True)
class Resource:
    board: str
    version: str
    uptime: str
    cpu_load: Optional[int]
    free_memory: Optional[int]   # bytes
    total_memory: Optional[int]  # bytes

    @property
    def used_memory_percent(self) -> Optional[int]:
        if self.free_memory is None or not self.total_memory:
            return None
        return round((self.total_memory - self.free_memory) / self.total_memory * 100)


@dataclass(frozen=True)
class Interface:
    name: str
    running: bool
    disabled: bool
    rx_bytes: Optional[int]
    tx_bytes: Optional[int]


@dataclass(frozen=True)
class Snapshot:
    device: str
    taken_at: float  # time.time()
    resource: Resource
    interfaces: tuple[Interface, ...]
    ipsec_peers: int
    sstp_running: int
    ovpn_running: int

    @property
    def up_interfaces(self) -> int:
        return sum(1 for i in self.interfaces if i.running)


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _flag(value: Any) -> bool:
    # RouterOS answers with the strings 'true' / 'false'
    return str(value).lower() == "true"


def parse_resource(row: dict) -> Resource:
    return Resource(
        board=str(row.get("board-name", "unknown")),
        version=str(row.get("version", "unknown")),
        uptime=str(row.get("uptime", "unknown")),
        cpu_load=_int(row.get("cpu-load")),
        free_memory=_int(row.get("free-memory")),
        total_memory=_int(row.get("total-memory")),
    )


def parse_interfaces(rows: list[dict]) -> tuple[Interface, ...]:
    return tuple(
        Interface(
            name=str(row.get("name", "?")),
            running=_flag(row.get("running")),
            disabled=_flag(row.get("disabled")),
            rx_bytes=_int(row.get("rx-byte")),
            tx_bytes=_int(row.get("tx-byte")),
        )
        for row in rows
    )


def _optional(api: Any, path: str) -> list[dict]:
    """A resource that may not exist, e.g. the ipsec package is not installed."""
    try:
        return list(api.get_resource(path).get())
    except Exception as exc:
        log.debug("Optional resource %s unavailable: %s", path, type(exc).__name__)
        return []


def default_pool_factory(device: Device) -> Any:
    from routeros_api import RouterOsApiPool

    return RouterOsApiPool(
        device.host, username=device.username, password=device.password, port=device.port,
        use_ssl=device.use_ssl, ssl_verify=device.ssl_verify,
        plaintext_login=True,  # required by RouterOS 6.43 and newer
    )


def fetch_snapshot(device: Device, pool_factory: Callable[[Device], Any] = default_pool_factory) -> Snapshot:
    """Connect, read everything the bot shows, disconnect. Raises DeviceError."""
    pool = None
    try:
        pool = pool_factory(device)
        api = pool.get_api()
        resource_rows = api.get_resource("/system/resource").get()
        if not resource_rows:
            raise DeviceError("Роутер не вернул данные о системе")
        resource = parse_resource(resource_rows[0])
        interfaces = parse_interfaces(api.get_resource("/interface").get())
        return Snapshot(
            device=device.name,
            taken_at=time.time(),
            resource=resource,
            interfaces=interfaces,
            ipsec_peers=len(_optional(api, "/ip/ipsec/active-peers")),
            sstp_running=sum(_flag(r.get("running")) for r in _optional(api, "/interface/sstp-client")),
            ovpn_running=sum(_flag(r.get("running")) for r in _optional(api, "/interface/ovpn-client")),
        )
    except DeviceError:
        raise
    except Exception as exc:
        # The details (address, library message) go to the log, not to the chat.
        log.error("Cannot read %s: %s: %s", device.name, type(exc).__name__, exc)
        raise DeviceError("Не удалось подключиться к роутеру или прочитать данные") from exc
    finally:
        if pool is not None:
            try:
                pool.disconnect()
            except Exception:
                pass  # closing an already-broken connection
