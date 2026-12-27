"""A bot reads its Agent's documents, never the whole brain (owner, 2026-11-09).

    python tests/run.py bot_agent_docs      (no network)

Before, a bot's documents were every .md/.txt file of its brain (minus the operating folders), so a bot running on the
owner's main brain could quote any private note to a customer, and every question walked the whole brain. Now: the
files listed in the Documents section of the bot's Agent, the chat-scoped folder `rieng-theo-nhom/`, and the Google
files linked from the Agent (unchanged). No bot on the turn, no Agent, or an Agent with no file: no shared document."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import unicodedata
from pathlib import Path

import chatbot_doc_tools
import chatbot_grounding as G
import chatbot_runtime
import turn_context


def _brain(tmp_path: Path) -> Path:
    files = {
        "sources/bang-gia.md": "# Bảng giá\nNước mắm 40 độ giá 120 nghìn một chai.\n",
        "sources/doi-tra.md": "# Đổi trả\nĐổi trả trong 7 ngày.\n",
        "01 - Daily Log/2026-11-09.md": "# Nhật ký\nDoanh thu hôm nay 9 triệu, khách VIP tên Lan.\n",
        "wiki/chien-luoc.md": "---\nchat_scope: 999\n---\n# Chiến lược giá\nGiá vốn chai 40 độ 55 nghìn.\n",
        "memory/facts/x.md": "# Ký ức\nbí mật\n",
        "rieng-theo-nhom/42/hop-dong.md": "# Hợp đồng\nKhách 42 đặt cọc 2 triệu.\n",
        "outside.md": "# Ngoài\nkhông được thấy\n",
    }
    for rel, text in files.items():
        p = tmp_path / "brain" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path / "brain"


PINNED = ("sources/bang-gia.md", "sources/doi-tra.md", "memory/facts/x.md", "../escape.md", "wiki/chien-luoc.md")


def test_only_the_agent_files_and_the_scoped_folder_are_documents(tmp_path):
    r = _brain(tmp_path)
    (tmp_path / "escape.md").write_text("# Thoát\nngoài brain\n", encoding="utf-8")
    shared = G.ds_tai_lieu(r, None, PINNED)
    # memory/ stays an operating folder even when listed; `..` never leaves the brain; a pinned `chat_scope` file
    # stays private to its chat.
    assert shared == ["sources/bang-gia.md", "sources/doi-tra.md"]
    assert G.ds_tai_lieu(r, "42", PINNED) == shared + ["rieng-theo-nhom/42/hop-dong.md"]
    assert G.ds_tai_lieu(r, "999", PINNED) == shared + ["wiki/chien-luoc.md"]
    whole = G.ds_tai_lieu(r, None)          # None: the old whole-brain set, for callers outside a bot
    assert "01 - Daily Log/2026-11-09.md" in whole and "outside.md" in whole


def test_search_never_reaches_a_note_that_is_not_the_agents(tmp_path):
    r = _brain(tmp_path)
    G.xoa_cache()
    assert G.thu_thap(r, "doanh thu hôm nay khách VIP", files=PINNED)["co"] is False
    assert G.thu_thap(r, "doanh thu hôm nay khách VIP")["co"] is True          # whole brain would have answered
    hit = G.thu_thap(r, "giá nước mắm 40 độ một chai", files=PINNED)
    assert hit["co"] and hit["nguon"] == ["sources/bang-gia.md"]
    assert G.thu_thap(r, "đặt cọc hợp đồng", chat_id="42", files=PINNED)["co"] is True
    assert G.thu_thap(r, "đặt cọc hợp đồng", chat_id="7", files=PINNED)["co"] is False
    assert G.ds_tai_lieu(r, None, ()) == []                                   # no Agent document: nothing shared


def test_bot_doc_files_reads_the_agent_documents_section(tmp_path, monkeypatch):
    r = _brain(tmp_path)
    meta = {"assets": {"files": [{"id": "1", "path": "sources/bang-gia.md"},
                                 {"id": "2", "path": "../../etc/passwd"},
                                 {"id": "3", "path": "sources/doi-tra.md", "pinned": True}]}}
    monkeypatch.setitem(chatbot_runtime._deps, "read_agent", lambda brain, slug: (meta, ""))
    monkeypatch.setitem(chatbot_runtime._deps, "brain_root", lambda brain: str(r))
    cfg = {"id": "b1", "brain": "brain", "agent": {"brain": "brain", "slug": "ban-hang"}}
    assert sorted(chatbot_runtime.bot_doc_files(cfg)) == ["sources/bang-gia.md", "sources/doi-tra.md"]
    assert chatbot_runtime.bot_doc_files({"id": "b2", "brain": "brain"}) == ()      # no Agent: no document


def test_doc_tools_read_the_bot_of_the_turn_and_fail_closed_without_one(tmp_path, monkeypatch):
    r = _brain(tmp_path)
    G.xoa_cache()
    _tools, route = chatbot_doc_tools.build(r)
    partners_seen = []

    def files_of(bot_id, partner=""):
        partners_seen.append(partner)
        return ("sources/bang-gia.md",) if bot_id == "b1" else ()
    monkeypatch.setattr(chatbot_runtime, "bot_doc_files_by_id", files_of)

    def call(name, args, bot_id, partner=""):
        turn = turn_context.make("zalo_personal", chat_id="5")
        if bot_id:
            turn["bot_id"] = bot_id
        if partner:
            turn["bot_partner"] = partner
        tok = turn_context.bind(turn)
        try:
            return asyncio.run(route[name]["call"](args))
        finally:
            turn_context.reset(tok)
    # A chat the owner handed to another partner reads that partner's documents.
    partners_seen.clear()
    assert "sources/bang-gia.md" in call("javis_docs_list", {}, "b1", partner="tu-van")
    assert partners_seen and set(partners_seen) == {"tu-van"}
    listed = call("javis_docs_list", {}, "b1")
    assert "sources/bang-gia.md" in listed and "doi-tra" not in listed and "Daily Log" not in listed
    assert "ERROR" in call("javis_docs_read", {"path": "01 - Daily Log/2026-11-09.md"}, "b1")
    assert "120 nghìn" in call("javis_docs_read", {"path": "sources/bang-gia.md"}, "b1")
    assert "chưa có tài liệu" in call("javis_docs_list", {}, "")
    assert "Không có đoạn" in call("javis_docs_search", {"query": "nước mắm giá"}, "")


def _search(tmp_path, monkeypatch, files, question):
    monkeypatch.setattr(chatbot_doc_tools, "turn_files", lambda: tuple(files))
    _, routes = chatbot_doc_tools.build(tmp_path)
    return asyncio.run(routes["javis_docs_search"]["call"]({"query": question}))


def test_doc_excerpt_keeps_matching_price_in_a_long_line(tmp_path, monkeypatch):
    files = ("catalog.md",)
    q = "gia sp9482 mau tim"
    row = "SP9482 màu tím giá 199 nghìn"
    (tmp_path / files[0]).write_text("# Hàng mới\nGiá ưu đãi. " + "màu trắng " * 350
                                      + row + ". " + "hết hàng " * 350, encoding="utf-8")
    auto = G.thu_thap(tmp_path, q, files=files)
    manual = _search(tmp_path, monkeypatch, files, q)
    for result, limit in [(auto["khoi"], G.CHUNK_MAX), (manual, chatbot_doc_tools.SEARCH_CHUNK)]:
        assert row in result and files[0] in result
        assert len(result.split("\n\n", 1)[1]) <= limit


def test_doc_search_leaves_weak_matches_out_of_context(tmp_path, monkeypatch):
    files = ["catalog.md"]
    (tmp_path / files[0]).write_text("Giá SP9482 màu tím 199 nghìn.", encoding="utf-8")
    for i in range(24):
        files.append(f"other-{i}.md")
        (tmp_path / files[-1]).write_text(f"Giá {i} nghìn. Màu trắng.", encoding="utf-8")
    q = "gia sp9482 mau tim"
    auto = G.thu_thap(tmp_path, q, files=files)
    manual = _search(tmp_path, monkeypatch, files, q)
    assert auto["nguon"] == ["catalog.md"]
    assert "199 nghìn" in manual and "other-" not in manual
    # A deliberate tool call can still explore weak matches when no passage is strong enough.
    weak = "SP9482 camera iphone ipad galaxy"
    assert not G.thu_thap(tmp_path, weak, files=files)["co"]
    assert "199 nghìn" in _search(tmp_path, monkeypatch, files, weak)


def test_frequent_price_word_cannot_crowd_out_matching_sku(tmp_path, monkeypatch):
    files = ["sale.md"]
    (tmp_path / files[0]).write_text("Giá SP9482 199 nghìn", encoding="utf-8")
    for i in range(22):
        files.append(f"tab{i}.md")
        (tmp_path / files[-1]).write_text("# Giá\n" + "Giá 99 nghìn. " * 95, encoding="utf-8")
    q = "gia SP9482"
    assert G.thu_thap(tmp_path, q, files=files)["nguon"] == ["sale.md"]
    assert "SP9482 199" in _search(tmp_path, monkeypatch, files, q)


def test_a_listed_folder_stands_for_the_documents_inside_it(tmp_path):
    r = tmp_path / "brain"
    for rel, text in {
        "wiki/lx.md": "# Baoyu LX\nLX-280 giá website 450.000đ.\n",
        "sources/catalog/items/lx-280.md": "# Lọc treo LX-280\nGiá website 450.000đ.\n",
        "sources/catalog/noi-bo.md": "# Nội bộ\nGiá vốn LX-280 200.000đ.\n",
        "sources/catalog/Giá vốn 2026.md": "# Giá\nLX-280 200.000đ.\n",
        "sources/catalog/internal/margin.md": "# Margin\nLX-280 50%.\n",
        "sources/catalog/memory/x.md": "# Ký ức\nbí mật\n",
        "sources/catalog/vip.md": "---\nchat_scope: 42\n---\n# Giá VIP\nLX-280 400.000đ.\n",
        "secret.md": "# Bí mật\nkhông được thấy\n",
    }.items():
        p = r / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    (r / "sources" / "catalog.zip").write_bytes(b"PK")
    listed = ("wiki", "sources/catalog", "sources/catalog.zip")
    G.xoa_cache()
    # The Agent's order, nothing the folder marks as internal, no operating folder, no private file of a chat.
    assert G.ds_tai_lieu(r, None, listed) == ["wiki/lx.md", "sources/catalog/items/lx-280.md"]
    assert "sources/catalog/vip.md" in G.ds_tai_lieu(r, "42", listed)
    # A file the owner lists by its own name counts, and the brain itself is never a "folder of documents".
    assert G.ds_tai_lieu(r, None, ("sources/catalog/noi-bo.md",)) == ["sources/catalog/noi-bo.md"]
    assert G.ds_tai_lieu(r, None, (".", "./", "wiki/..")) == []


def test_a_link_inside_a_listed_folder_brings_nothing_in(tmp_path):
    r = tmp_path / "brain"
    (r / "wiki").mkdir(parents=True)
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "x.md").write_text("# Ngoài\n", encoding="utf-8")
    (r / "wiki" / "a.md").write_text("# A\n", encoding="utf-8")
    try:
        (r / "wiki" / "link").symlink_to(tmp_path / "outside", target_is_directory=True)
        (r / "wiki" / "link.md").symlink_to(tmp_path / "outside" / "x.md")
    except OSError:
        return      # Windows without the right to make links
    G.xoa_cache()
    assert G.ds_tai_lieu(r, None, ("wiki",)) == ["wiki/a.md"]


def test_the_cap_drops_from_the_last_folder(tmp_path, monkeypatch):
    r = tmp_path / "brain"
    for rel in ("wiki/z.md", "a/1.md", "a/2.md", "a/3.md"):
        (r / rel).parent.mkdir(parents=True, exist_ok=True)
        (r / rel).write_text("# X\n", encoding="utf-8")
    monkeypatch.setattr(G, "MAX_FILE_LISTED", 2)
    G.xoa_cache()
    assert G.ds_tai_lieu(r, None, ("wiki", "a")) == ["wiki/z.md", "a/1.md"]


def test_names_that_say_internal():
    for name in ("noi-bo", "Nội bộ", "Giá vốn 2026", "gia_von", "BangGiaVon", "banggiavon", "TaiLieuNoiBo", "TàiLiệuNộiBộ",
                 "Giá nhập", "gia_nhap_hang", "Tối mật", "bi-mat", "InternalNotes", "secret", "Trade secrets", "CONFIDENTIAL",
                 "cost-prices", "wholesale-cost", "supplier prices", "margin", "unit_costs",
                 # accents typed on the wrong letter, or one missing: still the same words
                 "Bảng gía vốn", "Giá vôn", "giá vồn", "Nôi bộ", "Nội bô", "giávốn", "nộibộ", "bimat", "banggianhap",
                 "Bí mật kinh doanh",
                 # one long word, the private part in the middle
                 "banggiavonthang12", "giavonthang12", "giavontrasua", "banggiavonsanpham", "tailieunoibocongty"):
        assert G._says_private(name), name
        assert G._says_private(unicodedata.normalize("NFD", name)), name      # how macOS writes a name
    for name in ("Bảng giá sỉ", "Giá bán lẻ", "Giá vòng tay", "gia-vong-tay", "Giá voucher", "Nồi bò kho", "Nội thất",
                 "Giao hàng nội thành", "Gia nhập hội viên", "Chính sách bảo mật", "Hướng dẫn nói bot", "retail", "wholesale",
                 "shipping-cost", "private-label", "Victoria's Secret", "Costa Rica", "international-shipping", "LX-280",
                 "hanoiboutique", "hanoibooks", "Private room prices", "internal-doors", "Bị mất đơn", "giavongtay"):
        assert not G._says_private(name), name


def _shelf(tmp_path, files):
    r = tmp_path / "brain"
    for rel, text in files.items():
        (r / rel).parent.mkdir(parents=True, exist_ok=True)
        (r / rel).write_text(text, encoding="utf-8")
    G.xoa_cache()
    return r


def test_a_swapped_file_is_noticed_even_with_an_old_date(tmp_path):
    r = _shelf(tmp_path, {"cat/a.md": "# LX-280\nGiá 450.000đ.\n", "cat/z.md": "# Bảo hành\n12 tháng.\n"})
    ask = lambda: G.thu_thap(r, "giá LX-280", 4, None, None, ("cat",))["khoi"]
    assert "450.000" in ask()
    st = (r / "cat" / "a.md").stat()
    (r / "cat" / "a.md").unlink()
    (r / "cat" / "b.md").write_text("# LX-280\nGiá 390.000đ.\n", encoding="utf-8")
    os.utime(r / "cat" / "b.md", ns=(st.st_atime_ns, st.st_mtime_ns - 10**12))     # put back from a backup
    assert "390.000" in ask() and "450.000" not in ask()


def test_the_agent_order_reaches_the_search(tmp_path, monkeypatch):
    r = _shelf(tmp_path, {**{f"cat/{i}.md": f"# SP{i}\nMô tả.\n" for i in range(6)}, "zz.md": "# Phí ship\nHà Nội 30.000đ.\n"})
    monkeypatch.setattr(G, "MAX_FILE_LISTED", 3)
    assert G.thu_thap(r, "phí ship Hà Nội", 4, None, None, ("zz.md", "cat"))["nguon"] == ["zz.md"]
    assert len(G._folder_docs(r / "cat")) == 3      # one flat folder stops at the cap too


def test_one_question_lists_the_folder_once(tmp_path, monkeypatch):
    r = _shelf(tmp_path, {f"cat/{i}.md": f"# SP{i}\nGiá {i}.000đ.\n" for i in range(5)})
    walks, real = [], G._folder_docs
    monkeypatch.setattr(G, "_folder_docs", lambda p: walks.append(p) or real(p))
    ask = lambda: G.thu_thap(r, "SP3 giá sao", 4, None, "1", ("cat",), "Dạ SP3 loại tốt ạ")
    first = ask()
    assert first["nguon"] and len(walks) == 1
    (r / "cat" / "9.md").write_text("# SP3 mới\nGiá SP3 77.000đ.\n", encoding="utf-8")
    assert "77.000" in ask()["khoi"] and len(walks) == 2      # the next question looks again


def test_a_short_question_is_about_what_the_bot_just_said(tmp_path, monkeypatch):
    r = tmp_path / "brain"
    (r / "wiki").mkdir(parents=True)
    (r / "wiki" / "lx.md").write_text("# Lọc treo Baoyu LX-280\nGiá website 450.000đ.\n", encoding="utf-8")
    for n, (title, text) in enumerate((("Giao hàng", "Giá vận chuyển nội thành 30.000đ."), ("Lắp đặt", "Giá lắp đặt 100.000đ."),
                                       ("Bảo hành", "Giá gia hạn bảo hành 50.000đ."), ("Sửa chữa", "Giá sửa máy 80.000đ."))):
        (r / "wiki" / f"d{n}.md").write_text(f"# {title}\n{text}\n", encoding="utf-8")
    last = ("Dạ bên em có lọc treo Baoyu LX-280 ạ. Anh chị cần tư vấn thêm về công suất, kích thước hồ hay cách lắp thì "
            "nhắn em, em hỗ trợ ngay trong buổi sáng nay luôn nhé.")
    G.xoa_cache()
    hit = lambda q, before="": G.thu_thap(r, q, 4, None, None, ("wiki",), before)
    assert "wiki/lx.md" not in hit("Nay giá sao ạ")["nguon"]                    # five documents say "giá", four fit
    assert hit("Nay giá sao ạ", last)["nguon"][0] == "wiki/lx.md"
    assert "wiki/d0.md" in hit("phí giao hàng?", last)["nguon"][:2]              # a new topic is still found
    long_q = "giá vận chuyển nội thành bao nhiêu tiền một chuyến"
    assert hit(long_q, last) == hit(long_q)
    assert hit("ok", "Dạ vâng ạ") == hit("ok")

    monkeypatch.setitem(chatbot_runtime._deps, "brain_root", lambda b: r)
    monkeypatch.setattr(chatbot_runtime, "bot_doc_files", lambda cfg: ("wiki",))
    monkeypatch.setattr(chatbot_runtime, "_linked_docs", lambda cfg: {"docs": [], "warnings": []})
    monkeypatch.setattr(chatbot_runtime, "private_history", lambda cfg, meta, n, q="": [
        {"role": "user", "content": "có lọc treo không"}, {"role": "assistant", "content": last}])
    ask = lambda **kw: asyncio.run(chatbot_runtime._tra_tai_lieu("b", {"brain": "x"}, "Nay giá sao ạ", "1", **kw))
    assert ask(meta={"chat_id": "1"})["nguon"][0] == "wiki/lx.md"
    assert "wiki/lx.md" not in ask()["nguon"]


def test_every_bot_call_site_passes_the_agent_files():
    rt = (SERVER / "chatbot_runtime.py").read_text(encoding="utf-8")
    assert "chatbot_grounding.thu_thap, root, text, 4, linked[\"docs\"], chat_id, files, last)" in rt
    assert "chatbot_doc_tools.table_of_contents, root, chatbot_doc_tools.INDEX_MAX, chat_id,\n" in rt
    assert "chatbot_grounding.chi_muc(root, None, files)" in rt and "has_scoped_docs(root, files)" in rt
    assert "list_doc_titles(root)" not in rt
    tools = (SERVER / "chatbot_doc_tools.py").read_text(encoding="utf-8")
    assert tools.count("turn_files()") >= 3


if __name__ == "__main__":
    import sys
    try:
        import pytest
    except ImportError:
        print("bỏ qua: chưa cài pytest")
        sys.exit(0)
    sys.exit(pytest.main([__file__, "-q"]))
