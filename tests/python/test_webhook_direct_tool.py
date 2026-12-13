"""#2103: a webhook can run one tool directly, with no AI, and a plugin can call another tool (ctx.call_tool).

    python tests/run.py webhook_direct_tool      (no network, no model: the hub is a fake)

What is proven here:
  1. a hook whose target is "tool" runs that tool once per event through the hub dispatcher, at the hook's level, with
     its JSON template filled value by value: no model call, no approval wait, not counted against the AI budget (a
     budget of 0 still runs it), the tool's answer in the run log;
  2. the substitution is JSON-safe: event text stays inside its value (quotes and braces included, and an old-style
     `{name}` inside the data is not read again), `{{payload}}` alone is the whole object, an object inside text is
     JSON, a missing field stops the call;
  3. the level: the hub gets the hook's level, a tool the hub does not list at that level is refused when saving, and
     a hub refusal at run time blocks the delivery;
  4. the routes: the tool picker, "Try with sample data" from a pasted payload or the last event, and a real run;
  5. plugins: ctx.call_tool goes to the hub at the run's level capped by what the running tool or handler declared,
     refuses names the hub does not list, stops a loop, and works from a sync webhook handler's thread.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-wh-tool-")
os.environ["JAVIS_NO_REAL_JUDGE_ENGINE"] = "1"
os.environ["JAVIS_WH_NO_NETWORK"] = "1"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import webhook_actions as wa  # noqa: E402
import webhook_rules as wr  # noqa: E402
import webhook_triggers as wt  # noqa: E402

fails = []


def check(name, cond, them=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(them)[:600] + "]") if them and not cond else ""))
    if not cond:
        fails.append(name)


FEAT = Path(tempfile.mkdtemp(prefix="tool-feat-"))
calls_ai, sent, tool_calls = [], [], []
answer = {"v": "Đã gửi vào nhóm Zalo"}
SPEC_REPLY = {"fn": "inbox_reply", "description": "Reply to a customer chat.\n  Any channel.",
              "schema": {"type": "object", "properties": {"conversation_id": {"type": "integer"},
                                                          "text": {"type": "string"}},
                         "required": ["conversation_id", "text"]}}
SPEC_READ = {"fn": "pos_orders", "description": "Read orders.", "schema": {}}


async def run_task(brain, text, level):
    calls_ai.append(level)
    return "ok", ""


async def no_wf(*a, **k):
    calls_ai.append("wf")
    return "", "", False


async def send(chat_id, text, **kw):
    sent.append(text)
    return True, ""


async def call_tool(brain, level, name, args):
    tool_calls.append({"brain": brain, "level": level, "name": name, "args": args})
    if level == "suggest" and name == "inbox_reply":
        return "ERROR: tool 'inbox_reply' bị chặn: loop/chạy nền đang ở chế độ giới hạn"
    return answer["v"]


async def list_tools(brain, level):
    # The hub hides a sending tool at the read-only level.
    return [SPEC_READ] if level == "suggest" else [SPEC_REPLY, SPEC_READ]


def make(**kw):
    deps = dict(state_dir=lambda: FEAT, run_task=run_task, run_workflow=no_wf, send=send, base_url=lambda _r: "",
                workflow_exists=lambda b, s: True, call_tool=call_tool, list_tools=list_tools,
                resolve=lambda h: ["93.184.216.34"])
    deps.update(kw)
    return wt.WebhookFeature(wt.WebhookDeps(**deps))


TEMPLATE = {"conversation_id": 7,
            "text": "{{payload.monitor.name}} is {{payload.heartbeat.status}}: {{payload.msg}}",
            "raw": "{{payload}}",
            "meta": {"time": "{{payload.heartbeat.time}}", "list": ["{{payload.monitor}}", 2],
                     "inline": "monitor={{payload.monitor}}"}}
EVENT = {"monitor": {"name": "Shop", "url": "https://shop.vn"}, "heartbeat": {"status": "DOWN", "time": "10:01"},
         "msg": 'broke "}, "evil": true, {{payload}} {phone}'}


async def main():
    f = make()
    st = f.store()

    # ---- 1. runs the tool once, no model, not in the AI budget ----
    h, tok, err = f.create("/b1", name="Kuma", target="tool", tool="inbox_reply", tool_args=TEMPLATE, level="full",
                           ai_per_hour=0, rules={"mapping": {"phone": "msg"}})
    check("a hook can be created with target tool", not err and h["target"] == "tool" and h["tool"] == "inbox_reply", err)
    check("a hook that runs a tool directly starts with notices for errors only (no AI report per event)",
          h.get("notify") == "errors_only", h.get("notify"))
    code, r = await f.accept(h["id"], tok, json.dumps(EVENT).encode(), "application/json", "")
    await f.wait_idle()
    ev = st.get(r["event_id"])
    b = ev["branches"][0]
    check("the event runs the tool once through the dispatcher at the hook's level, in its brain",
          code == 202 and len(tool_calls) == 1 and tool_calls[0]["name"] == "inbox_reply"
          and tool_calls[0]["level"] == "full" and tool_calls[0]["brain"] == "/b1", (code, tool_calls))
    check("no model is called and the AI budget of 0 does not hold it back", not calls_ai and ev["status"] == "done"
          and b["kind"] == "tool" and b["status"] == "completed", (calls_ai, ev["status"], b))
    check("no approval wait for the hook's own tool", b["status"] != "approval" and not b.get("approved_at"))
    view = f.view(f._find_hook(h["id"]))
    check("the run log keeps the tool's answer as the result", "Đã gửi vào nhóm Zalo" in view["history"][0]["result"]
          and b.get("result") == "Đã gửi vào nhóm Zalo", (view["history"], b))
    check("the hook's view carries its tool and template for the edit form",
          view["tool"] == "inbox_reply" and view["tool_args"] == TEMPLATE)
    check("no AI run is recorded", st.ai_runs_since(h["id"], 0) == 0)

    # ---- 2. JSON-safe substitution ----
    args = tool_calls[0]["args"]
    check("event text goes in as a string value, quotes and braces included, and is never read as a template again",
          args["text"] == 'Shop is DOWN: broke "}, "evil": true, {{payload}} {phone}' and "evil" not in args, args)
    check("{{payload}} alone is the whole event as an object", args["raw"] == EVENT, args.get("raw"))
    check("nested values of the template are filled too; a whole {{payload.x}} keeps its type",
          args["meta"]["time"] == "10:01" and args["meta"]["list"] == [EVENT["monitor"], 2], args.get("meta"))
    check("an object inside text is written as compact JSON",
          args["meta"]["inline"] == "monitor=" + json.dumps(EVENT["monitor"], ensure_ascii=False, separators=(",", ":")))
    check("a number stays a number", args["conversation_id"] == 7)
    tool_calls.clear()
    code, r2 = await f.accept(h["id"], tok, json.dumps({"monitor": {"name": "X"}}).encode(), "application/json", "")
    await f.wait_idle()
    b2 = st.get(r2["event_id"])["branches"][0]
    check("a field the template needs is missing: the tool is not called", not tool_calls and b2["status"] == "failed"
          and "is missing" in b2["detail"], b2)
    _, _, err = f.create("/b1", name="Bad", target="tool", tool="inbox_reply", tool_args='{"text": "{{secret.x}}"}')
    check("a template may only read payload, fields, event and delivery", "secret" in err, err)
    _, _, err = f.create("/b1", name="Bad2", target="tool", tool="inbox_reply", tool_args="{not json")
    check("arguments that are not JSON are refused", "JSON" in err, err)
    _, _, err = f.create("/b1", name="Bad3", target="tool", tool="javis_run_tool", tool_args={})
    check("a meta tool cannot be named", bool(err), err)
    _, _, err = f.create("/b1", name="Bad4", target="tool", tool="", tool_args={})
    check("a tool must be chosen", bool(err), err)

    # ---- 3. the level ----
    f.update(h["id"], {"level": "suggest"})
    tool_calls.clear()
    code, r3 = await f.accept(h["id"], tok, json.dumps(EVENT).encode(), "application/json", "")
    await f.wait_idle()
    b3 = st.get(r3["event_id"])["branches"][0]
    check("a read-only hook hands the hub its read-only level, and the hub's refusal blocks the delivery",
          tool_calls and tool_calls[0]["level"] == "suggest" and b3["status"] == "blocked", (tool_calls, b3))
    f.update(h["id"], {"level": "full"})
    await f.wait_idle()                  # a delivery blocked by the level runs again once the level allows it

    from fastapi import FastAPI
    import httpx
    app = FastAPI()
    app.include_router(f.router)
    cl = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
    rr = await cl.post("/webhooks", json={"name": "Ro", "brain": "/b1", "target": "tool", "tool": "inbox_reply",
                                          "tool_args": {"text": "x"}, "level": "suggest"})
    check("saving a read-only hook with a tool the hub does not list at that level is refused",
          rr.status_code == 400 and "inbox_reply" in rr.json()["error"], rr.text)
    rr = await cl.post("/webhooks/update", json={"id": h["id"], "level": "suggest"})
    check("lowering the level below what the chosen tool needs is refused too", rr.status_code == 400, rr.text)
    rr = await cl.post("/webhooks", json={"name": "Ok", "brain": "/b1", "target": "tool", "tool": "pos_orders",
                                          "tool_args": {}, "level": "suggest"})
    check("a tool the hub lists at that level is accepted", rr.status_code == 200 and rr.json()["ok"], rr.text)
    empty_id = rr.json()["hook"]["id"]

    # ---- 4. routes: picker and try ----
    rr = await cl.get("/webhooks/tools", params={"brain": "/b1", "level": "full"})
    tools = rr.json().get("tools") or []
    reply = next((t for t in tools if t["name"] == "inbox_reply"), {})
    check("the picker lists the hub's tools with a short description and the parameters",
          rr.status_code == 200 and reply.get("description") == "Reply to a customer chat. Any channel."
          and {"name": "text", "type": "string", "required": True} in reply.get("params", []), rr.text)
    rr = await cl.get("/webhooks/tools", params={"brain": "/b1", "level": "suggest"})
    check("the picker follows the level", [t["name"] for t in rr.json()["tools"]] == ["pos_orders"], rr.text)
    tool_calls.clear()
    rr = await cl.post("/webhooks/tool_try", json={"id": h["id"], "tool": "inbox_reply", "tool_args": TEMPLATE,
                                                   "payload": json.dumps(EVENT)})
    j = rr.json()
    check("try with pasted data fills the arguments and runs nothing", j.get("ok") and j["source"] == "pasted"
          and j["args"]["text"].startswith("Shop is DOWN") and not tool_calls and "status" not in j, j)
    rr = await cl.post("/webhooks/tool_try", json={"id": h["id"], "tool": "inbox_reply", "tool_args": TEMPLATE})
    j = rr.json()
    check("try with no pasted data uses the hook's last stored event", j.get("ok") and j["source"] == "last"
          and j["args"]["text"].startswith("Shop is DOWN") and not tool_calls, j)
    check("reading a stored event back is recorded", any(a["action"] == "tool_try" for a in st.audit_rows(h["id"])))
    rr = await cl.post("/webhooks/tool_try", json={"id": h["id"], "tool": "inbox_reply", "tool_args": TEMPLATE,
                                                   "run": True})
    j = rr.json()
    check("Run it: the tool really runs through the hub at the hook's level and its answer is shown",
          j.get("status") == "completed" and j.get("result") == "Đã gửi vào nhóm Zalo" and len(tool_calls) == 1
          and tool_calls[0]["level"] == "full", (len(tool_calls), [(t["level"], t["name"]) for t in tool_calls]))
    rr = await cl.post("/webhooks/tool_try", json={"id": h["id"], "tool": "inbox_reply", "tool_args": TEMPLATE,
                                                   "run": True, "level": "suggest"})
    j = rr.json()
    check("Run it at a level where the hub does not list the tool: blocked, not called",
          j.get("status") == "blocked" and len(tool_calls) == 1, j)
    rr = await cl.post("/webhooks/tool_try", json={"id": empty_id, "tool": "pos_orders", "tool_args": {}})
    check("a hook with no event yet asks for sample data", rr.json().get("error") == "no_sample", rr.text)
    rr = await cl.post("/webhooks/tool_try", json={"brain": "/b1", "tool": "inbox_reply",
                                                   "tool_args": {"text": "{{payload.nope}}"}, "payload": "{}"})
    check("try names the missing field", rr.json().get("ok") is False and "nope" in rr.json().get("error", ""), rr.text)

    # Switching back to a written job: the AI path and its budget (0 here) apply again; the tool does not run.
    calls_ai.clear()
    tool_calls.clear()
    f.update(h["id"], {"target": "task", "text": "Báo nhóm"})
    code, r4 = await f.accept(h["id"], tok, json.dumps(EVENT).encode(), "application/json", "")
    await f.wait_idle()
    e4 = st.get(r4["event_id"])
    check("a hook switched back to a written job is an AI run again, held by the same budget of 0 the tool ignored",
          not calls_ai and not tool_calls and e4["branches"][0]["kind"] == "ai" and "AI budget" in e4["error"],
          (calls_ai, tool_calls, e4["branches"]))
    f.update(h["id"], {"ai_per_hour": 5})
    await f.wait_idle()
    check("...and with a budget the AI runs, not the tool", calls_ai == ["full"] and not tool_calls, (calls_ai, tool_calls))


# ---- 5. plugins: ctx.call_tool ----
hub_calls = []


async def fake_discover(mode, vault_root=None, include_plugins=True, tool_allowlist=None, for_bot=False, **kw):
    hub_calls.append({"mode": mode, "allow": tool_allowlist, "bot": for_bot})

    async def inner(args):
        return f"sent {args.get('text')}"
    return [], {"inner_send": {"call": inner}}


async def fake_call_route(route, name, args):
    ent = route.get(name)
    return await ent["call"](args) if ent else f"ERROR: tool '{name}' không tồn tại"


sys.modules["mcp_hub"] = types.SimpleNamespace(discover_all=fake_discover)
sys.modules["mcp_client"] = types.SimpleNamespace(call_route=fake_call_route)

import plugins_host  # noqa: E402
import plugin_tool_calls  # noqa: E402


async def plugins():
    ctx = plugins_host.PluginContext("demo", "user", Path(tempfile.mkdtemp()), "/b1")

    async def outer(args, c):
        return await c.call_tool(args.get("name", "inner_send"), {"text": "hi"})

    ctx.register_tool("ro_tool", "reads", outer, min_mode="readonly")
    ctx.register_tool("safe_tool", "writes", outer, min_mode="safe")
    ro, safe = ctx._tools

    hub_calls.clear()
    out = await plugins_host._make_call(ro, ctx, "full")({})
    check("a plugin tool that declared readonly calls other tools at the read-only level, even in a full session",
          out == "sent hi" and hub_calls[-1]["mode"] == "suggest" and hub_calls[-1]["allow"] == ("*",), hub_calls)
    await plugins_host._make_call(safe, ctx, "full")({})
    check("a plugin tool that declared safe calls at the file-write level", hub_calls[-1]["mode"] == "auto", hub_calls)
    await plugins_host._make_call(safe, ctx, "suggest")({})
    check("a session below what the tool declared: the plugin gate refuses before any nested call",
          hub_calls[-1]["mode"] == "auto" and len(hub_calls) == 2, hub_calls)
    await plugins_host._make_call(ro, ctx, "suggest")({})
    check("a read-only session keeps the nested call read-only", hub_calls[-1]["mode"] == "suggest", hub_calls)
    out = await plugins_host._make_call(ro, ctx, "full")({"name": "not_listed"})
    check("a name the hub does not list is refused", out.startswith("ERROR") and "not_listed" in out, out)
    out = await plugins_host._make_call(ro, ctx, "full")({"name": "javis_run_tool"})
    check("the lazy meta tools cannot be named", out.startswith("ERROR"), out)
    out = await ctx.call_tool("inner_send", {"text": "x"})
    check("outside a tool or handler call the level is read-only", out == "sent x" and hub_calls[-1]["mode"] == "suggest")

    async def loop_tool(args, c):
        return await c.call_tool("loop_tool", {})

    async def disc_loop(mode, vault_root=None, **kw):
        return [], {"loop_tool": {"call": plugins_host._make_call(ctx._tools[-1], ctx, mode)}}
    ctx.register_tool("loop_tool", "loops", loop_tool, min_mode="full")
    sys.modules["mcp_hub"].discover_all = disc_loop
    out = await plugins_host._make_call(ctx._tools[-1], ctx, "full")({})
    check("a tool that calls itself stops at the depth limit", "nested" in out, out)
    sys.modules["mcp_hub"].discover_all = fake_discover

    # A gated Team step keeps its gated hub level for nested calls: the step's approval gate decides each outside
    # action. Before this the plugin's nested call ran at `auto`, where a write passed without the owner's approval.
    for declared, want in (("full", "gated"), ("safe", "suggest"), ("readonly", "suggest")):
        hub_calls.clear()
        tok = plugin_tool_calls.bind("gated", declared)
        try:
            out = await plugin_tool_calls.call("inner_send", {"text": "g"}, "/b1")
        finally:
            plugin_tool_calls.reset(tok)
        check(f"a gated step: a nested call of a plugin that declared {declared} runs at hub level {want}",
              out == "sent g" and hub_calls[-1]["mode"] == want, (out, hub_calls))
    hub_calls.clear()
    out = await plugins_host._make_call(ro, ctx, "gated")({})
    check("a gated step: a read-only plugin tool runs, its nested calls only read",
          out == "sent hi" and hub_calls[-1]["mode"] == "suggest", (out, hub_calls))
    hub_calls.clear()
    tok = plugin_tool_calls.bind("gated", "full")
    inner_tok = plugin_tool_calls.bind("full", "full")      # a plugin tool reached from inside the gated call
    try:
        await plugin_tool_calls.call("inner_send", {"text": "g"}, "/b1")
    finally:
        plugin_tool_calls.reset(inner_tok)
        plugin_tool_calls.reset(tok)
    check("a gated step: a call nested one level deeper stays gated", hub_calls[-1]["mode"] == "gated", hub_calls)

    # Inside a model's turn (a bot's, here) the plugin still reads the tool's own result: no view made for a model, no
    # DELIVERY line, and the nested send is not stored as the bot turn's own send.
    import send_receipt
    import time
    import tool_result_shaper
    import turn_context
    seen = []

    async def disc_send(mode, vault_root=None, **kw):
        hub_calls.append({"mode": mode})

        async def inner(args):
            seen.append(tool_result_shaper.audience())
            return '{"success": true, "messageId": "m-1"}'
        return [], {"inner_send": {"call": send_receipt.wrap(inner, "inner_send")}}
    sys.modules["mcp_hub"].discover_all = disc_send
    t0 = time.time()
    ttok = turn_context.bind(dict(turn_context.make("zalo_personal", "u1", "private", "c1"), bot_id="bot1"))
    try:
        with tool_result_shaper.for_model():
            out = await plugins_host._make_call(safe, ctx, "full")({})
            still_model = tool_result_shaper.audience() == "model"
    finally:
        turn_context.reset(ttok)
    sys.modules["mcp_hub"].discover_all = fake_discover
    check("in a model's turn a nested call reads the tool's own result, with no DELIVERY line",
          out == '{"success": true, "messageId": "m-1"}' and seen == [""] and still_model, (out, seen))
    check("a nested send is not stored as the bot turn's own send", send_receipt.take("bot1", "c1", t0) == [])

    # A webhook event handler: the hook's level capped by the handler's min_mode, sync handlers included.
    def sync_handler(env, c):
        return {"status": "completed", "detail": c.call_tool_sync("inner_send", {"text": "from thread"})}

    async def async_handler(env, c):
        return {"status": "completed", "detail": await c.call_tool("inner_send", {"text": "from async"})}
    base = {"delivery_id": "dlv_1", "event_id": "ev_1", "hook_id": "wh_1", "action_id": "p", "received_at": 0,
            "brain": "/b1"}
    for h, want, lvl in ((sync_handler, "sent from thread", "safe"), (async_handler, "sent from async", "readonly")):
        hub_calls.clear()
        found = {"handler": h, "ctx": ctx, "min_mode": lvl, "schema": None, "ai": False, "idempotent": True}
        o = await wa.run_plugin({"id": "p", "kind": "plugin", "plugin": "demo", "handler": "x"}, base, found, "full")
        check(f"a webhook handler ({'sync' if h is sync_handler else 'async'}) calls tools at the hook's level capped "
              "by its min_mode", o.status == "completed" and o.detail == want
              and hub_calls[-1]["mode"] == plugin_tool_calls._HUB_MODE[lvl], (o, hub_calls))
    check("no level is left bound after the calls", plugin_tool_calls._RUN.get() is None)


asyncio.run(main())
asyncio.run(plugins())

# The rendering on its own: a template is parsed JSON, the data only ever a value.
ctx = {"payload": {"q": '"}]', "o": {"a": 1}}, "fields": {"phone": "0912"}, "event": {"id": "e"}, "delivery": {"id": "d"}}
check("render_tree: data that looks like JSON stays one string value",
      wr.render_tree({"a": ["{{payload.q}}", {"b": "x {{payload.q}}"}]}, ctx) == {"a": ['"}]', {"b": 'x "}]'}]})
check("the older {name} form still reads a mapped field written in the template",
      wr.render_value("tel {phone}", ctx) == "tel 0912")

if fails:
    print(f"\nFAIL - test_webhook_direct_tool: {len(fails)} lỗi")
    sys.exit(1)
print("\nOK - test_webhook_direct_tool: tất cả pass")
