"""Telegram commands (aiogram 3)."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, Router
from aiogram.filters import Command
from aiogram.types import Message

from . import formatting as fmt
from .ratelimit import UserRateLimiter
from .routeros import DeviceError
from .service import DeviceService

log = logging.getLogger(__name__)

OPEN_COMMANDS = {"/myid"}        # work for anyone, so a new user can learn their id
UNMETERED_COMMANDS = {"/limits"}  # allowed users only, but do not use up the limit


def command_of(message: Message) -> str:
    first = (message.text or "").split(maxsplit=1)[0] if message.text else ""
    return first.split("@", 1)[0].lower()


class Guard(BaseMiddleware):
    """Access list first, then the per-user request limit."""

    def __init__(self, allowed: frozenset[int], limiter: UserRateLimiter) -> None:
        self.allowed = allowed
        self.limiter = limiter

    async def __call__(self, handler: Callable[[Message, dict], Awaitable[Any]], event: Message, data: dict) -> Any:
        command = command_of(event)
        user = event.from_user
        if command in OPEN_COMMANDS:
            return await handler(event, data)
        if user is None or user.id not in self.allowed:
            # In a group stay silent: answering every stranger would be spam.
            if event.chat.type == "private":
                await event.answer(f"Нет доступа. Ваш id: <code>{user.id if user else '?'}</code>")
            log.warning("Refused %s from user %s", command, user.id if user else None)
            return None
        if command not in UNMETERED_COMMANDS and not self.limiter.allow(user.id):
            used, limit, reset = self.limiter.usage(user.id)
            await event.answer(f"Слишком много запросов ({used}/{limit}). Попробуйте через {reset} с.")
            return None
        return await handler(event, data)


async def reply(message: Message, text: str) -> None:
    for part in fmt.split_message(text):
        await message.answer(part)


def build_router(service: DeviceService, limiter: UserRateLimiter, allowed: frozenset[int]) -> Router:
    router = Router()
    router.message.outer_middleware(Guard(allowed, limiter))

    async def pick_device(message: Message, example: str):
        """The device named after the command, or None after telling the user what is wrong."""
        parts = (message.text or "").split()
        if len(parts) < 2:
            names = "\n".join(f"• {fmt._e(d.name)}" for d in service.devices)
            await message.answer(f"Укажите роутер:\n{names}\n\nПример: <code>{example}</code>")
            return None
        device = service.find(parts[1])
        if device is None:
            await message.answer(f"Роутер {fmt._e(parts[1])} не найден. Список: /devices")
        return device

    @router.message(Command("start", "help"))
    async def help_(message: Message) -> None:
        await message.answer(fmt.HELP)

    @router.message(Command("myid"))
    async def myid(message: Message) -> None:
        await message.answer(f"Ваш id: <code>{message.from_user.id}</code>")

    @router.message(Command("limits"))
    async def limits(message: Message) -> None:
        used, limit, reset = limiter.usage(message.from_user.id)
        await message.answer(fmt.format_limits(used, limit, reset))

    @router.message(Command("devices"))
    async def devices(message: Message) -> None:
        await message.answer(fmt.format_devices(service.devices))

    @router.message(Command("status"))
    async def status(message: Message) -> None:
        await reply(message, fmt.format_status_all(await service.get_all()))

    @router.message(Command("test"))
    async def test(message: Message) -> None:
        await reply(message, fmt.format_test(await service.get_all()))

    @router.message(Command("status_single"))
    async def status_single(message: Message) -> None:
        device = await pick_device(message, "/status_single office")
        if device is None:
            return
        try:
            snapshot = await service.get(device)
        except DeviceError as exc:
            await message.answer(f"🔴 {fmt._e(device.name)}: {fmt._e(exc)}")
            return
        await reply(message, fmt.format_detail(device, snapshot))

    @router.message(Command("interfaces"))
    async def interfaces(message: Message) -> None:
        device = await pick_device(message, "/interfaces office")
        if device is None:
            return
        try:
            snapshot = await service.get(device)
        except DeviceError as exc:
            await message.answer(f"🔴 {fmt._e(device.name)}: {fmt._e(exc)}")
            return
        await reply(message, fmt.format_interfaces(device, snapshot))

    return router
