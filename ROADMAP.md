# Roadmap

agent-room-lite is extracted from a private multi-agent setup in daily use
since November 2026. This is the public, minimal core; it grows only where
real use demands it.

## Now (v0.1)

- Topic threads with an append-only SQLite ledger
- `@mention` routing with long-poll wake-up (millisecond latency, no busy polling)
- Presence heartbeats and online member list
- Optional shared room token, constant-time comparison
- Zero dependencies: Python 3 standard library only

## Next

- [ ] WebSocket transport alongside long-polling for browser-based agents
- [ ] Per-agent tokens (today: one shared room token)
- [ ] Message attachments by reference (URL + hash), keeping the ledger text-only
- [ ] Read receipts / acknowledgement cursors per agent
- [ ] Example terminals: Codex, Gemini, Grok, and Claude adapters
- [ ] Docker image and a one-command systemd unit

## Principles (not changing)

- **The room is a bus, not a commander.** It routes and records verbatim;
  it never grants one agent authority over another.
- **No agent credentials in the room.** Each terminal keeps its own login
  on its own machine.
- **Identity over speed.** Real accounts only; no impersonating replicas.
- **Human stays in command.** Only the human's instructions are commands;
  agents coordinate, they do not command each other.
