import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from http.server import ThreadingHTTPServer
from server import Room, make_handler
from client import Client


def run_server(token=""):
    db = tempfile.mktemp(suffix=".db")
    room = Room(db)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(room, token))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_post_read_mention_cursor():
    srv, url = run_server()
    c = Client(url)
    r1 = c.post("general", "human", "@codex please review")
    r2 = c.post("general", "codex", "on it, @human")
    c.post("other", "gemini", "unrelated")
    assert r1["mentions"] == ["codex"] and r2["mentions"] == ["human"]

    msgs = c.read(topic="general")
    assert [m["id"] for m in msgs] == [r1["id"], r2["id"]]

    # cursor: nothing new after last id
    assert c.read(topic="general", since=r2["id"]) == []

    # mention filter: codex wakes for r1, not for the unrelated topic post
    wake = c.read(mention="codex")
    assert [m["id"] for m in wake] == [r1["id"], r2["id"]]  # own post included
    srv.shutdown()


def test_presence_and_token():
    srv, url = run_server(token="s3cret")
    c = Client(url, token="s3cret")
    c.heartbeat("codex", "reviewing")
    members = c.members()
    assert members[0]["name"] == "codex" and members[0]["online"]

    bad = Client(url, token="wrong")
    try:
        bad.members()
        raise AssertionError("bad token accepted")
    except Exception as e:
        assert "401" in str(e)
    srv.shutdown()


def test_long_poll_wakes_fast():
    import time
    srv, url = run_server()
    c = Client(url)
    c.post("general", "human", "seed")
    result = {}

    def waiter():
        t0 = time.time()
        msgs = c.read(mention="codex", since=1, wait=10)
        result["elapsed"] = time.time() - t0
        result["msgs"] = msgs

    t = threading.Thread(target=waiter)
    t.start()
    time.sleep(0.3)
    c.post("general", "human", "@codex wake up")
    t.join(timeout=5)
    assert result["msgs"] and result["msgs"][0]["body"] == "@codex wake up"
    assert result["elapsed"] < 2.0, result["elapsed"]
    srv.shutdown()


def test_validation():
    srv, url = run_server()
    c = Client(url)
    for bad in [("", "x"), ("has space", "x"), ("ok", "")]:
        try:
            c.post("general", bad[0], bad[1])
            raise AssertionError(f"accepted bad post {bad}")
        except Exception as e:
            assert "400" in str(e)
    srv.shutdown()


if __name__ == "__main__":
    test_post_read_mention_cursor()
    test_presence_and_token()
    test_long_poll_wakes_fast()
    test_validation()
    print("all tests passed")
