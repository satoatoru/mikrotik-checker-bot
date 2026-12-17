"""Reading routers with a cache, so that a busy chat does not hammer the API."""

from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable, Sequence, Union

from .config import Device
from .routeros import DeviceError, Snapshot, fetch_snapshot

Fetcher = Callable[[Device], Snapshot]
Outcome = Union[Snapshot, DeviceError]


class DeviceService:
    def __init__(self, devices: Sequence[Device], cache_ttl: int, failure_cache_ttl: int,
                 fetch: Fetcher = fetch_snapshot, clock: Callable[[], float] = time.monotonic) -> None:
        self.devices = list(devices)
        self._by_name = {d.name.lower(): d for d in self.devices}
        self._cache_ttl = cache_ttl
        self._failure_ttl = failure_cache_ttl
        self._fetch = fetch
        self._clock = clock
        self._cache: dict[str, tuple[float, Outcome]] = {}
        self._locks = {d.name: asyncio.Lock() for d in self.devices}

    def find(self, name: str) -> Device | None:
        return self._by_name.get(name.strip().lower())

    async def get(self, device: Device) -> Snapshot:
        """The snapshot of one device. Raises DeviceError.

        Calls for the same device are serialised, so ten users asking at once cost one request.
        A failure is remembered for a short time too: an unreachable router would otherwise make
        every command wait for a connection timeout.
        """
        async with self._locks[device.name]:
            cached = self._cache.get(device.name)
            if cached:
                stored_at, outcome = cached
                ttl = self._cache_ttl if isinstance(outcome, Snapshot) else self._failure_ttl
                if self._clock() - stored_at < ttl:
                    if isinstance(outcome, DeviceError):
                        raise outcome
                    return outcome
            try:
                # The RouterOS client is blocking: run it in a thread so the bot stays responsive.
                outcome = await asyncio.to_thread(self._fetch, device)
            except DeviceError as exc:
                self._cache[device.name] = (self._clock(), exc)
                raise
            self._cache[device.name] = (self._clock(), outcome)
            return outcome

    async def get_all(self) -> list[tuple[Device, Outcome]]:
        """Every device; one that fails does not hide the others."""
        async def one(device: Device) -> tuple[Device, Outcome]:
            try:
                return device, await self.get(device)
            except DeviceError as exc:
                return device, exc

        return list(await asyncio.gather(*(one(d) for d in self.devices)))
