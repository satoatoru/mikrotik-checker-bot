import pytest

from mikrotik_bot.config import ConfigError, load_devices, load_settings, parse_devices

GOOD = """
[[device]]
name = "office"
host = "192.0.2.1"
username = "monitor"
password_env = "PW_OFFICE"

[[device]]
name = "branch-2"
host = "198.51.100.1"
username = "monitor"
password_env = "PW_BRANCH"
use_ssl = true
ssl_verify = false
"""
ENV = {"PW_OFFICE": "p1", "PW_BRANCH": "p2"}


def test_parses_devices_and_defaults():
    office, branch = parse_devices(GOOD, ENV)
    assert (office.port, office.use_ssl, office.ssl_verify, office.password) == (8728, False, True, "p1")
    assert (branch.port, branch.use_ssl, branch.ssl_verify) == (8729, True, False)


def test_password_never_in_repr():
    assert "p1" not in repr(parse_devices(GOOD, ENV)[0])


@pytest.mark.parametrize("change,message", [
    (lambda t: t.replace('name = "office"', 'name = "my office"'), "name must be"),
    (lambda t: t.replace('"branch-2"', '"OFFICE"'), "used twice"),
    (lambda t: t.replace('host = "192.0.2.1"\n', ''), "host is missing"),
    (lambda t: t.replace('username = "monitor"\npassword_env = "PW_OFFICE"', 'password_env = "PW_OFFICE"'), "username is missing"),
    (lambda t: t.replace('password_env = "PW_OFFICE"', ''), "password_env is missing"),
    (lambda t: t.replace('use_ssl = true', 'port = 70000'), "port must be"),
    (lambda t: "not toml [", "not valid TOML"),
    (lambda t: "", "at least one"),
])
def test_rejects_bad_files(change, message):
    with pytest.raises(SystemExit, match=message):
        parse_devices(change(GOOD), ENV)


def test_missing_env_variable_is_named():
    with pytest.raises(SystemExit, match="PW_BRANCH is not set"):
        parse_devices(GOOD, {"PW_OFFICE": "p1"})


def test_example_file_parses(tmp_path):
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "devices.example.toml"
    devices = load_devices(path, {"ROUTER_OFFICE_PASSWORD": "a", "ROUTER_BRANCH_PASSWORD": "b"})
    assert [d.name for d in devices] == ["office", "branch"]


def test_missing_devices_file(tmp_path):
    with pytest.raises(SystemExit, match="not found"):
        load_devices(tmp_path / "none.toml", {})


def test_settings():
    s = load_settings({"BOT_TOKEN": "t", "ALLOWED_USER_IDS": "1, 2 ,3", "CACHE_TTL_SECONDS": "30"})
    assert s.allowed_user_ids == {1, 2, 3} and s.cache_ttl == 30 and s.user_requests_per_minute == 8
    assert load_settings({"BOT_TOKEN": "t"}).allowed_user_ids == frozenset()  # nobody by default


@pytest.mark.parametrize("env,message", [
    ({}, "BOT_TOKEN"),
    ({"BOT_TOKEN": "t", "ALLOWED_USER_IDS": "1,x"}, "ALLOWED_USER_IDS"),
    ({"BOT_TOKEN": "t", "CACHE_TTL_SECONDS": "-1"}, "at least"),
    ({"BOT_TOKEN": "t", "USER_REQUESTS_PER_MINUTE": "0"}, "at least"),
    ({"BOT_TOKEN": "t", "CACHE_TTL_SECONDS": "abc"}, "whole number"),
])
def test_settings_errors(env, message):
    with pytest.raises(SystemExit, match=message):
        load_settings(env)
