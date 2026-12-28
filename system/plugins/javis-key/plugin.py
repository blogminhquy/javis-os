"""Bundled plugin: tool `javis_key`, the owner's saved keys for every engine (server/key_box.py, key_run.py).

Coding often stops at "this needs a token". Pasting one into the chat puts it into the model's context, the stored
conversation and the logs. Here the model names the key, a box opens in the chat, the owner pastes the value there, and
the model works with the name alone:

- list: names of the saved keys.
- ask names=[...] why=...: open the box for the names that have no value yet. It does not wait: an engine cuts a tool
  call short after about a minute, and a person may take longer. Saving sends a message in the chat, which starts the
  next turn.
- run command=... keys=[...]: a shell command with those keys as environment variables, its output masked.
- job: the commands of `run` that are still going.

Who may call it is decided in key_box.caller from what the host knows about the turn, never from an argument.
"""
from __future__ import annotations

import asyncio

import key_box

SAVED_NEXT = (
    "After it is saved: use it in commands with op=run. If it belongs to a web service with an HTTP API or an MCP server, "
    "also connect that service once, so every chat can use it: javis_add_mcp op=find, then op=add with {{key:NAME}} "
    "where the key belongs. Work out the base URL, the way the key is sent, extra headers and a read-only test_path "
    "from the service's own documentation. The person only pastes the key.")


def _box():
    box = key_box.current()
    if box is None:
        raise key_box.KeyBoxError("The key box is not ready yet.")
    return box


def _listing(box) -> str:
    rows = box.views()
    if not rows:
        return "No key is saved yet. Ask for one with op=ask."
    lines = []
    for r in rows:
        extra = [r["note"]] if r["note"] else []
        if r["used_by"]:
            extra.append("connected: " + ", ".join(r["used_by"]))
        if not r["ok"]:
            extra.append("unreadable, ask again")
        lines.append(f"- {r['name']}" + (f" ({'; '.join(extra)})" if extra else ""))
    return "Saved keys (names only, the values are never shown):\n" + "\n".join(lines)


async def _ask(box, args, who) -> str:
    chat, sid = who.chat, who.sid
    names = key_box.names_of(args.get("names") or args.get("keys"))
    if not names:
        return "ERROR: names is missing, for example names=[\"OPENAI_API_KEY\"]."
    if not chat.startswith("web:"):
        missing = names if args.get("again") else box.values(names)[1]
        if not missing:
            return "Already saved: " + ", ".join(names) + ". Use op=run."
        return ("This chat is outside the Javis page, so no box can open here. Tell the person to open Javis, Apps page, "
                "\"Khoá riêng\" (Private keys), add " + ", ".join(missing) + " there and then write here again. "
                "They must not send the key in this chat.")
    ask = box.open_ask(sid, names, args.get("why"), bool(args.get("again")))
    if ask is None:
        return "Already saved: " + ", ".join(names) + ". Use op=run, or again=true when the service refused the key."
    await box.announce(ask["id"])
    return ("A box is open in this chat for: " + ", ".join(ask["names"]) + ". End your turn now with one short sentence "
            "that says what the key is for and where to get it. Do not wait, do not ask for the value in the chat. "
            "A message arrives here once it is saved. " + SAVED_NEXT)


def _roots(box, chat: str, sid: str, vault_root: str):
    """(working folders, why not)."""
    ctx = box.deps.workspace(sid, vault_root, chat) if box.deps.workspace else None
    if ctx is None or not ctx.workspace_roots:
        return [], "ERROR: this chat has no working folder."
    if ctx.permission_mode != "full":
        return [], "ERROR: running commands with a key needs the Full access level of this coding chat."
    return list(ctx.workspace_roots), ""


def _run(box, args, who, vault_root: str) -> str:
    import coding_checkpoint
    import coding_terminal
    import key_run
    names = key_box.names_of(args.get("keys") or args.get("names"))
    if not names:
        return "ERROR: keys is missing: the names of the saved keys this command needs."
    chat, sid, why = who.chat, who.sid, box.refusal(who, names)
    if why:
        return why
    values, missing = box.values(names)
    if missing:
        return "ERROR: no saved key named " + ", ".join(missing) + ". Ask for it with op=ask."
    roots, why = _roots(box, chat, sid, vault_root)
    if why:
        return why
    command = str(args.get("command") or "").strip()
    why = key_run.refusal(command, vault_root, roots)
    if why:
        return why
    warning = ""
    if not coding_terminal.la_chi_doc(command):
        warning = coding_checkpoint.tao_neu_can(sid, roots[0], "javis_key: " + command[:80])
        coding_checkpoint.ghi_nhan_hoat_dong(sid)
    box.used(who, names)
    out = key_run.run(command, values, box.masker(values), sid, roots, workdir=str(args.get("workdir") or ""),
                      brain_root=vault_root, chat_id=chat, background=bool(args.get("background")),
                      wait=args.get("timeout") or key_run.WAIT_S)
    return out + (f"\n{warning}" if warning else "")


async def _call(args, ctx) -> str:
    args = args or {}
    op = str(args.get("op") or "").strip().lower()
    vault_root = str(ctx.vault_root or "")
    who = key_box.caller()
    if who.why:
        return who.why
    try:
        box = _box()
        if op == "list":
            return await asyncio.to_thread(_listing, box)
        if op == "ask":
            return await _ask(box, args, who)
        if op == "run":
            return await asyncio.to_thread(_run, box, args, who, vault_root)
        if op == "job":
            import key_run
            return await asyncio.to_thread(key_run.manage, args.get("action") or "list", who.sid,
                                           str(args.get("process_id") or ""), args.get("offset") or 0,
                                           args.get("limit") or 0, args.get("timeout") or 0)
    except key_box.KeyBoxError as e:
        return f"ERROR: {e}"
    return "ERROR: op must be list, ask, run or job."


def register(ctx):
    ctx.register_tool(
        "javis_key",
        "The owner's saved keys and tokens. Use it whenever work needs an API key, token, password or secret environment "
        "variable: never ask for one in the chat and never tell the person to paste it there. You see names only. "
        "op=list: saved names. op=ask names=[\"CLOUDFLARE_API_TOKEN\"] why=\"one short reason\": opens a box in the chat "
        "for the person, then end your turn (again=true asks for a new value when the service refused the old one). "
        "op=run command=... keys=[names]: runs a shell command in the working folder with those keys as environment "
        "variables ($NAME); the output hides their values, so do not print them or write them into files. "
        "background=true for servers. op=job action=list|log|wait|kill process_id=...: commands still running. "
        "To connect a service with a saved key, pass {{key:NAME}} as the value in javis_add_mcp.",
        _call,
        schema={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["list", "ask", "run", "job"]},
                "names": {"type": "array", "items": {"type": "string"},
                          "description": "op=ask: environment variable names, as the program expects them"},
                "why": {"type": "string", "description": "op=ask: what it is for and which rights it needs, in the "
                                                          "person's language"},
                "again": {"type": "boolean"},
                "command": {"type": "string"},
                "keys": {"type": "array", "items": {"type": "string"}, "description": "op=run: names of saved keys"},
                "workdir": {"type": "string"},
                "background": {"type": "boolean"},
                "timeout": {"type": "number", "description": "Seconds to wait, at most 45"},
                "action": {"type": "string", "enum": ["list", "poll", "log", "wait", "kill"]},
                "process_id": {"type": "string"},
                "offset": {"type": "integer"},
                "limit": {"type": "integer"},
            },
            "required": ["op"],
        },
        min_mode="readonly",
        op_modes={"list": "readonly", "ask": "safe", "run": "full", "job": "full"},
        emoji="🔑",
    )
