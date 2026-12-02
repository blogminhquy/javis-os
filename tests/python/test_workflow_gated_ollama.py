"""A gated background workflow step of an agent set to Ollama runs on Ollama, with only the step's tools (issue #1955).

    python tests/run.py workflow_gated_ollama      (no network: Ollama and the hub are faked)

Issue #1955: in an auto-mode (gated) workflow, `_workflow_agent_helpers._mk` built a Claude Code engine for an agent set
to `ollama-local`, so the step ran on Claude with the Ollama model dropped. Now, like the ChatGPT branch:
  - the step runs on Ollama (local or cloud), at the run's level, with no terminal;
  - the hub answers only the step's own tools by name (Read -> javis_read_file, a granted plugin tool by its name);
  - there is no fallback chain: Ollama not set up or unreachable fails the step with its own error, never Claude;
  - a grant the list cannot express refuses the step instead of widening it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-wf-gated-ollama-"))

import aux_engine  # noqa: E402
import engine  # noqa: E402
import main  # noqa: E402
import mcp_hub  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(extra)[:300]}]" if not cond and extra else ""))
    if not cond:
        fails.append(name)


saved = {}


def patch(obj, name, value):
    saved.setdefault((id(obj), name), (obj, name, getattr(obj, name)))
    setattr(obj, name, value)


BRAIN = Path(tempfile.mkdtemp(prefix="javis-wf-gated-ollama-brain-")).resolve()
settings = {"model": {"ollama_local_endpoint": "http://127.0.0.1:11434", "ollama_key": "ok-test"}}
seen = {}


def no_claude(*a, **k):
    raise AssertionError("Claude fallback")


async def fake_discover(mode="full", vault_root=None, tool_allowlist=None, **kw):
    seen["discover"] = {"mode": mode, "allow": tool_allowlist}
    return [{"type": "function", "function": {"name": n, "parameters": {}}} for n in (tool_allowlist or [])], {}


def fake_ollama(api_key, model, messages, reasoning, tools, route, *a, **k):
    seen["call"] = {"model": model, "tools": [t["function"]["name"] for t in tools]}

    async def gen():
        yield {"type": "text", "content": "done"}
    return gen()


async def collect(e, prompt="go"):
    out = []
    async for ev in e.query(prompt):
        out.append(ev)
    return out

try:
    patch(main.cfgmod, "read_settings", lambda: settings)
    patch(aux_engine.cfgmod, "read_settings", lambda: settings)
    patch(main, "claude_engine", no_claude)
    patch(mcp_hub, "discover_all", fake_discover)
    patch(engine, "ollama_local_chat_with_mcp", fake_ollama)
    patch(engine, "ollama_chat_with_mcp", fake_ollama)
    patch(engine, "chay_trong_phien_coding", lambda f: f())

    mk = main._workflow_agent_helpers(str(BRAIN), ["Read", "Write"], mode="auto")[0]
    e = mk("You are the writer.", model="qwen3-coder", provider="ollama-local", extra_tools=["javis_generate_image"])
    check("the gated step is built on Ollama, not Claude Code", isinstance(e, aux_engine._ApiAuxEngine)
          and e.provider == "ollama-local" and e.model == "qwen3-coder", type(e).__name__)
    check("at the run's level, with no terminal", e.javis_mode == "auto" and e.terminal is False)
    check("the hub answers only the step's tools, by name",
          e.tool_allowlist == ["javis_generate_image", "javis_read_file", "javis_write_file"], e.tool_allowlist)
    out = asyncio.run(collect(e))
    check("the turn asks the hub with that list", (seen.get("discover") or {}).get("allow") == e.tool_allowlist
          and (seen.get("discover") or {}).get("mode") == "auto", seen.get("discover"))
    check("Ollama runs it with exactly those tools", (seen.get("call") or {}).get("tools") == e.tool_allowlist
          and any(ev.get("content") == "done" for ev in out), (seen.get("call"), out))

    # Ollama Cloud too.
    e2 = mk("x", model="gpt-oss:120b", provider="ollama")
    check("Ollama Cloud: on Ollama as well", isinstance(e2, aux_engine._ApiAuxEngine) and e2.provider == "ollama")

    # Fail closed: Ollama not set up -> the step's own error, no Claude.
    settings["model"].pop("ollama_local_endpoint")
    e3 = mk("x", model="qwen3-coder", provider="ollama-local")
    out3 = asyncio.run(collect(e3))
    check("Ollama not set up: the step fails with its own error, never on Claude",
          out3 and out3[0].get("type") == "error", out3)
    settings["model"]["ollama_local_endpoint"] = "http://127.0.0.1:11434"

    # A grant the list cannot express refuses the step.
    mk2 = main._workflow_agent_helpers(str(BRAIN), ["Read", "Bash"], mode="auto")[0]
    e4 = mk2("x", model="qwen3-coder", provider="ollama-local")
    out4 = asyncio.run(collect(e4))
    check("a grant the list cannot express refuses the step", e4.refuse and out4 and out4[0].get("type") == "error"
          and e4.tool_allowlist == [], (e4.refuse, out4))

    # Ungated runs and other providers are unchanged: an ungated Ollama step still goes through aux_engine.swap.
    src = (SERVER / "main.py").read_text(encoding="utf-8")
    check("only gated Ollama steps take the new branch",
          'if prov in ("ollama", "ollama-local") and tools is not None:' in src)
finally:
    for obj, name, value in saved.values():
        setattr(obj, name, value)

if fails:
    print(f"\nFAIL - test_workflow_gated_ollama: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_workflow_gated_ollama: all pass")
