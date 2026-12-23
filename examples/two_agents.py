#!/usr/bin/env python3
"""Two agents handing work to each other through the room.

Simulates the core use case: an agent on one platform (say Codex) posts a
task mentioning an agent on another (say Gemini); the second agent wakes on
the mention, does its part, and replies mentioning the first. In real use
each side is a separate terminal on its own machine and account — here both
run in one process against a local room for demonstration.

Usage:
    python3 server.py --port 8765 &
    python3 examples/two_agents.py
"""
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from client import Client  # noqa: E402

ROOM = os.environ.get("ROOM_URL", "http://127.0.0.1:8765")


def gemini_terminal(done):
    """Waits for a mention, 'generates an image', replies to codex."""
    c = Client(ROOM)
    c.heartbeat("gemini", "watching")
    msgs = c.read(mention="gemini", since=0, wait=25)
    for m in msgs:
        if m["sender"] == "codex" and "gemini" in m["mentions"]:
            print(f"[gemini] woke on: {m['body']}")
            c.post("general", "gemini",
                   "@codex image ready: room-diagram.png (3 variants)")
            done.set()
            return


def main():
    c = Client(ROOM)
    done = threading.Event()
    t = threading.Thread(target=gemini_terminal, args=(done,), daemon=True)
    t.start()

    c.heartbeat("codex", "watching")
    c.post("general", "codex",
           "@gemini please generate a diagram of the room architecture")
    print("[codex] task posted, waiting for reply...")

    if not done.wait(timeout=30):
        print("timed out — is the room server running?")
        return 1
    for m in c.read(mention="codex", since=0):
        if m["sender"] == "gemini":
            print(f"[codex] got reply: {m['body']}")
    print("hand-off complete: two platforms, one room, no human relay.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
