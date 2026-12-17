"""Message texts (HTML parse mode). Everything that comes from a router or a config is escaped."""

from __future__ import annotations

import html
from typing import Optional, Sequence

from .config import Device
from .routeros import DeviceError, Snapshot

LIMIT = 3800  # Telegram allows 4096 characters per message


def human_bytes(value: Optional[int]) -> str:
    if value is None:
        return "н/д"
    size = float(value)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if size < 1024 or unit == "ТБ":
            return f"{size:.0f} {unit}" if unit == "Б" else f"{size:.1f} {unit}"
        size /= 1024
    return str(value)  # unreachable, keeps type checkers calm


def _e(value: object) -> str:
    return html.escape(str(value))


def _memory(snap: Snapshot) -> str:
    r = snap.resource
    if r.total_memory is None or r.free_memory is None:
        return "н/д"
    used = r.total_memory - r.free_memory
    return f"{human_bytes(used)} из {human_bytes(r.total_memory)} ({r.used_memory_percent}%)"


def _cpu(snap: Snapshot) -> str:
    return f"{snap.resource.cpu_load}%" if snap.resource.cpu_load is not None else "н/д"


def split_message(text: str, limit: int = LIMIT) -> list[str]:
    """Cut on line boundaries; one over-long line is cut hard."""
    parts, current = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            parts.append(current)
            current = line
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


HELP = (
    "<b>MikroTik Monitoring Bot</b>\n\n"
    "/status - краткий статус всех роутеров\n"
    "/status_single <i>имя</i> - подробный статус одного роутера\n"
    "/interfaces <i>имя</i> - интерфейсы роутера\n"
    "/devices - список настроенных роутеров\n"
    "/test - проверка подключения ко всем\n"
    "/limits - ваши лимиты запросов\n"
    "/myid - ваш Telegram id\n\n"
    "Пример: <code>/status_single office</code>"
)


def format_status_all(results: Sequence[tuple[Device, "Snapshot | DeviceError"]]) -> str:
    blocks = ["<b>Статус роутеров</b>"]
    for device, outcome in results:
        if isinstance(outcome, DeviceError):
            blocks.append(f"🔴 <b>{_e(device.name)}</b>: недоступен ({_e(outcome)})")
            continue
        blocks.append(
            f"🟢 <b>{_e(device.name)}</b> ({_e(outcome.resource.board)})\n"
            f"CPU: {_cpu(outcome)}, память: {_memory(outcome)}\n"
            f"Аптайм: {_e(outcome.resource.uptime)}\n"
            f"Интерфейсы: {outcome.up_interfaces} из {len(outcome.interfaces)} работают"
        )
    return "\n\n".join(blocks)


def format_detail(device: Device, snap: Snapshot) -> str:
    up = [i.name for i in snap.interfaces if i.running]
    down = [i.name for i in snap.interfaces if not i.running and not i.disabled]
    disabled = [i.name for i in snap.interfaces if i.disabled]
    join = lambda names: _e(", ".join(names)) if names else "нет"
    r = snap.resource
    return (
        f"<b>{_e(device.name)}: подробный статус</b>\n"
        f"Модель: {_e(r.board)}\n"
        f"Версия RouterOS: {_e(r.version)}\n"
        f"Аптайм: {_e(r.uptime)}\n\n"
        f"<b>Ресурсы</b>\n"
        f"CPU: {_cpu(snap)}\n"
        f"Память: {_memory(snap)}\n\n"
        f"<b>Интерфейсы</b>\n"
        f"Работают: {join(up)}\n"
        f"Не работают: {join(down)}\n"
        f"Отключены: {join(disabled)}\n\n"
        f"<b>VPN</b>\n"
        f"IPsec: {snap.ipsec_peers} активных\n"
        f"SSTP: {snap.sstp_running} активных\n"
        f"OpenVPN: {snap.ovpn_running} активных"
    )


def format_interfaces(device: Device, snap: Snapshot) -> str:
    lines = [f"<b>{_e(device.name)}: интерфейсы</b> ({len(snap.interfaces)})", ""]
    for i in snap.interfaces:
        mark = "⚪" if i.disabled else ("🟢" if i.running else "🔴")
        suffix = " (отключён)" if i.disabled else ""
        lines.append(f"{mark} {_e(i.name)}{suffix}\n    принято {human_bytes(i.rx_bytes)}, отправлено {human_bytes(i.tx_bytes)}")
    return "\n".join(lines)


def format_devices(devices: Sequence[Device]) -> str:
    rows = [f"• {_e(d.name)} ({_e(d.host)}:{d.port}{', SSL' if d.use_ssl else ''})" for d in devices]
    return "<b>Настроенные роутеры</b>\n\n" + "\n".join(rows)


def format_test(results: Sequence[tuple[Device, "Snapshot | DeviceError"]]) -> str:
    rows = []
    for device, outcome in results:
        if isinstance(outcome, DeviceError):
            rows.append(f"🔴 {_e(device.name)}: недоступен")
        else:
            rows.append(f"🟢 {_e(device.name)}: доступен ({_e(outcome.resource.board)})")
    return "<b>Проверка подключения</b>\n\n" + "\n".join(rows)


def format_limits(used: int, limit: int, reset_in: int) -> str:
    text = f"<b>Ваши лимиты</b>\nИспользовано {used} из {limit} запросов в минуту"
    if used:
        text += f"\nОкно освободится через {reset_in} с"
    return text
