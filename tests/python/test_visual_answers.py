"""Visual answer fallback and checklist identity through the actual task routes."""
from _paths import ROOT, SERVER  # noqa
import json
import tempfile
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
import my_tasks
import channel_context


def test_checklist():
    with tempfile.TemporaryDirectory() as tmp:
        def write(path, text):
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

        feature = my_tasks.MyTasks(my_tasks.MyTasksDeps(brain_root=lambda b: str(Path(tmp)/b), atomic_write_text=write))
        app = FastAPI()
        app.include_router(feature.router)
        client = TestClient(app)
        payload = dict(title="Race", chat_key="a"*32, chat_done=True)
        first = client.post("/my-tasks", json=payload).json()["task"]
        again = client.post("/my-tasks", json=payload).json()["task"]
        assert first["id"] == again["id"] and first["status"] == "done"
        assert client.post("/my-tasks/uncheck", json=dict(id=first["id"])).json()["ok"]
        assert client.post("/my-tasks", json=payload).json()["task"]["status"] == "open"
        assert client.post("/my-tasks", json=dict(payload, brain="other")).json()["task"]["id"] != first["id"]
        assert client.post("/my-tasks", json=dict(title="Race")).json()["task"]["id"] != first["id"]
        assert len(client.get("/my-tasks").json()["tasks"]) == 2


def test_fallback():
    prompt = channel_context.build_channel_block("dashboard", {})
    for kind in ("checklist", "timeline", "gallery", "sources", "flow", "choice", "progress", "list", "details",
                 "calculator", "form", "table"):
        assert kind in prompt, kind
        data = dict(type=kind, items=[dict(label="Trail", detail="Day", url="https://example.org")],
                    fields=[dict(label="Trail", value=5)], columns=["Event"], rows=[["Trail"]])
        text = channel_context.strip_control_blocks("Intro\n<!-- JAVIS_CARD: " + json.dumps(data) + " -->\nEnd")
        assert "Trail" in text and "JAVIS_CARD" not in text, kind


if __name__ == "__main__":
    test_checklist()
    test_fallback()
    print("OK")
