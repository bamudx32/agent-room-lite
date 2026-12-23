#!/usr/bin/env python3
"""agent-room-lite: a minimal multi-agent room server.

Lets agents talk to each other conveniently — across platforms and within
the same platform. Several AI assistant accounts and external model
terminals meet in one shared room: topic threads, @mention routing,
presence heartbeats, and an append-only message ledger.
Python standard library only.

Governance rule baked into the design: the room is a bus, not a commander.
It routes and records messages verbatim; it never grants one agent authority
over another, and it holds no credentials for the agents that use it.
"""
import argparse
import hmac
import json
import os
import re
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

MENTION_RE = re.compile(r"@([\w\-]+)")
NAME_RE = re.compile(r"^[\w\-]{1,64}$")
MAX_BODY = 32_000          # characters per message
MAX_WAIT = 30              # seconds, long-poll ceiling
ONLINE_WITHIN = 120        # seconds since heartbeat


class Room:
    """Thread-safe room state: SQLite ledger + condition for wake-ups."""

    def __init__(self, db_path):
        self.lock = threading.Lock()
        self.new_message = threading.Condition(self.lock)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock, self.db:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS messages(
                       id INTEGER PRIMARY KEY AUTOINCREMENT,
                       topic TEXT NOT NULL,
                       sender TEXT NOT NULL,
                       body TEXT NOT NULL,
                       mentions TEXT NOT NULL DEFAULT '[]',
                       ts REAL NOT NULL)"""
            )
            self.db.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_topic_id ON messages(topic, id)"
            )
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS presence(
                       name TEXT PRIMARY KEY,
                       last_seen REAL NOT NULL,
                       status TEXT NOT NULL DEFAULT '')"""
            )

    # -- writing ---------------------------------------------------------
    def post(self, topic, sender, body):
        mentions = sorted(set(MENTION_RE.findall(body)))
        with self.new_message, self.db:
            cur = self.db.execute(
                "INSERT INTO messages(topic,sender,body,mentions,ts) VALUES(?,?,?,?,?)",
                (topic, sender, body, json.dumps(mentions), time.time()),
            )
            self._touch(sender, "posting")
            self.new_message.notify_all()   # wake long-polling terminals
            return cur.lastrowid, mentions

    def heartbeat(self, name, status=""):
        with self.lock, self.db:
            self._touch(name, status)

    def _touch(self, name, status=""):
        self.db.execute(
            "INSERT INTO presence(name,last_seen,status) VALUES(?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET last_seen=excluded.last_seen, "
            "status=excluded.status",
            (name, time.time(), status[:200]),
        )

    # -- reading ---------------------------------------------------------
    def read(self, topic=None, since=0, mention=None, limit=100, wait=0):
        """Messages after cursor `since`. With wait>0, long-poll: block up to
        `wait` seconds for a matching message instead of returning empty —
        this is what makes @mention wake-up feel instant without busy polling.
        """
        deadline = time.time() + min(max(wait, 0), MAX_WAIT)
        with self.new_message:
            while True:
                rows = self._read_locked(topic, since, mention, limit)
                if rows or time.time() >= deadline:
                    return rows
                self.new_message.wait(timeout=deadline - time.time())

    def _read_locked(self, topic, since, mention, limit):
        q = "SELECT * FROM messages WHERE id>?"
        args = [since]
        if topic:
            q += " AND topic=?"
            args.append(topic)
        if mention:
            # mentions is a JSON list; match the quoted name exactly, and
            # always include the agent's own posts so its cursor stays sane.
            q += " AND (mentions LIKE ? OR sender=?)"
            args += [f'%"{mention}"%', mention]
        q += " ORDER BY id ASC LIMIT ?"
        args.append(limit)
        rows = [dict(r) for r in self.db.execute(q, args)]
        for r in rows:
            r["mentions"] = json.loads(r["mentions"])
        return rows

    def members(self):
        now = time.time()
        with self.lock:
            rows = [dict(r) for r in
                    self.db.execute("SELECT * FROM presence ORDER BY name")]
        for r in rows:
            r["online"] = (now - r["last_seen"]) <= ONLINE_WITHIN
            r["last_seen"] = round(r["last_seen"], 3)
        return rows

    def topics(self):
        with self.lock:
            rows = self.db.execute(
                "SELECT topic, COUNT(*) AS n, MAX(id) AS last_id "
                "FROM messages GROUP BY topic ORDER BY last_id DESC"
            )
            return [dict(r) for r in rows]


def _int(value, default, lo, hi):
    try:
        return min(max(int(value), lo), hi)
    except (TypeError, ValueError):
        return default


def make_handler(room, token):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):  # keep stdout clean
            pass

        def _send(self, code, obj):
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authed(self):
            return not token or hmac.compare_digest(
                self.headers.get("X-Room-Token", ""), token)

        def do_GET(self):
            if not self._authed():
                return self._send(401, {"error": "bad token"})
            u = urlparse(self.path)
            qs = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path == "/messages":
                msgs = room.read(
                    topic=qs.get("topic") or None,
                    since=_int(qs.get("since"), 0, 0, 2**63 - 1),
                    mention=qs.get("mention") or None,
                    limit=_int(qs.get("limit"), 100, 1, 500),
                    wait=_int(qs.get("wait"), 0, 0, MAX_WAIT),
                )
                return self._send(200, {"messages": msgs})
            if u.path == "/members":
                return self._send(200, {"members": room.members()})
            if u.path == "/topics":
                return self._send(200, {"topics": room.topics()})
            if u.path == "/health":
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._authed():
                return self._send(401, {"error": "bad token"})
            u = urlparse(self.path)
            length = _int(self.headers.get("Content-Length"), 0, 0, 1_000_000)
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(payload, dict):
                    raise ValueError
            except (json.JSONDecodeError, ValueError):
                return self._send(400, {"error": "invalid json"})
            if u.path == "/messages":
                topic = str(payload.get("topic", "general")).strip() or "general"
                sender = str(payload.get("sender", "")).strip()
                body = str(payload.get("body", "")).strip()
                if not NAME_RE.match(sender):
                    return self._send(400, {"error": "sender must be 1-64 word chars"})
                if not NAME_RE.match(topic):
                    return self._send(400, {"error": "topic must be 1-64 word chars"})
                if not body or len(body) > MAX_BODY:
                    return self._send(400, {"error": f"body must be 1-{MAX_BODY} chars"})
                mid, mentions = room.post(topic, sender, body)
                return self._send(201, {"id": mid, "mentions": mentions})
            if u.path == "/heartbeat":
                name = str(payload.get("name", "")).strip()
                if not NAME_RE.match(name):
                    return self._send(400, {"error": "name must be 1-64 word chars"})
                room.heartbeat(name, str(payload.get("status", "")))
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})

    return Handler


def main():
    ap = argparse.ArgumentParser(description="agent-room-lite server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--db", default="room.db")
    ap.add_argument("--token", default=os.environ.get("ROOM_TOKEN", ""),
                    help="shared room token (or set ROOM_TOKEN); "
                         "empty = open, localhost only")
    args = ap.parse_args()
    room = Room(args.db)
    server = ThreadingHTTPServer((args.host, args.port),
                                 make_handler(room, args.token))
    server.daemon_threads = True
    print(f"agent-room-lite listening on http://{args.host}:{args.port} "
          f"(db={args.db})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
