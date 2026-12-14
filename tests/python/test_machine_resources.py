"""Exercise resources through HTTP in a disposable state directory."""
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from _paths import SERVER  # noqa: F401
from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_resources():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, JAVIS_STATE_DIR=tmp):
        from routes import resources as r

        app = FastAPI()
        app.include_router(r.router)
        root = Path(tmp)
        headers = {"X-Javis-Resources": "1"}
        with patch.object(r.config, "STATE_DIR", root), TestClient(app) as client:
            for path in ("live", "cache", "history"):
                assert client.get("/resources/" + path).status_code == 403
            client.cookies.set("javis_session", r.config.new_session(user="guest"))
            assert client.get("/resources/live").status_code == 403
            assert client.post("/resources/cleanup", json={"groups":["graph"], "revision":"x"}, headers=headers).status_code == 403
            client.cookies.set("javis_session", r.config.new_session())
            assert client.post("/resources/limits", json={}).status_code == 403
            assert client.post("/resources/limits", json={"cpu": 101}, headers=headers).status_code == 422
            assert client.post("/resources/limits", json={"cpu": 70}, headers=headers).status_code == 200
            history = client.get("/resources/history").json()
            assert history["limits"]["cpu"] == 70 and not history["points"]
            assert client.get("/resources/history?hours=99").status_code == 422
            live = client.get("/resources/live")
            assert live.status_code == 200 and live.headers["cache-control"] == "no-store"
            assert 0 <= live.json()["cpu"] <= 100 and live.json()["disk"] > 0
            assert all(set(p) == {"name", "pid", "cpu", "ram"} for p in live.json()["processes"])
            with r.closing(r.db()) as conn, conn:
                minute = int(time.time() // 60)
                for i in range(5):
                    conn.execute("INSERT INTO samples VALUES(?,?,?,?)", (minute-i, 90, 95, 4))
                assert r.alerts(conn, minute, r.Limits()) == ["cpu", "ram", "disk"]
                assert r.alerts(conn, minute + 1, r.Limits()) == ["cpu", "ram", "disk"]
                assert r.alerts(conn, minute + 2, r.Limits()) == []
                conn.execute("DELETE FROM samples WHERE minute=?", (minute-1,))
                assert r.alerts(conn, minute, r.Limits()) == ["disk"]
            assert len(client.get("/resources/history").json()["points"]) == 4
            graph = root / "cache" / "graph"
            graph.mkdir(parents=True)
            old = graph / ("a"*20 + ".json")
            recent = graph / ("b"*20 + ".json")
            other = graph / "notes.json"
            for path in (old, other, recent):
                path.write_bytes(b"data")
            for path in (old, other):
                os.utime(path, (1_600_000_000,)*2)
            if os.name != "nt":
                (graph / ("c"*20 + ".json")).symlink_to(other)
            scan = client.get("/resources/cache").json()
            assert scan["sizes"]["graph"] == 4
            def clean(group, revision):
                return client.post("/resources/cleanup", headers=headers,
                                   json={"groups": [group], "revision": revision})
            assert clean("../", scan["revision"]).status_code == 422
            assert clean("graph", "stale").status_code == 409 and old.exists()
            assert clean("graph", scan["revision"]).json() == {"removed": 4, "failed": 0}
            assert not old.exists() and recent.exists() and other.exists()
            if os.name != "nt":
                # Exchange the parent for a symlink after the inventory was validated.
                captured = recent.lstat()
                moved = root / "moved"
                graph.rename(moved)
                graph.symlink_to(moved, target_is_directory=True)
                try:
                    r.remove_cached_file("graph", recent, captured)
                except OSError:
                    pass
                assert recent.exists()


if __name__ == "__main__":
    test_resources()
    print("Machine resources OK")
