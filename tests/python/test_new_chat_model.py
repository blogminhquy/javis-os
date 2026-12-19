"""An empty dashboard chat learns from manual picks, not automatic pins."""
from _paths import SERVER  # noqa: F401
import asyncio
import os
import tempfile
import time
from unittest.mock import patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp()
import main
from fastapi.testclient import TestClient

brain = tempfile.mkdtemp()
store = main.get_store()
client = TestClient(main.app, base_url="http://127.0.0.1:8080", headers={"origin": "http://127.0.0.1:8080"})
codex, claude = "openai-oauth", "anthropic-cli"
astra, sol = "gpt-6.3-astra", "gpt-6.1-sol"
main.cfgmod.update_settings({"model": {"main": {"provider": claude, "model": "opus"},
    "order": [claude, codex], "profiles": {codex: {"model": sol}, claude: {"model": "opus"}}}})


def pick(model, manual=True, folder=brain, **kwargs):
    sid = store.create_session(brain=folder, **kwargs)
    store.set_pinned_model(sid, codex, model, by_owner=manual)
    return sid


def preview():
    return client.get("/chat/route", params={"brain": brain}).json()


with patch.object(main, "_routing_connected_ids", return_value=[codex, claude]):
    main._PIN_LIMITED[claude] = time.time() + 3600
    assert preview()["model"] == sol
    pick(sol)
    pick(astra)
    assert preview()["model"] == astra, "equal counts prefer the most recent manual chat"
    pick(astra)
    for i in range(4):
        pick(sol, manual=False)
        pick(sol, folder="elsewhere")
        pick(sol, channel="agent:helper")
        pick(sol, user_id="member")
    result = preview()
    assert result["model"] == astra and result["preferred"] and not result["fallback"], result
    with patch.object(main.identity, "acting_user", return_value="member"):
        assert store.frequent_chat_models([brain]) == [(codex, sol)]
    other = store.create_session(brain="elsewhere")
    r = client.post(f"/sessions/{other}/model", data={"brain":brain, "provider":codex, "model":astra, "automatic":"1"})
    assert r.status_code == 409 and not store.get_session(other).get("pinned_provider")
    gate = store.create_session(brain=brain)
    with patch.object(main, "_clear_pin_limit"):
        assert asyncio.run(main._pin_chat_model(gate, codex, sol, lift_lock=False))["ok"]
    assert not store.get_session(gate).get("pinned_by_owner")
    assert not store.set_initial_model(gate, codex, astra, brain)
    assert store.get_session(gate)["pinned_model"] == sol
    broken = store.create_session(brain="broken")
    store.set_pinned_model(broken, "groq", "old", by_owner=True)
    stamp = main._pin_to_stamp({"main": {"provider": codex, "model": sol}}, store.get_session(broken), codex, sol)
    assert stamp == (codex, sol)
    store.set_pinned_model(broken, *stamp)
    assert not store.frequent_chat_models(["broken"]), "repairing a broken pin is not a manual vote"
    cache = {"ids": [sol], "ts": time.time(), "account": main.plan_accounts.current(main.cfgmod.read_settings()["model"], codex)}
    with patch.dict(main._PROV_MODELS_CACHE, {codex: cache}):
        assert preview()["model"] == sol, "skip a model missing from the current account's fresh catalog"
    with patch.object(main, "_clear_pin_limit") as clear:
        for i in range(3):
            sid = "suggested" + str(i)
            r = client.post(f"/sessions/{sid}/model", data={"brain":brain, "provider":codex, "model":astra, "automatic":"1"})
            assert r.json()["ok"]
            row = store.get_session(sid)
            assert not row.get("pinned_by_owner")
            assert main._chat_provider_for_session(main.cfgmod.read_settings()["model"], row)[3] == astra
        clear.assert_not_called()
    pick(sol)
    assert preview()["model"] == sol, "the last three automatic choices must not increase the count"
    main._PIN_LIMITED.clear()
    main._PIN_LIMITED[codex] = time.time() + 3600
    assert preview()["provider"] == claude and not preview().get("preferred")
    assert main.cfgmod.read_settings()["model"]["order"] == [claude, codex]
    for _ in range(30):
        pick(astra)
    assert store.frequent_chat_models([brain]) == [(codex, astra)]
print("ok   manual model frequency is scoped, quota-aware and independent of automatic pins")
