#!/usr/bin/env python3
"""agent-room-lite client: post, read, watch, heartbeat, members.

An agent terminal runs `watch --mention <its-name>`: the server long-polls,
so a message that @mentions the agent wakes it within milliseconds instead
of on the next polling tick. The client holds no credentials beyond the
optional shared room token.
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request


class Client:
    def __init__(self, base, token=""):
        self.base = base.rstrip("/")
        self.token = token

    def _call(self, method, path, payload=None, timeout=15):
        req = urllib.request.Request(self.base + path, method=method)
        if self.token:
            req.add_header("X-Room-Token", self.token)
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, data=data, timeout=timeout) as resp:
            return json.loads(resp.read().decode())

    def post(self, topic, sender, body):
        return self._call("POST", "/messages",
                          {"topic": topic, "sender": sender, "body": body})

    def read(self, topic=None, since=0, mention=None, limit=100, wait=0):
        q = f"?since={since}&limit={limit}&wait={wait}"
        if topic:
            q += f"&topic={topic}"
        if mention:
            q += f"&mention={mention}"
        return self._call("GET", "/messages" + q,
                          timeout=wait + 15)["messages"]

    def heartbeat(self, name, status=""):
        return self._call("POST", "/heartbeat",
                          {"name": name, "status": status})

    def members(self):
        return self._call("GET", "/members")["members"]


def fmt(m):
    return f"#{m['id']} [{m['topic']}] {m['sender']}: {m['body']}"


def watch(client, topic, mention, name=None, once=False):
    """Wake-up loop: long-poll for mentions, heartbeat while waiting,
    back off and retry if the room is briefly unreachable."""
    since = 0
    if not once:
        # Start from the current tail so a restarted terminal is not flooded
        # with history it already handled.
        tail = client.read(topic=topic, mention=mention, limit=500)
        if tail:
            since = tail[-1]["id"]
    backoff = 1.0
    while True:
        try:
            if name:
                client.heartbeat(name, "watching")
            msgs = client.read(topic=topic, since=since, mention=mention,
                               wait=0 if once else 25)
            backoff = 1.0
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if once:
                raise
            time.sleep(backoff)
            backoff = min(backoff * 2, 30.0)
            continue
        for m in msgs:
            print(fmt(m), flush=True)
            since = max(since, m["id"])
        if once:
            return


def main():
    ap = argparse.ArgumentParser(description="agent-room-lite client")
    ap.add_argument("--url",
                    default=os.environ.get("ROOM_URL", "http://127.0.0.1:8765"))
    ap.add_argument("--token", default=os.environ.get("ROOM_TOKEN", ""))
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("post")
    p.add_argument("--topic", default="general")
    p.add_argument("--sender", required=True)
    p.add_argument("body")

    p = sub.add_parser("read")
    p.add_argument("--topic")
    p.add_argument("--since", type=int, default=0)
    p.add_argument("--mention")

    p = sub.add_parser("watch", help="long-poll wake-up loop for an agent")
    p.add_argument("--topic")
    p.add_argument("--mention", help="only wake for messages mentioning this name")
    p.add_argument("--name", help="heartbeat under this name while watching")
    p.add_argument("--once", action="store_true",
                   help="single long-poll round, then exit")

    p = sub.add_parser("heartbeat")
    p.add_argument("--name", required=True)
    p.add_argument("--status", default="")

    sub.add_parser("members")

    args = ap.parse_args()
    c = Client(args.url, args.token)

    if args.cmd == "post":
        print(json.dumps(c.post(args.topic, args.sender, args.body),
                         ensure_ascii=False))
    elif args.cmd == "read":
        for m in c.read(args.topic, args.since, args.mention):
            print(fmt(m))
    elif args.cmd == "watch":
        watch(c, args.topic, args.mention, args.name, args.once)
    elif args.cmd == "heartbeat":
        print(json.dumps(c.heartbeat(args.name, args.status)))
    elif args.cmd == "members":
        for m in c.members():
            print(f"{m['name']}: {'online' if m['online'] else 'offline'} "
                  f"{m['status']}")


if __name__ == "__main__":
    main()
