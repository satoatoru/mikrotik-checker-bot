import pytest

from mikrotik_bot.routeros import (DeviceError, fetch_snapshot, parse_interfaces, parse_resource)


class FakeResource:
    def __init__(self, rows):
        self.rows = rows

    def get(self):
        if isinstance(self.rows, Exception):
            raise self.rows
        return self.rows


class FakeApi:
    def __init__(self, tables):
        self.tables = tables

    def get_resource(self, path):
        return FakeResource(self.tables.get(path, RuntimeError("no such command prefix")))


class FakePool:
    def __init__(self, tables=None, connect_error=None):
        self.tables, self.connect_error, self.disconnected = tables or {}, connect_error, False

    def get_api(self):
        if self.connect_error:
            raise self.connect_error
        return FakeApi(self.tables)

    def disconnect(self):
        self.disconnected = True


RESOURCE = [{"board-name": "RB4011", "version": "7.14", "uptime": "1d", "cpu-load": "7",
             "free-memory": "524288000", "total-memory": "1073741824"}]
IFACES = [{"name": "ether1", "running": "true", "disabled": "false", "rx-byte": "1000", "tx-byte": "2000"},
          {"name": "ether2", "running": "false", "disabled": "true"}]


def test_parse_resource_and_memory():
    r = parse_resource(RESOURCE[0])
    assert (r.board, r.cpu_load, r.used_memory_percent) == ("RB4011", 7, 51)
    odd = parse_resource({"cpu-load": "n/a"})
    assert odd.cpu_load is None and odd.used_memory_percent is None and odd.board == "unknown"


def test_parse_interfaces_reads_string_booleans():
    up, off = parse_interfaces(IFACES)
    assert up.running and not up.disabled and up.rx_bytes == 1000
    assert not off.running and off.disabled and off.rx_bytes is None


def test_fetch_snapshot_and_disconnects(office):
    pool = FakePool({
        "/system/resource": RESOURCE, "/interface": IFACES,
        "/ip/ipsec/active-peers": [{}, {}],
        "/interface/sstp-client": [{"running": "true"}, {"running": "false"}],
        "/interface/ovpn-client": [],
    })
    snap = fetch_snapshot(office, lambda _d: pool)
    assert snap.device == "office" and snap.up_interfaces == 1
    assert (snap.ipsec_peers, snap.sstp_running, snap.ovpn_running) == (2, 1, 0)
    assert pool.disconnected


def test_optional_vpn_resources_may_be_missing(office):
    snap = fetch_snapshot(office, lambda _d: FakePool({"/system/resource": RESOURCE, "/interface": IFACES}))
    assert (snap.ipsec_peers, snap.sstp_running, snap.ovpn_running) == (0, 0, 0)


def test_connection_failure_is_a_safe_error_and_hides_details(office):
    pool = FakePool(connect_error=OSError("connect to 192.0.2.1:8728 refused, password=secret-1"))
    with pytest.raises(DeviceError) as caught:
        fetch_snapshot(office, lambda _d: pool)
    assert "192.0.2.1" not in str(caught.value) and "secret-1" not in str(caught.value)
    assert pool.disconnected


def test_empty_resource_reply(office):
    with pytest.raises(DeviceError):
        fetch_snapshot(office, lambda _d: FakePool({"/system/resource": [], "/interface": []}))


def test_pool_creation_failure(office):
    def boom(_d):
        raise OSError("no route")

    with pytest.raises(DeviceError):
        fetch_snapshot(office, boom)
