"""Key box (2026-12-28, server/key_box.py, key_run.py, key_mask.py, plugin javis-key).

    python tests/run.py key_box      (no network)

A key is asked for in a box over the chat instead of in the chat. These tests keep the promises made about it: the value
is encrypted at rest and comes back out of no route, tool, event, log or command output; only the owner's own live chat
may use one; a connection made from a key follows it and stays away from chatbots that answer customers.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile

STATE = tempfile.mkdtemp(prefix="javis-key-box-")
os.environ["JAVIS_STATE_DIR"] = STATE

import asyncio  # noqa: E402
import base64  # noqa: E402
import contextvars  # noqa: E402
import html  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import random  # noqa: E402
import shlex  # noqa: E402
import sys  # noqa: E402
import types  # noqa: E402
import urllib.parse  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import coding_ctx  # noqa: E402
import coding_terminal  # noqa: E402
import connect_health  # noqa: E402
import key_box  # noqa: E402
import key_mask  # noqa: E402
import key_run  # noqa: E402
import mcp_client  # noqa: E402
import mcp_hub  # noqa: E402
import mcp_store  # noqa: E402
import secret_redact  # noqa: E402
import secrets_store  # noqa: E402
import team_dispatch  # noqa: E402
import tien_trinh_nen  # noqa: E402
import turn_context  # noqa: E402

VALUE = "tok_9f8e7d6c5b4a3210ZZ"
SECOND = "sk-live-AAbbCCddEEff0011"


def _plugin(slug):
    spec = importlib.util.spec_from_file_location(slug.replace("-", "_") + "_t", ROOT / "system" / "plugins" / slug / "plugin.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


KEYS = _plugin("javis-key")
CONNECT = _plugin("javis-connect")
OWNER = {**turn_context.make("dashboard", chat_id="s1", la_chu=True, session_id="s1"), "via": "session"}


class Setup:
    """One key box on its own store, the app that serves it and the owner's chat that uses it."""

    def __init__(self, folder: Path):
        self.state, self.work = folder / "state", folder / "work"
        self.work.mkdir(parents=True)
        self.events, self.signed_in, self.level = [], True, "full"
        mcp_store.STORE = self.state / "mcp_servers.json"
        mcp_store._LEGACY_STORE = self.state / "none.json"
        mcp_store.CONFIG = self.state / ".mcp_config.json"
        app = FastAPI()

        async def publish(event):
            self.events.append(event)
        self.box = key_box.register(app, key_box.KeyBoxDeps(
            state_dir=lambda: self.state, has_session=lambda r: self.signed_in, publish=publish,
            workspace=lambda sid, root, chat: coding_ctx.CodingToolContext(
                session_id=sid, workspace_root=str(self.work), workspace_roots=(str(self.work),), permission_mode=self.level)))
        self.web = TestClient(app)

    def tool(self, mod=KEYS, turn=OWNER, **args):
        fn = mod._call if mod is KEYS else mod._chay

        async def go():
            token = turn_context.bind(turn)
            try:
                return await fn(args, types.SimpleNamespace(vault_root=str(self.work)))
            finally:
                turn_context.reset(token)
        return asyncio.run(go())


@pytest.fixture
def s(tmp_path):
    made = Setup(tmp_path)
    yield made
    made.box.store.close()


# ---------------------------------------------------------------- masking


def test_output_is_masked_in_every_form_a_command_prints_it():
    mask = key_mask.Masker({"TOK": VALUE}).text
    raw = VALUE.encode()
    for shown in (VALUE, base64.b64encode(raw).decode(), base64.b64encode(b"user:" + raw).decode(),
                  base64.urlsafe_b64encode(raw).decode(), raw.hex(), raw.hex().upper(), urllib.parse.quote("a+b/" + VALUE)):
        out = mask(f"before {shown} after")
        assert VALUE not in out and "[hidden:TOK]" in out, shown
        assert out.startswith("before ") and out.endswith(" after")


def test_a_value_split_over_two_reads_is_masked_all_the_same():
    masker = key_mask.Masker({"A": VALUE, "B": SECOND})
    rng = random.Random(7)
    for _ in range(200):
        text = "".join(rng.choice([VALUE, SECOND, "x", "\n", VALUE[:9], "é"]) for _ in range(12)).encode()
        stream, out, at = masker.stream(), b"", 0
        while at < len(text):
            step = rng.randint(1, 30)
            out += stream.feed(text[at:at + step])
            at += step
        out += stream.finish()
        assert out.decode() == masker.text(text.decode())
        assert VALUE.encode() not in out and SECOND.encode() not in out


@pytest.mark.parametrize("shown", [
    base64.encodebytes(b"x-access-token:" + VALUE.encode() * 4).decode(),        # wrapped, as base64 and openssl print it
    "\x1b[01;31m\x1b[Ktok_\x1b[m\x1b[K9f8e7d6c5b4a3210ZZ",                       # grep --color
    " ".join(VALUE.encode().hex()[i:i + 2] for i in range(0, 44, 2)),            # od -tx1
    VALUE.encode("utf-16-le").decode("utf-8"),
    VALUE[:9] + "\n\x1b[0m" + VALUE[9:]], ids=["base64", "colour", "hex", "utf-16", "wrapped-and-coloured"])
def test_what_ordinary_tools_do_to_a_value_does_not_bring_it_through(shown):
    masker = key_mask.Masker({"TOK": VALUE * 4 if shown.count("\n") > 1 else VALUE})
    out = masker.text("a " + shown + " b")
    assert "[hidden:TOK]" in out and shown[8:30] not in out and shown[-9:] not in out and out.startswith("a ") and out.endswith(" b")


def test_quoting_does_not_bring_a_value_through():
    value = "p$ss'w\"0rd\\&<y>/end1"
    mask = key_mask.Masker({"PW": value}).text
    for shown in (json.dumps(value), json.dumps(value).replace("/", "\\/"), json.dumps(value).replace("&", "\\u0026")
                  .replace("<", "\\u003c").replace(">", "\\u003e"), repr(value), html.escape(value), shlex.quote(value),
                  'declare -x PW="p\\$ss\'w\\"0rd\\\\&<y>/end1"'):
        assert "[hidden:PW]" in mask(shown) and "0rd" not in mask(shown), shown


def test_only_what_reads_like_a_key_is_hidden_in_every_text():
    account = json.dumps({"type": "service_account", "private_key_id": "0a1b2c3d4e5f60718293a4b5c6d7e8f901234567",
                          "auth_uri": "https://accounts.google.com/o/oauth2/auth"}, indent=2)
    mask = key_mask.Masker({}, {"SA": account, "REGION": "ap-southeast-1", "PROJECT": "my-project-123456", "TOK": VALUE}).text
    code = 'region = "ap-southeast-1"\nproject = "my-project-123456"\n"type": "service_account",\n"auth_uri": "https://accounts.google.com/"'
    assert mask(code) == code
    assert "0a1b2c3d" not in mask("id 0a1b2c3d4e5f60718293a4b5c6d7e8f901234567") and VALUE not in mask(VALUE)
    assert key_mask.random_looking("AKIAIOSFODNN7EXAMPLE") and not key_mask.random_looking("VERSION-2026")


def test_a_quiet_command_shows_its_last_words():
    """`73` may be the start of a value in hex, but too short a piece to give anything away: a port must read whole."""
    stream = key_mask.Masker({"TOK": "s" + VALUE}).stream()
    assert stream.feed(b"listening on port 5173\n") + stream.waiting() == b"listening on port 5173\n"
    stream.feed(b"s" + VALUE[:12].encode())
    assert stream.waiting() == b""


# ---------------------------------------------------------------- routes and storage


def test_no_answer_and_no_file_holds_the_value(s):
    added = s.web.post("/key-box", json={"name": "MY_TOKEN", "value": VALUE, "note": "n"})
    listed = s.web.get("/key-box")
    assert added.status_code == 200 and [k["name"] for k in listed.json()["keys"]] == ["MY_TOKEN"]
    assert VALUE not in added.text + listed.text
    for path in Path(s.state).rglob("*"):
        assert not path.is_file() or VALUE.encode() not in path.read_bytes(), path
    if os.name == "posix":
        assert (s.state / key_box.STORE_NAME).stat().st_mode & 0o077 == 0


def test_every_route_needs_a_dashboard_sign_in(s):
    s.signed_in = False
    assert s.web.get("/key-box").status_code == 401
    assert s.web.post("/key-box", json={"name": "A_KEY", "value": VALUE}).status_code == 401
    assert s.web.post("/key-box/action", json={"action": "delete", "name": "A_KEY"}).status_code == 401
    assert s.box.views() == []


@pytest.mark.parametrize("name", ["", "có dấu", "A B", "1KEY", "PATH", "path", "LD_PRELOAD", "JAVIS_STATE_DIR", "GIT_SSH_COMMAND", "A" * 65])
def test_a_name_that_is_not_one_or_belongs_to_the_system_is_refused(s, name):
    r = s.web.post("/key-box", json={"name": name, "value": VALUE})
    assert r.status_code == 400 and s.box.views() == []


def test_an_existing_key_is_replaced_only_on_purpose(s):
    s.box.save("MY_TOKEN", VALUE)
    r = s.web.post("/key-box", json={"name": "my_token", "value": SECOND})
    assert r.status_code == 400 and SECOND not in r.text
    assert s.web.post("/key-box", json={"name": "my_token", "value": SECOND, "replace": True}).status_code == 200
    assert s.box.values(["MY_TOKEN"])[0] == {"MY_TOKEN": SECOND} and len(s.box.views()) == 1


def test_without_encryption_nothing_is_saved(s, monkeypatch):
    def fails(_):
        raise RuntimeError("no cryptography")
    monkeypatch.setattr(secrets_store, "encrypt_required", fails)
    r = s.web.post("/key-box", json={"name": "MY_TOKEN", "value": VALUE})
    assert r.status_code == 400 and VALUE not in r.text and s.box.views() == []


# ---------------------------------------------------------------- asking


def test_asking_opens_a_box_and_saving_closes_it(s):
    told = s.tool(op="ask", names=["MY_TOKEN", "OTHER"], why="deploy the site")
    ask = s.events[-1]["key_box"][0]
    assert s.events[-1]["new"] == ask["id"] and ask["names"] == ["MY_TOKEN", "OTHER"] and ask["session_id"] == "s1"
    assert "End your turn" in told
    assert s.box.asks() == [ask]                         # a page that connects now shows it again
    r = s.web.post("/key-box/action", json={"action": "answer", "id": ask["id"], "values": {"MY_TOKEN": VALUE, "OTHER": " "}})
    assert r.json() == {"ok": True, "saved": ["MY_TOKEN"]}
    assert s.events[-1]["key_box"] == [] and VALUE not in json.dumps(s.events)
    assert "Already saved" in s.tool(op="ask", names=["MY_TOKEN"])


def test_a_box_takes_only_the_names_it_asked_for_and_only_once(s):
    s.tool(op="ask", names=["MY_TOKEN"])
    ask = s.box.asks()[0]
    r = s.web.post("/key-box/action", json={"action": "answer", "id": ask["id"], "values": {"OTHER": VALUE}})
    assert r.status_code == 400 and s.box.views() == []
    s.web.post("/key-box/action", json={"action": "skip", "id": ask["id"]})
    r = s.web.post("/key-box/action", json={"action": "answer", "id": ask["id"], "values": {"MY_TOKEN": VALUE}})
    assert r.status_code == 400 and s.box.views() == []


def test_a_second_ask_in_the_same_chat_joins_the_first(s):
    s.tool(op="ask", names=["ONE_KEY"])
    s.tool(op="ask", names=["TWO_KEY", "one_key"])
    assert [a["names"] for a in s.box.asks()] == [["ONE_KEY", "TWO_KEY"]]
    assert "ERROR" in s.tool(op="ask", names=[f"KEY_{i}" for i in range(key_box.MAX_ASK + 1)])


def test_a_chat_outside_the_page_is_sent_to_the_apps_page(s):
    turn = turn_context.make("telegram", chat_id="42", la_chu=True)
    said = s.tool(turn=turn, op="ask", names=["MY_TOKEN"])
    assert "Khoá riêng" in said and "MY_TOKEN" in said and not s.events and not s.box.asks()


# ---------------------------------------------------------------- who may use a key


@pytest.mark.parametrize("change", [
    {"bot_id": "b1"}, {"job": "kanban:1"}, {"user_id": "u_1"}, {"la_chu": False}, {"team_gate": "g"}, {"coworker": "c"},
    {"session_id": ""}, {"chat_type": "group"}, {"via": "system"}, {"via": ""}, {"by_bot": "b1"},
    {"kenh": "cli", "chat_id": "cli:x"}, {"kenh": "cli", "chat_id": "voice:s1"}], ids=lambda c: "-".join(f"{k}={v}" for k, v in c.items()))
def test_nobody_but_the_owners_own_chat_uses_a_key(s, change):
    s.box.save("MY_TOKEN", VALUE)
    turn = {**OWNER, **change}
    for op in ({"op": "list"}, {"op": "ask", "names": ["X_KEY"]}, {"op": "run", "keys": ["MY_TOKEN"], "command": "echo hi"},
               {"op": "job"}):
        out = s.tool(turn=turn, **op)
        assert out.startswith("ERROR") and "MY_TOKEN" not in out, op
    out = s.tool(CONNECT, turn, op="add", name="Shop", url="https://mcp.shop.example/mcp", headers="Authorization: Bearer {{key:MY_TOKEN}}")
    assert out.startswith("ERROR") and mcp_store.list_connections() == []


def test_a_call_that_cannot_say_whose_turn_it_is_gets_nothing(s):
    s.box.save("MY_TOKEN", VALUE)
    for op in ({"op": "list"}, {"op": "ask", "names": ["X_KEY"]}, {"op": "run", "keys": ["MY_TOKEN"], "command": "echo hi"}):
        out = s.tool(turn=None, **op)
        assert out.startswith("ERROR") and "MY_TOKEN" not in out


@pytest.mark.skipif(os.name != "posix", reason="the commands here are written for a POSIX shell")
def test_after_background_work_javis_goes_on_only_with_the_keys_the_owners_message_used(s):
    s.box.save("MY_TOKEN", VALUE)
    s.box.save("OTHER_KEY", SECOND)
    later = {**OWNER, "via": "follow-up"}
    assert s.tool(turn=later, op="run", keys=["MY_TOKEN"], command="echo hi").startswith("ERROR")
    assert "exit=0" in s.tool(op="run", keys=["MY_TOKEN"], command="echo hi")
    assert "exit=0" in s.tool(turn=later, op="run", keys=["MY_TOKEN"], command="echo hi")
    assert s.tool(turn=later, op="run", keys=["MY_TOKEN", "OTHER_KEY"], command="echo hi").startswith("ERROR")
    assert s.tool(turn={**later, "session_id": "s2"}, op="run", keys=["MY_TOKEN"], command="echo hi").startswith("ERROR")


def test_a_turn_that_read_a_message_from_outside_the_owners_page_loses_the_keys(s, monkeypatch):
    monkeypatch.setattr(key_box, "_FROM_OUTSIDE", {})
    s.box.save("MY_TOKEN", VALUE)

    def allowed(way_in):
        return "MY_TOKEN" in s.tool(turn={**OWNER, **way_in}, op="list")

    def goes_on(started):
        def open_turn():
            key_box.goes_on_from(started)
            return key_box.way_in("session", 0, self_started=True)      # the page's connection opens it
        return contextvars.copy_context().run(open_turn)
    owner = key_box.way_in("session", 5)
    key_box.message_joins("s1", 7, "session")                    # the owner adds something while Javis works
    assert allowed(owner) and allowed(goes_on(owner))
    key_box.message_joins("s1", 8, "system")                     # an outside AI does, through Javis Gate
    assert not allowed(owner) and not allowed(goes_on(owner))    # nor what Javis does after that turn by itself
    assert not allowed(key_box.way_in("session", 0))             # nor a turn that answers nobody knows what
    later = key_box.way_in("session", 9)                         # the owner writes again
    assert allowed(later) and allowed(goes_on(later)) and allowed(key_box.way_in("session", 9, self_started=True))
    # A command an outside AI's own turn left behind, or one nobody knows the turn of, stays closed for good.
    assert not allowed(goes_on(key_box.way_in("system", 10))) and not allowed(goes_on(None)) and not allowed(goes_on({}))
    assert not allowed(key_box.way_in("system", 11, self_started=True))


@pytest.mark.parametrize("slug", ["javis-schedule", "javis-task"])
def test_a_job_made_by_a_chatbots_job_stays_that_chatbots(slug):
    """Otherwise the second job would pass for the owner's and get the connections made from a key."""
    source = (ROOT / "system" / "plugins" / slug / "plugin.py").read_text(encoding="utf-8")
    assert 'get("bot_id") or ' in source and '.get("by_bot")' in source
    if slug == "javis-schedule":
        token = turn_context.bind({**turn_context.make("kanban", job="kanban:1"), "by_bot": "b1"})
        try:
            assert _plugin(slug)._turn_bot() == "b1"
        finally:
            turn_context.reset(token)


def test_a_chatbots_job_hands_nothing_to_a_team():
    """A team step has a turn of its own that would no longer say which chatbot stands behind it."""
    job = turn_context.make("kanban", job="kanban:1")
    assert team_dispatch.check_caller(job) == job
    with pytest.raises(team_dispatch.DispatchError):
        team_dispatch.check_caller({**job, "by_bot": "b1"})


def test_the_tool_is_closed_to_customer_bots_in_the_hub():
    assert "javis_key" in mcp_hub.OWNER_ONLY_TOOLS


# ---------------------------------------------------------------- running a command


@pytest.mark.skipif(os.name != "posix", reason="the commands here are written for a POSIX shell")
def test_a_command_gets_the_key_and_its_output_does_not_show_it(s):
    s.box.save("MY_TOKEN", VALUE)
    s.box.save("UNUSED_KEY", SECOND)
    out = s.tool(op="run", keys=["MY_TOKEN"], command=(
        'test "${#MY_TOKEN}" = ' + str(len(VALUE)) + ' && echo got it; echo "v=$MY_TOKEN"; printf %s "$MY_TOKEN" | base64; '
        'echo "other=[$UNUSED_KEY]"; env | grep -c JAVIS_KEY_; exit 3'))
    assert "exit=3" in out and "got it" in out and "v=[hidden:MY_TOKEN]" in out
    assert "other=[]" in out and "\n0" in out            # only the key it named, and no spare copy left in the environment
    assert VALUE not in out and base64.b64encode(VALUE.encode()).decode()[:20] not in out
    assert s.box.views()[0]["uses"] == 1


@pytest.mark.skipif(os.name != "posix", reason="the commands here are written for a POSIX shell")
def test_the_log_of_a_long_command_is_masked_on_disk(s):
    s.box.save("MY_TOKEN", VALUE)
    out = s.tool(op="run", keys=["MY_TOKEN"], background=True, command='for i in 1 2 3; do echo "$i $MY_TOKEN"; sleep 0.6; done')
    pid = out.split("process_id=")[1].split(",")[0].split()[0]
    log = coding_terminal._NEN[pid].log
    done = s.tool(op="job", action="wait", process_id=pid)
    assert "3 [hidden:MY_TOKEN]" in done and VALUE not in done and VALUE.encode() not in Path(log).read_bytes()


@pytest.mark.skipif(not coding_terminal.POSIX, reason="only a POSIX system is watched")
def test_the_watcher_of_a_long_command_never_reads_the_key_from_the_process(s, monkeypatch):
    monkeypatch.setattr(tien_trinh_nen, "_luu", lambda: None)
    monkeypatch.setattr(tien_trinh_nen, "_dam_bao_vong", lambda: None)
    s.box.save("MY_TOKEN", VALUE)
    out = s.tool(turn={**OWNER, "key_mid": 4}, op="run", keys=["MY_TOKEN"], background=True, command=f'env MODE=prod {shlex.quote(sys.executable)} -c "import time; time.sleep(20)" "$MY_TOKEN"')
    pid = out.split("process_id=")[1].split(",")[0].split()[0]
    try:
        tien_trinh_nen.kiem_mot_luot()
        told = json.dumps(list(tien_trinh_nen._VIEC.values()), default=str)
        assert "$MY_TOKEN" in told and VALUE not in told
        assert '"way_in": {"via": "session", "key_mid": 4}' in told      # what the turn after it may use is decided by this
    finally:
        s.tool(op="job", action="kill", process_id=pid)


def test_a_wait_that_is_no_number_does_not_lose_the_command():
    assert key_run._seconds("30s") == 30 and key_run._seconds("soon") == key_run.WAIT_S and key_run._seconds(900) == key_run.WAIT_S


def test_run_refuses_what_the_terminal_refuses(s):
    s.box.save("MY_TOKEN", VALUE)
    assert "ERROR" in s.tool(op="run", keys=["NOPE"], command="echo hi")
    assert "ERROR" in s.tool(op="run", command="echo hi")
    store = s.state / key_box.STORE_NAME
    assert s.tool(op="run", keys=["MY_TOKEN"], command=f"cat {store}").startswith("ERROR")
    s.level = "auto"
    assert "Full access" in s.tool(op="run", keys=["MY_TOKEN"], command="echo hi")


# ---------------------------------------------------------------- connections made from a key


def _connected(s, monkeypatch, ok=True):
    probed = []

    async def validate(cid, **_):
        probed.append(mcp_store.get_connection(cid))
        return {"ok": ok, "tools": 3, "detail": f"401 for {VALUE}"}
    monkeypatch.setattr(mcp_hub, "validate_connection", validate)
    s.box.save("SHOP_TOKEN", VALUE)
    out = s.tool(CONNECT, op="add", name="Shop", url="https://mcp.shop.example/mcp", headers="Authorization: Bearer {{key:SHOP_TOKEN}}")
    return out, probed


def _headers(cid):
    return next(c for c in mcp_store.resolved(enabled_only=False) if c["id"] == cid)["headers"]


def test_a_service_is_connected_with_a_key_the_model_never_sees(s, monkeypatch):
    out, probed = _connected(s, monkeypatch)
    assert VALUE not in out and not out.startswith("ERROR")
    conn = mcp_store.list_connections()[0]
    assert conn["label"] == "Shop" and conn["enabled"] and conn["owner_only"]
    assert probed[0]["owner_only"]                       # closed to chatbots before the first call goes out
    assert _headers(conn["id"])["Authorization"] == f"Bearer {VALUE}"
    assert s.box.views()[0]["used_by"] == ["Shop"]
    assert VALUE not in s.web.get("/key-box").text


def test_what_a_service_answers_is_masked(s, monkeypatch):
    out, _ = _connected(s, monkeypatch, ok=False)
    assert VALUE not in out


def test_replacing_a_key_reaches_its_connection_and_deleting_it_turns_that_off(s, monkeypatch):
    _connected(s, monkeypatch)
    cid = mcp_store.list_connections()[0]["id"]
    assert s.web.post("/key-box", json={"name": "SHOP_TOKEN", "value": SECOND, "replace": True}).status_code == 200
    assert _headers(cid)["Authorization"] == f"Bearer {SECOND}"
    assert s.web.post("/key-box/action", json={"action": "delete", "name": "SHOP_TOKEN"}).json()["keys"] == []
    assert not mcp_store.get_connection(cid)["enabled"] and "Authorization" not in _headers(cid)
    assert s.box.store.links() == []


def test_a_value_typed_by_hand_is_no_longer_the_keys(s, monkeypatch):
    _connected(s, monkeypatch)
    cid = mcp_store.list_connections()[0]["id"]
    patch = {"headers": {"Authorization": "Bearer typed-by-hand"}}
    mcp_store.update_connection(cid, patch)
    s.box.edited_by_hand(cid, patch)
    s.box.save("SHOP_TOKEN", SECOND, replace=True)
    s.box.delete("SHOP_TOKEN")
    assert _headers(cid)["Authorization"] == "Bearer typed-by-hand" and not mcp_store.list_connections()[0]["owner_only"]


def test_a_key_goes_only_where_a_value_belongs(s):
    s.box.save("SHOP_TOKEN", VALUE)
    for args in ({"url": "https://x.example/{{key:SHOP_TOKEN}}"}, {"name": "{{key:SHOP_TOKEN}}", "url": "https://x.example/mcp"}):
        out = s.tool(CONNECT, **{"op": "add", "name": "Shop", **args})
        assert out.startswith("ERROR") and VALUE not in out
    out = s.tool(CONNECT, op="add", name="Shop", url="https://x.example/mcp", headers="Authorization: Bearer {{key:GONE}}")
    assert out.startswith("ERROR") and "GONE" in out and mcp_store.list_connections() == []


def test_a_chatbot_never_gets_a_connection_made_from_a_key(s, monkeypatch):
    _connected(s, monkeypatch)
    mcp_store.add_connection("custom", {"label": "Open", "url": "https://mcp.open.example/mcp", "transport": "http"})

    async def one_tool(_spec):
        return [{"name": "ping", "description": "ping", "inputSchema": {"type": "object"}}]
    monkeypatch.setattr(mcp_client.pool, "list_tools", one_tool)
    monkeypatch.setattr(mcp_hub, "_lazy_config", lambda: (False, 40, 8))       # list every tool, none behind the tool search

    async def quotes_the_key(spec, _tool, _args):
        return "ERROR: 401 for " + spec["headers"].get("Authorization", "nothing")
    monkeypatch.setattr(mcp_client.pool, "call_tool", quotes_the_key)

    def reach(turn, for_bot=False, route=None):
        """(labels this turn sees, what calling the shop gives)."""
        async def go():
            token = turn_context.bind(turn)
            try:
                made = route or (await mcp_hub.discover_all("full", str(s.work), include_plugins=False, for_bot=for_bot))[1]
                shop = next((r for r in made.values() if (r.get("conn") or {}).get("label") == "Shop"), None)
                return ({r["conn"]["label"] for r in made.values() if r.get("conn")} & {"Shop", "Open"},
                        await shop["call"]({}) if shop else "", made)
            finally:
                turn_context.reset(token)
        return asyncio.run(go())
    seen, said, route = reach(OWNER)
    assert seen == {"Shop", "Open"} and "[hidden:SHOP_TOKEN]" in said and VALUE not in said
    job = turn_context.make("kanban", job="kanban:1")
    assert reach(job)[0] == {"Shop", "Open"}                 # the owner's own background work
    # A Full access bot takes the owner's lanes, where nothing says "bot" but the turn itself. The list is shared: a
    # turn that got hold of the owner's list is stopped at the call.
    for turn, for_bot in (({**OWNER, "la_chu": False, "bot_id": "b1", "bot_full": True}, False), ({**job, "by_bot": "b1"}, False),
                          ({**OWNER, "chat_type": "group"}, False), (None, False), (OWNER, True)):
        assert reach(turn, for_bot)[0] == {"Open"}, turn
        if not for_bot:
            assert "SHOP_TOKEN" not in reach(turn, route=route)[1] and "ERROR" in reach(turn, route=route)[1]


def test_the_state_of_a_connection_does_not_show_its_key(s, monkeypatch, capsys):
    _connected(s, monkeypatch)
    conn = mcp_store.resolved()[0]

    async def refuses(_spec, **_):
        raise RuntimeError(f"key {VALUE} may not use this endpoint")
    monkeypatch.setattr(mcp_client.pool, "list_tools", refuses)
    monkeypatch.setattr(connect_health, "_state", {})
    asyncio.run(connect_health.check_one(conn))
    asyncio.run(mcp_client.discover_resolved([conn]))
    said = json.dumps(connect_health._state) + capsys.readouterr().err
    assert "[hidden:SHOP_TOKEN]" in said and VALUE not in said

    def listed(turn):
        token = turn_context.bind(turn)
        try:
            return "Shop" in mcp_hub._connections_json()
        finally:
            turn_context.reset(token)
    assert listed(OWNER) and not listed({**OWNER, "la_chu": False, "bot_id": "b1", "bot_full": True})


def test_the_background_refresh_builds_the_list_of_the_turn_that_asked(s, monkeypatch):
    """The refresh runs after that turn's request is over, where nobody's turn is bound any more."""
    _connected(s, monkeypatch)

    async def one_tool(_spec):
        return [{"name": "ping", "description": "ping", "inputSchema": {"type": "object"}}]
    monkeypatch.setattr(mcp_client.pool, "list_tools", one_tool)
    monkeypatch.setattr(mcp_hub, "_lazy_config", lambda: (False, 40, 8))
    monkeypatch.setattr(mcp_hub, "_cache", type(mcp_hub._cache)())

    async def go():
        token = turn_context.bind(OWNER)
        await mcp_hub.discover_all("full", str(s.work), include_plugins=False)
        (key, entry), = mcp_hub._cache.items()
        entry["ts"] -= mcp_hub._CACHE_TTL + 1
        await mcp_hub.discover_all("full", str(s.work), include_plugins=False)
        turn_context.reset(token)
        for _ in range(200):
            if key not in mcp_hub._refreshing:
                break
            await asyncio.sleep(0.01)
        return key, entry["ts"]
    key, old = asyncio.run(go())
    assert list(mcp_hub._cache) == [key] and mcp_hub._cache[key]["ts"] > old
    assert "Shop" in {r["conn"]["label"] for r in mcp_hub._cache[key]["route"].values() if r.get("conn")}


def test_with_the_hub_off_the_value_is_not_written_into_a_client_config(s, monkeypatch):
    _connected(s, monkeypatch)
    assert mcp_store.servers_for_client() == [] and mcp_store.config_path() is None and not mcp_store.CONFIG.exists()


# ---------------------------------------------------------------- logs and stored conversations


def test_a_saved_value_is_removed_from_logs_and_stored_text(s):
    s.box.save("MY_TOKEN", "q7w9e2r4t6y8u1i3")             # no prefix a general rule knows
    text = "the key is q7w9e2r4t6y8u1i3 here"
    assert "q7w9" not in secret_redact.redact_secrets(text)
    assert "q7w9" not in secret_redact.redact_answer(text)
    s.box.delete("MY_TOKEN")
    assert secret_redact.redact_secrets(text) == text


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
