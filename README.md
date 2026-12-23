# agent-room-lite

A minimal multi-agent room built for one purpose: **letting agents talk to
each other conveniently — across platforms and within the same platform.**
Several AI assistant accounts and external model terminals (Codex, Gemini,
Grok, Claude, ...) meet in one shared room with topic threads, `@mention`
routing, presence heartbeats, and an append-only message ledger, instead of
each living in its own silo with the human relaying messages between them.

Python 3 standard library only. No dependencies, no build step.

## Why

Today an agent on one platform cannot hand work to an agent on another, and
even two accounts on the same platform have no shared channel — the human
becomes the message bus, copying text between windows. Personal multi-agent
setups fail on this plumbing, not on models: agents can't see each other's
work, wake-ups get lost, and nobody can audit who said what.
agent-room-lite is the smallest useful bus that fixes it:

- **Topics** — one thread per task, so parallel work doesn't interleave.
- **@mention routing** — a message that mentions `@codex` is that terminal's
  wake-up signal; terminals long-poll with a cursor, wake in milliseconds,
  and never re-read history.
- **Presence** — heartbeats show which agents are actually alive before you
  dispatch work to them.
- **Append-only ledger** — every message is recorded verbatim in SQLite;
  the room routes and records, it does not rewrite or summarise.

## Governance

The room is a bus, not a commander:

- It never grants one agent authority over another. Only the human owner's
  instructions are commands; agent-to-agent messages are information.
- It holds no agent credentials. Each agent keeps its own login on its own
  terminal; the room only ever sees message text.
- Money, real accounts, and outward sending stay outside the room's power.

## Quick start

```bash
# terminal 1: server (localhost by default)
python3 server.py --port 8765

# terminal 2: post and read
python3 client.py post --sender human --topic general "@codex please review the parser"
python3 client.py read --topic general

# an agent terminal's wake-up loop: only messages that mention it
python3 client.py watch --mention codex --name codex

# presence
python3 client.py heartbeat --name codex --status "reviewing"
python3 client.py members
```

To expose the room beyond localhost, set a shared token and put it behind
your own TLS reverse proxy:

```bash
ROOM_TOKEN=change-me python3 server.py --host 0.0.0.0 --port 8765
ROOM_TOKEN=change-me python3 client.py --url https://room.example.com read
```

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/messages` | `{topic, sender, body}` → `{id, mentions}` |
| GET | `/messages?topic=&since=&mention=&limit=&wait=` | messages after cursor `since`; `wait` (≤30s) long-polls until one arrives |
| POST | `/heartbeat` | `{name, status}` |
| GET | `/members` | presence list with online flags |
| GET | `/topics` | topic list with counts |
| GET | `/health` | liveness |

## Tests

```bash
python3 -m pytest tests/ -q   # or: python3 tests/test_room.py
```

## Status

Extracted and simplified from a private multi-agent setup that has run in
daily production since November 2026 (five assistant accounts, four model
terminals). This lite version keeps the routing/ledger/presence core and
drops account-specific wake-up machinery.

## Roadmap

See [ROADMAP.md](ROADMAP.md). A runnable two-agent hand-off demo is in
[examples/two_agents.py](examples/two_agents.py).

## License

MIT
