"""What fills the disk (server/disk_usage.py, GET /resources/usage), measured in a disposable state directory."""
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from _paths import SERVER  # noqa: F401
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _write(path: Path, size: int, age_days: float = 0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    if age_days:
        t = time.time() - age_days * 86400
        os.utime(path, (t, t))


def test_disk_usage():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, JAVIS_STATE_DIR=tmp + "/state",
                                                         BRAINS_DIR=tmp + "/state/brains", HOME=tmp + "/home"):
        import disk_usage as d
        from routes import resources as r

        state, home = Path(tmp) / "state", Path(tmp) / "home"
        _write(state / "cache" / "graph" / "a.json", 40_000)
        _write(state / "tmp" / "x.bin", 10_000)
        _write(home / ".cache" / "pip" / "wheel", 30_000)
        _write(state / "logs" / "old.jsonl", 20_000, age_days=30)
        _write(state / "logs" / "new.jsonl", 5_000)
        _write(state / "javis.log", 8_000, age_days=20)
        _write(state / "self_upgrade" / "k" / "f", 12_000)
        _write(state / "brain-trash" / "n.md", 6_000)
        _write(state / "brains" / "Brain Default" / "note.md", 50_000)
        _write(state / "conversations.db", 70_000)
        if os.name != "nt":
            (state / "link").symlink_to(home)            # a link is never followed
        with patch.object(d.config, "STATE_DIR", state), patch.object(d, "docker", lambda *a: None), \
                patch.object(Path, "home", lambda: home):
            res = d.measure()
            g = {x["id"]: x for x in res["groups"]}
            assert set(g) >= {"cache", "logs", "backups", "trash", "brain", "javis", "system"} and "docker" not in g
            assert g["cache"]["size"] >= 80_000 and g["cache"]["tag"] == "ok"
            assert g["logs"]["size"] >= 33_000 and 28_000 <= g["logs"]["old"] < g["logs"]["size"] and g["logs"]["tag"] == "ok"
            assert g["backups"]["tag"] == "ask" and g["trash"]["tag"] == "ask" and g["brain"]["tag"] == "keep"
            # Each byte is counted once: the brain inside the state folder, the logs and caches are not "javis" too.
            assert 70_000 <= g["javis"]["size"] < 70_000 + 40_000
            assert g["brain"]["size"] >= 50_000
            assert res["safe"] == g["cache"]["size"] + g["logs"]["old"]
            assert res["ask"] == g["backups"]["size"] + g["trash"]["size"]
            assert sum(x["size"] for x in res["groups"]) <= res["used"] + 1 and not res["partial"]
            assert [x["size"] for x in res["groups"]] == sorted((x["size"] for x in res["groups"]), reverse=True)

            # Out of time: whatever was walked is kept, the answer says it is partial.
            assert d.measure(budget=0)["partial"] is True

            # Docker's own figures, only when it answers; unused never above the total.
            assert d._docker_bytes("12.5GB") == 12_500_000_000 and d._docker_bytes("0B") == 0 and d._docker_bytes("") == 0
            with patch.object(d, "docker", lambda *a: {"size": 9_000, "reclaimable": 4_000}):
                g2 = {x["id"]: x for x in d.measure()["groups"]}
                assert g2["docker"] == {"id": "docker", "size": 9_000, "tag": "ask", "reclaimable": 4_000}

            # One measurement is reused; "measure again" right after reuses it too, later it measures.
            calls = []
            with patch.object(d, "measure", lambda: calls.append(1) or {"n": len(calls)}):
                d._latest = None
                assert d.latest()["n"] == 1 and d.latest()["n"] == 1 and d.latest(fresh=True)["n"] == 1
                d._at -= d.MIN_GAP + 1
                assert d.latest(fresh=True)["n"] == 2
                d._at -= d.KEEP_FOR + 1
                assert d.latest()["n"] == 3

            # The route: owner only, no path from the client, fresh is 0 or 1.
            app = FastAPI()
            app.include_router(r.router)
            with patch.object(r.config, "STATE_DIR", state), TestClient(app) as client:
                assert client.get("/resources/usage").status_code == 403
                client.cookies.set("javis_session", r.config.new_session())
                d._latest = None
                body = client.get("/resources/usage").json()
                assert {"measured_at", "partial", "disk", "used", "free", "groups", "safe", "ask"} <= set(body)
                assert client.get("/resources/usage?fresh=2").status_code == 422
                assert client.get("/resources/usage?path=/etc").status_code == 200   # ignored, never read


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
