"""English setup, mixed-language prompts and delayed reports. No external engines or deliveries."""
from _paths import ROOT
import asyncio
import importlib.util
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

base = Path(tempfile.mkdtemp())
for key in ("JAVIS_STATE_DIR", "BRAINS_DIR", "OBSIDIAN_VAULT_PATH", "BRAIN_PATH", "SOURCES_PATH", "JAVIS_SESSIONS_DB"):
    os.environ[key] = str(base / key)

from fastapi.testclient import TestClient
import agent_jobs
import main
import localefmt
import lang
import tasks
import test_kanban_hoi_dap as board

def test_setup_and_upgrade():
    cfg = {"locale": {"ui_lang": ""}}
    main._setup_profile(cfg, '{}')
    assert cfg["locale"]["ui_lang"] == "en"
    cfg = {"locale": {"ui_lang": "vi"}}
    main._setup_profile(cfg, '{}')
    assert cfg["locale"]["ui_lang"] == "vi"
    main._setup_profile(cfg, '{"ui_lang":"en"}')
    assert cfg["locale"]["ui_lang"] == "en"

def test_settings_and_background():
    client = TestClient(main.app, base_url="http://localhost")
    for choice, want in [("interface","en"), ("vi","vi"), ("auto",""), ("en","en")]:
        r = client.post("/settings", data={"section":"locale","data":'{"ui_lang":"en","output_language":"'+choice+'"}'})
        assert r.is_success
        assert client.get("/settings").json()["locale"].get("output_language") == choice
        assert main._background_lang_decision().capsule_lang == want
    assert client.post("/settings", data={"section":"locale","data":'{"output_language":"invalid"}'}).status_code == 400
    assert lang.resolve(turn_text="Reply in Vietnamese",reply_pref="en").lang == "vi"

def test_english_agent_and_limits(monkeypatch):
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang":"en"})
    d = main._agents_dir("brain")
    d.mkdir(parents=True,exist_ok=True)
    (d / "writer.md").write_text("---\nname: Writer\nrole: Editor\n---\nEdit drafts.",encoding="utf-8")
    p = main._agent_chat_prompt("brain","writer")
    assert "Bạn là agent" not in p and "Edit drafts" in p
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang":"vi", "output_language":"en"})
    assert "Bạn là agent" not in main._agent_chat_prompt("brain", "writer")
    assert main._background_agent_prompt("brain", "writer").count(lang.khoi_ngon_ngu(main._background_lang_decision())) == 1
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang":"en"})
    assert tasks._ten_goi_het_luot("unlisted") == "Subscription"
    text = agent_jobs.brief("Verify totals","Report errors","verify",{"id":"kanban:ab"})
    assert "Tiêu chí" not in text and agent_jobs.parse_brief(text) == {"kind":"verify","link":"kanban:ab"}
    assert agent_jobs.parse_brief("Loại việc: Kiểm chứng\nKiểm chứng cho: Item (kanban:ab)")["kind"] == "verify"
    msg = main._loi_het_luot_cua_buoc("You've hit your session limit · resets 12pm (UTC)", "", "claude", "Writer")
    assert "Writer" in msg and "limit" in msg.lower() and "Hết lượt" not in msg

def test_english_task_plugin(tmp_path,monkeypatch):
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang":"en"})
    spec = importlib.util.spec_from_file_location("task_plugin", ROOT/"system/plugins/javis-task/plugin.py")
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    f, brain = board._feature(tmp_path,None)
    monkeypatch.setattr(plugin,"_feature",lambda:(f,""))
    with patch.object(f,"enqueue",return_value="mock-id"):
        text = plugin._them({"title":"Check","mode":"suggest","chat_id":"web:test"},SimpleNamespace(vault_root=str(brain)))
    assert "mock-id" in text and "queued" in text.lower() and "việc" not in text

def test_worker_remembers_request(tmp_path,monkeypatch):
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang":"vi"})
    calls, report = board._sent()
    f, brain = board._feature(tmp_path,report)
    async def run():
        for language in ("en","vi"):
            tok = localefmt.dat_ngon_ngu_yeu_cau(language)
            try:
                tid = f.store.enqueue(str(brain),"Send "+language,"Send a quote",capability="external-write",
                                      execution_mode="auto",status="ready",chat_id="web:test")
            finally:
                localefmt.bo_ngon_ngu_yeu_cau(tok)
            task = f.store.claim(tid,"worker")
            await f._run_worker(task,"worker")
            assert localefmt.ngon_ngu_giao_dien() == "vi"
        await f.xa_het_bao()
    asyncio.run(run())
    assert len(calls) == 2
    english = next(c["text"] for c in calls if "Send en" in c["text"])
    assert "permission" in english and "Việc" not in english
    assert any("Việc" in c["text"] and "Send vi" in c["text"] for c in calls)

def test_english_report_with_vietnamese_interface(tmp_path, monkeypatch):
    locale = {"ui_lang": "vi", "output_language": "en"}
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: locale)
    calls, report = board._sent()
    f, brain = board._feature(tmp_path, report)
    tid = f.store.enqueue(str(brain), "Review", "Review", capability="files", status="ready",
                          chat_id="web:review", metadata={"handoff":["Sign the quote."]})
    locale["output_language"] = "vi"
    async def execute(task):
        assert main._background_lang_decision().capsule_lang == "en"
        return "Reviewed.", "", False, {}
    f._execute = execute
    asyncio.run(f._run_worker(f.store.claim(tid,"worker"), "worker"))
    assert "Left for you:" in calls[-1]["web"] and "Để lại" not in calls[-1]["web"]
    assert localefmt.output_language() == "vi"

def test_task_fallback():
    for goal,want in [("Send an email","external-write"), ("Research suppliers","research"),
                      ("Read my email","mcp-read"), ("Gửi email","external-write")]:
        assert tasks.TasksFeature._heuristic_spec(None,{"intent":goal})["capability"] == want

def test_bundled_skills():
    for file in (ROOT/".claude"/"skills").glob("*/SKILL.md"):
        body = file.read_text(encoding="utf-8")
        assert "Tên tiếng Việt" not in body and "response language" in body.lower(), file

def test_content_language_does_not_change_report():
    for text in ("Write a letter in Vietnamese", "Draft a reply in Vietnamese"):
        decision = lang.resolve(turn_text=text, reply_pref="en")
        assert decision.capsule_lang == "en", text
    assert lang.resolve(turn_text="In Vietnamese please", reply_pref="en").capsule_lang == "vi"

def test_english_tool_descriptions(tmp_path):
    import mcp_hub
    tools, _ = mcp_hub._builtin_tools("suggest", str(tmp_path), lang="en")
    descriptions = {t["name"]:t["description"] for t in tools}
    assert "Read" in descriptions["javis_read_file"]
    assert "Search" in descriptions["javis_web_search"]

def test_workflow_tool_language(monkeypatch):
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang": "en"})
    spec = importlib.util.spec_from_file_location("wf_plugin", ROOT/"system/plugins/javis-workflow/plugin.py")
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    monkeypatch.setattr(plugin.workflow_runs, "get_store", lambda: SimpleNamespace(gan_nhat=lambda *a, **kw: []))
    assert "No workflow" in plugin._liet_ke({}, SimpleNamespace(vault_root=str(base)))

def test_new_member_default_is_separate_from_preferences(monkeypatch):
    import accounts
    import user_prefs
    monkeypatch.setattr(main.cfgmod, "auth_enabled", lambda: True)
    accounts.create("newreader")
    accounts.forget()
    assert accounts.default_language("newreader") == "en"
    assert localefmt.job_languages("newreader") == {"interface":"en","output":"en"}
    user_prefs.update("newreader", {"ui_lang":"vi"})
    assert localefmt.job_languages("newreader") == {"interface":"vi","output":"vi"}
    assert "ui_lang" not in user_prefs.get("anotherreader")


def test_store_agent_and_workflow_language(monkeypatch):
    prefs = {"ui_lang": "en"}
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: prefs)
    agents, workflows = main._agents_dir("brain"), main._workflows_dir("brain")
    for folder in (agents, workflows):
        folder.mkdir(parents=True, exist_ok=True)
    (agents / "editor.md").write_text(
        "---\nname: Biên tập\nname_en: Editor\nrole: Đọc bản thảo\nrole_en: Read drafts\n---\nReview.",
        encoding="utf-8")
    (agents / "planner.md").write_text(
        "---\nname: Lập kế hoạch\nrole: Viết kế hoạch\nten_goc: Planner\n"
        "nguon: msitarzewski/agency-agents/planner.md\ndescription: Draft plans\n---\nPlan.",
        encoding="utf-8")
    (workflows / "review.md").write_text(
        "---\nname: Duyệt\nname_en: Review\ndescription: Đọc kỹ\ndescription_en: Read carefully\n---\n",
        encoding="utf-8")

    def entry(items, slug):
        return next(i for i in items if i["slug"] == slug)

    agent = entry(main.agents_index("brain", kem_prompt=False), "editor")
    assert (agent["name"], agent["role"]) == ("Editor", "Read drafts")
    imported = entry(main.agents_index("brain", kem_prompt=False), "planner")
    assert (imported["name"], imported["role"]) == ("Planner", "Draft plans")
    workflow = entry(main.workflows_index("brain"), "review")
    assert (workflow["name"], workflow["description"]) == ("Review", "Read carefully")
    asyncio.run(main.save_workflow("Review", "Read carefully", "[]", "active", "review", "brain", "Team"))
    prefs.update(ui_lang="vi", output_language="en")
    assert entry(main.agents_index("brain"), "editor")["name"] == "Biên tập"
    assert entry(main.agents_index("brain"), "planner")["name"] == "Lập kế hoạch"
    assert "**Editor**. Role: Read drafts" in main._agent_chat_prompt("brain", "editor")
    workflow = entry(main.workflows_index("brain"), "review")
    assert (workflow["name"], workflow["description"]) == ("Duyệt", "Đọc kỹ")
    prefs.update(ui_lang="en")
    asyncio.run(main.save_workflow("Custom", "Check", "[]", "active", "review", "brain", "Team"))
    assert entry(main.workflows_index("brain"), "review")["name"] == "Custom"


def test_workflow_save_after_locale_change(monkeypatch):
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang": "vi"})
    folder = main._workflows_dir("brain")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "bilingual.md"
    path.write_text("---\nname: Duyệt\nname_en: Review\ndescription: Đọc kỹ\ndescription_en: Read carefully\n---\n",
                    encoding="utf-8")
    # An English editor is still open after a second tab switches to Vietnamese.
    asyncio.run(main.save_workflow("Review", "Read carefully", "[]", "active", "bilingual", "brain", "Team"))
    data = main._read_md(path)[0]
    assert (data["name"], data["description"]) == ("Duyệt", "Đọc kỹ")
    assert (data["name_en"], data["description_en"]) == ("Review", "Read carefully")
    # A deliberate rename to the original name is different from an untouched field.
    asyncio.run(main.save_workflow("Duyệt", "Read carefully", "[]", "active", "bilingual", "brain", "Team",
                                   initial_name="Review", initial_description="Read carefully"))
    data = main._read_md(path)[0]
    assert "name_en" not in data and data["description_en"] == "Read carefully"


def test_imported_agent_custom_role_and_lookup(monkeypatch):
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang": "en"})
    folder = main._agents_dir("brain")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "curator.md").write_text(
        "---\nname: Người duyệt\nname_en: Curator Pro\nrole: Draft only. Never publish.\n"
        "updated: 2026-10-01\nnguon: msitarzewski/agency-agents/curator.md\nten_goc: Curator\n"
        "description: Publish posts\n---\nCheck the draft.", encoding="utf-8")
    prompt = main._agent_chat_prompt("brain", "curator")
    assert "Draft only. Never publish." in prompt and "Publish posts" not in prompt
    for lang_code in ("en", "vi"):
        monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang": lang_code})
        rows = main._tg_agent_rows("brain")
        for label in ("Người duyệt", "Curator Pro"):
            assert main._tg_agent_find(rows, label)[0]["slug"] == "curator"
            kind, hits, rest = main._tg_agent_mention("@" + label + " check", rows)
            assert kind == "agent" and hits[0]["slug"] == "curator" and rest == "check"
            assert main._project_agent_find("brain", label)[0] == "curator"
        rows.append({"slug": "another", "name": "Curator Pro"})
        assert main._tg_agent_mention("@Curator Pro check", rows)[0] == "ambiguous"


def test_agent_rename_to_translation(monkeypatch):
    monkeypatch.setattr(localefmt, "_cau_hinh", lambda: {"ui_lang": "en"})
    folder = main._agents_dir("brain")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "local-editor.md"
    path.write_text("---\nname: Biên tập\nname_en: Copy editor\nrole: Đọc\nrole_en: Read\n---\nReview.",
                    encoding="utf-8")
    result = asyncio.run(main.save_agent(name="Copy editor", role="Read", slug="local-editor", prompt="Review.",
                                         brain="brain", model="", model_provider="", skills="", group=None,
                                         avatar_shape=None, avatar_palette=None, avatar_color=None, avatar_eye=None,
                                         avatar_eye_color=None, avatar_eye_size=None, avatar_image=None, tags=None,
                                         initial_name="Biên tập", initial_role="Đọc"))
    assert result["ok"]
    data = main._read_md(path)[0]
    assert (data["name"], data["role"]) == ("Copy editor", "Read")
    assert "name_en" not in data and "role_en" not in data


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q", "-p", "no:cacheprovider"]))
