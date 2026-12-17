"""Commands go through the real aiogram dispatcher; only Telegram itself and the routers are fake."""

import asyncio
from datetime import datetime

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.types import Chat, Message, Update, User

from mikrotik_bot.handlers import build_router
from mikrotik_bot.ratelimit import UserRateLimiter
from mikrotik_bot.routeros import DeviceError
from mikrotik_bot.service import DeviceService
from tests.conftest import make_snapshot

ALLOWED, STRANGER = 100, 999


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent = []

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        self.sent.append(method)
        return Message(message_id=len(self.sent), date=datetime.now(),
                       chat=Chat(id=int(method.chat_id), type="private"), text=method.text)

    async def stream_content(self, *a, **k):
        yield b""


class World:
    def __init__(self, devices, fail=(), limit=100):
        self.fetched = []

        def fetch(device):
            self.fetched.append(device.name)
            if device.name in fail:
                raise DeviceError("Не удалось подключиться к роутеру или прочитать данные")
            return make_snapshot(device.name)

        self.session = FakeSession()
        self.bot = Bot("123456:TEST", session=self.session,
                       default=DefaultBotProperties(parse_mode=ParseMode.HTML))
        self.dp = Dispatcher()
        self.service = DeviceService(devices, 60, 15, fetch)
        self.dp.include_router(build_router(self.service, UserRateLimiter(limit), frozenset({ALLOWED})))
        self._n = 0

    def say(self, text, user_id=ALLOWED, chat_type="private"):
        self._n += 1
        before = len(self.session.sent)
        message = Message(message_id=self._n, date=datetime.now(), text=text,
                          chat=Chat(id=user_id, type=chat_type),
                          from_user=User(id=user_id, is_bot=False, first_name="U"))
        asyncio.run(self.dp.feed_update(self.bot, Update(update_id=self._n, message=message)))
        return [m.text for m in self.session.sent[before:]]


@pytest.fixture
def world(office, branch):
    return World([office, branch])


def test_status_lists_every_device(world):
    (reply,) = world.say("/status")
    assert "office" in reply and "branch" in reply and "RB4011" in reply and "CPU: 12%" in reply


def test_status_marks_a_down_device_without_hiding_the_rest(office, branch):
    (reply,) = World([office, branch], fail={"branch"}).say("/status")
    assert "🟢 <b>office</b>" in reply and "🔴 <b>branch</b>: недоступен" in reply


def test_status_single_case_insensitive_and_detail(world):
    (reply,) = world.say("/status_single OFFICE")
    assert "office: подробный статус" in reply and "Версия RouterOS: 7.14.1" in reply


def test_interfaces_escapes_names(world):
    (reply,) = world.say("/interfaces office")
    assert "wan_0*" in reply and "ether1" in reply and "(отключён)" in reply


def test_missing_and_unknown_device_argument(world):
    assert "Укажите роутер" in world.say("/status_single")[0]
    assert "не найден" in world.say("/interfaces nowhere")[0]


def test_devices_and_help(world):
    assert "192.0.2.1:8728" in world.say("/devices")[0] and "SSL" in world.say("/devices")[0]
    assert "/status_single" in world.say("/help")[0] and "/status_single" in world.say("/start")[0]


def test_test_command(world):
    assert "доступен (RB4011)" in world.say("/test")[0]


def test_stranger_gets_nothing_but_their_id(world):
    reply = world.say("/status", user_id=STRANGER)
    assert reply == [f"Нет доступа. Ваш id: <code>{STRANGER}</code>"]
    assert world.fetched == []                       # no router was touched


def test_stranger_in_a_group_is_ignored(world):
    assert world.say("/status", user_id=STRANGER, chat_type="supergroup") == []


def test_myid_works_for_anyone(world):
    assert world.say("/myid", user_id=STRANGER) == [f"Ваш id: <code>{STRANGER}</code>"]


def test_command_with_bot_name_suffix_is_guarded_too(world):
    assert "Нет доступа" in world.say("/status@some_bot", user_id=STRANGER)[0]


def test_rate_limit_and_limits_command(office):
    world = World([office], limit=2)
    world.say("/devices")
    world.say("/devices")
    assert "Слишком много запросов" in world.say("/devices")[0]
    assert "Использовано 2 из 2" in world.say("/limits")[0]  # /limits is not counted, still answers


def test_repeated_commands_use_the_cache(world):
    world.say("/status")
    world.say("/status_single office")
    world.say("/interfaces branch")
    assert sorted(world.fetched) == ["branch", "office"]     # one fetch per router for all three
