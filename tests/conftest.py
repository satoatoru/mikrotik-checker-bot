import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from mikrotik_bot.config import Device
from mikrotik_bot.routeros import Interface, Resource, Snapshot


@pytest.fixture
def office():
    return Device("office", "192.0.2.1", 8728, "monitor", "secret-1")


@pytest.fixture
def branch():
    return Device("branch", "198.51.100.1", 8729, "monitor", "secret-2", use_ssl=True)


def make_snapshot(name="office", cpu=12, up=2, down=1, disabled=1):
    ifaces = [Interface(f"ether{i}", True, False, 1_500_000 * i, 2_048) for i in range(1, up + 1)]
    ifaces += [Interface(f"wan_{i}*", False, False, 0, 0) for i in range(down)]       # name needs escaping
    ifaces += [Interface(f"spare{i}", False, True, None, None) for i in range(disabled)]
    return Snapshot(
        device=name, taken_at=0.0,
        resource=Resource("RB4011", "7.14.1", "1w2d3h", cpu, 200 * 1024 * 1024, 1024 * 1024 * 1024),
        interfaces=tuple(ifaces), ipsec_peers=2, sstp_running=1, ovpn_running=0,
    )
