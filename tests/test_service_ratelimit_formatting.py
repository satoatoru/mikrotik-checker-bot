import asyncio

import pytest

from mikrotik_bot import formatting as fmt
from mikrotik_bot.ratelimit import UserRateLimiter
from mikrotik_bot.routeros import DeviceError
from mikrotik_bot.service import DeviceService
from tests.conftest import make_snapshot


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Counter:
    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    def __call__(self, device):
        self.calls.append(device.name)
        if device.name in self.fail:
            raise DeviceError("не удалось")
        return make_snapshot(device.name)


def run(coro):
    return asyncio.run(coro)


def test_cache_hit_expiry(office):
    clock, fetch = Clock(), Counter()
    service = DeviceService([office], 60, 15, fetch, clock)

    async def scenario():
        await service.get(office)
        clock.now += 59
        await service.get(office)
        assert fetch.calls == ["office"]
        clock.now += 2
        await service.get(office)

    run(scenario())
    assert fetch.calls == ["office", "office"]


def test_simultaneous_requests_cost_one_fetch(office):
    fetch = Counter()
    service = DeviceService([office], 60, 15, fetch, Clock())

    async def scenario():
        await asyncio.gather(*(service.get(office) for _ in range(10)))

    run(scenario())
    assert fetch.calls == ["office"]


def test_failure_is_cached_briefly(office):
    clock, fetch = Clock(), Counter(fail={"office"})
    service = DeviceService([office], 60, 15, fetch, clock)

    async def attempt():
        with pytest.raises(DeviceError):
            await service.get(office)

    async def scenario():
        await attempt()
        clock.now += 10
        await attempt()      # still inside the failure window: no new connection
        assert fetch.calls == ["office"]
        clock.now += 6
        await attempt()

    run(scenario())
    assert fetch.calls == ["office", "office"]


def test_get_all_isolates_failures(office, branch):
    service = DeviceService([office, branch], 60, 15, Counter(fail={"branch"}), Clock())
    results = dict((d.name, o) for d, o in run(service.get_all()))
    assert results["office"].device == "office" and isinstance(results["branch"], DeviceError)


def test_find_is_case_insensitive(office):
    service = DeviceService([office], 60, 15, Counter(), Clock())
    assert service.find(" OFFICE ") is office and service.find("nope") is None


def test_rate_limiter_window():
    clock = Clock()
    limiter = UserRateLimiter(3, clock)
    assert [limiter.allow(1) for _ in range(4)] == [True, True, True, False]
    assert limiter.allow(2)                      # another user is unaffected
    used, limit, reset = limiter.usage(1)
    assert (used, limit) == (3, 3) and 59 <= reset <= 61
    clock.now += 60
    assert limiter.allow(1) and limiter.usage(1)[0] == 1


def test_human_bytes():
    assert [fmt.human_bytes(v) for v in (None, 0, 1023, 1024, 1536, 5 * 1024**3)] == [
        "н/д", "0 Б", "1023 Б", "1.0 КБ", "1.5 КБ", "5.0 ГБ"]


def test_html_is_escaped_everywhere(office):
    snap = make_snapshot()
    text = fmt.format_detail(office, snap) + fmt.format_interfaces(office, snap)
    assert "wan_0*" in text and "<" not in text.replace("<b>", "").replace("</b>", "")
    evil = type(office)("x", "h<b>", 1, "u", "p")
    assert "h&lt;b&gt;" in fmt.format_devices([evil])
    assert "&lt;script&gt;" in fmt.format_status_all([(office, DeviceError("<script>"))])


def test_detail_sections(office):
    text = fmt.format_detail(office, make_snapshot())
    assert "Работают: ether1, ether2" in text and "Не работают: wan_0*" in text.replace("&amp;", "&")
    assert "Отключены: spare0" in text and "IPsec: 2 активных" in text and "(" in text.split("Память:")[1]


def test_split_message():
    text = "\n".join(f"строка {i:04d} " + "x" * 80 for i in range(200))
    parts = fmt.split_message(text, 1000)
    assert all(len(p) <= 1000 for p in parts) and "\n".join(parts) == text
