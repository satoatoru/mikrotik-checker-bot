# MikroTik Monitoring Bot

A Telegram bot that shows the state of your MikroTik routers on request: CPU, memory, uptime,
interfaces with traffic counters, and active VPN tunnels (IPsec, SSTP, OpenVPN). It reads the
routers through the RouterOS API.

## Features

- `/status` for every router at once, `/status_single <name>` and `/interfaces <name>` for one
- `/devices`, `/test` (is every router reachable), `/limits`, `/myid`
- **Access list:** only Telegram ids in `ALLOWED_USER_IDS` can use the bot; everyone else gets
  nothing but their own id. In a group, strangers are ignored silently.
- **Cache:** a snapshot of a router is reused for `CACHE_TTL_SECONDS`, and a failed router is not
  retried for `FAILURE_CACHE_TTL_SECONDS`. Ten people asking at once cost one API request.
- **Per-user rate limit** (sliding window, per minute)
- The RouterOS client is blocking, so it runs in worker threads and the bot stays responsive while
  a slow router answers
- A router that is down shows up as down in `/status`; the others are still listed
- Router addresses and library error text stay in the log and never reach the chat

## Install

Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # token, your Telegram id, router passwords
cp devices.example.toml devices.toml                   # your routers
python -m mikrotik_bot
```

1. Create a bot with [@BotFather](https://t.me/BotFather), put the token in `.env`.
2. Start the bot and send `/myid`. Put the number in `ALLOWED_USER_IDS`, restart.
3. Describe each router in `devices.toml`. Its password is **not** written there: `password_env`
   names the variable in `.env` that holds it.

```toml
[[device]]
name = "office"
host = "192.0.2.1"
username = "monitor"
password_env = "ROUTER_OFFICE_PASSWORD"
```

## Preparing the router

Give the bot its own read-only account instead of an administrator, and let only the machine that
runs the bot reach the API. In the RouterOS terminal (check the syntax against your version):

```
/user group add name=monitoring policy=read,api
/user add name=monitor group=monitoring password="<a long random password>" address=<bot-host>/32
/ip service set api address=<bot-host>/32
```

The plain API (port 8728) sends the password without encryption. Over anything but a trusted
network use `api-ssl` (port 8729, `use_ssl = true` in `devices.toml`) or put the bot behind a VPN,
and never leave the API port open to the internet.

## Layout

```
mikrotik_bot/
  config.py      settings, devices.toml
  routeros.py    RouterOS API client, parsing into plain data classes
  service.py     cache, per-router lock, threads
  ratelimit.py   per-user limit
  formatting.py  message texts (HTML, everything escaped)
  handlers.py    aiogram commands and the access/rate-limit middleware
tests/           pytest suite; the dispatcher tests drive real aiogram handlers with a fake
                 Telegram session and fake routers, so no network or router is needed
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```
