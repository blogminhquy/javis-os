"""The graph reads and counts every note of a brain, and draws the best-connected ones (2026-12-22).

    python tests/run.py graph_draw_limit      (no network)

Until this date one number, 2,000, cut the scan itself: a brain with more notes lost the rest from the graph in folder
order, with their links, and the brain picker said "2000+", which read as "the brain is full". Now the scan has its own
guard (SCAN_MAX) far above any real brain, the counts are the brain's real ones, and only the picture is limited to the
DRAW_MAX notes with the most links."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import time

import graph_builder as G


def _note(path, text, age_days=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if age_days:
        at = time.time() - age_days * 86400
        os.utime(path, (at, at))


def _fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("JAVIS_STATE_DIR", str(tmp_path / "state"))
    G._file_cache.clear()
    G._result_cache.clear()
    G._COUNTS.clear()


def test_scan_guard_is_far_above_the_draw_limit():
    assert G.DRAW_MAX == 2000                 # the number the graph screen was measured at
    assert G.SCAN_MAX >= 25 * G.DRAW_MAX      # a guard against a folder that is no brain, not a limit on brains


def test_a_brain_above_the_draw_limit_is_counted_whole_and_drawn_by_links(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    b = tmp_path / "brain"
    # Folder order would put "a-logs" first: twelve notes without links. The linked notes sit in the last folder.
    for i in range(12):
        _note(b / "a-logs" / f"log-{i:02d}.md", "nothing linked", age_days=30 - i)   # log-11 is the newest
    # The linked notes are the OLDEST files, so only their links can put them on the picture.
    _note(b / "z-wiki" / "Hub.md", "[[One]] [[Two]] [[Three]]", age_days=400)
    _note(b / "z-wiki" / "One.md", "[[Two]]", age_days=401)
    _note(b / "z-wiki" / "Two.md", "text", age_days=402)
    _note(b / "z-wiki" / "Three.md", "text", age_days=403)
    data = G.build_graph([str(b)], include_orphans=True, max_nodes=6)
    ids = [n["id"] for n in data["nodes"]]
    assert set(ids) >= {"hub", "one", "two", "three"}            # every linked note is on the picture
    assert set(ids) - {"hub", "one", "two", "three"} == {"log-11", "log-10"}   # then the newest unlinked ones
    assert len(data["edges"]) == 4
    for e in data["edges"]:
        assert e["source"] in ids and e["target"] in ids         # no edge points at a note that is not sent
    st = data["stats"]
    assert (st["total_notes"], st["all_notes"], st["trimmed"]) == (6, 16, 10)
    assert (st["total_links"], st["all_links"]) == (4, 4)
    assert st["scan_capped"] is False
    # The same brain gives the same picture every time.
    G._result_cache.clear()
    assert [n["id"] for n in G.build_graph([str(b)], include_orphans=True, max_nodes=6)["nodes"]] == ids


def test_more_links_win_over_newer_and_equal_notes_go_by_name(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    b = tmp_path / "brain"
    # Three links, two links, one link: the limit cuts through them by links alone, newest file last in line.
    _note(b / "Three.md", "[[P]] [[Q]] [[R]]", age_days=900)
    _note(b / "Two.md", "[[P]] [[Q]]", age_days=800)
    _note(b / "P.md", "x", age_days=700)          # linked from Three and Two
    _note(b / "Q.md", "x", age_days=600)          # linked from Three and Two
    _note(b / "R.md", "x", age_days=1)            # one link, and the newest of them all
    got = [n["id"] for n in G.build_graph([str(b)], include_orphans=True, max_nodes=1)["nodes"]]
    assert got == ["three"]
    G._result_cache.clear()
    assert {n["id"] for n in G.build_graph([str(b)], include_orphans=True, max_nodes=4)["nodes"]} == {"three", "two", "p", "q"}
    # Same links, same second: the name decides, whatever order the folders are walked in.
    c = tmp_path / "same"
    at = time.time() - 5 * 86400
    for folder, name in (("z", "alpha"), ("a", "delta"), ("m", "beta"), ("b", "gamma")):
        _note(c / folder / f"{name}.md", "x")
        os.utime(c / folder / f"{name}.md", (at, at))
    G._result_cache.clear()
    assert {n["id"] for n in G.build_graph([str(c)], include_orphans=True, max_nodes=2)["nodes"]} == {"alpha", "beta"}


def test_links_to_notes_left_off_the_picture_are_still_counted(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    b = tmp_path / "brain"
    _note(b / "Hub.md", "[[A]] [[B]] [[C]]")
    _note(b / "A.md", "[[B]]")
    _note(b / "B.md", "x")
    _note(b / "C.md", "x")
    _note(b / "D.md", "[[E]]")
    _note(b / "E.md", "x")
    data = G.build_graph([str(b)], include_orphans=True, max_nodes=3)
    st = data["stats"]
    assert st["all_notes"] == 6 and st["total_notes"] == 3 and st["trimmed"] == 3
    assert st["all_links"] == 5 and st["total_links"] == len(data["edges"]) < 5
    assert G.graph_counts([str(b)]) == {"nodes": 6, "links": 5, "capped": False}   # the picker: the whole brain


def test_a_brain_under_the_draw_limit_is_unchanged(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    b = tmp_path / "brain"
    _note(b / "A.md", "[[B]]")
    _note(b / "B.md", "x")
    _note(b / "C.md", "alone")
    whole = G.build_graph([str(b)], include_orphans=True)
    assert [n["id"] for n in whole["nodes"]] == ["a", "b", "c"]
    assert whole["stats"]["trimmed"] == 0 and whole["stats"]["all_notes"] == whole["stats"]["total_notes"] == 3
    assert whole["stats"]["all_links"] == whole["stats"]["total_links"] == 1
    linked = G.build_graph([str(b)], include_orphans=False)
    assert [n["id"] for n in linked["nodes"]] == ["a", "b"]
    assert linked["stats"]["trimmed"] == 0 and linked["stats"]["hidden"] == 1 and linked["stats"]["all_notes"] == 3


def test_more_than_two_thousand_notes_with_the_real_limits(monkeypatch, tmp_path):
    """The reported case with the shipped numbers: nothing stops at 2,000 except the picture."""
    _fresh(monkeypatch, tmp_path)
    b = tmp_path / "brain"
    total = G.DRAW_MAX + 300
    for i in range(total - 3):
        _note(b / "a-first" / f"n{i:05d}.md", "x")
    # The folder the old cut never reached, holding the oldest files of the brain.
    _note(b / "z-last" / "Late hub.md", "[[Late one]] [[Late two]]", age_days=50)
    _note(b / "z-last" / "Late one.md", "x", age_days=51)
    _note(b / "z-last" / "Late two.md", "x", age_days=52)
    counts = G.graph_counts([str(b)])
    assert counts == {"nodes": total, "links": 2, "capped": False}
    etag, data = G.graph_with_etag([str(b)], include_orphans=True)
    ids = {n["id"] for n in data["nodes"]}
    assert len(ids) == G.DRAW_MAX
    assert {"late hub", "late one", "late two"} <= ids
    st = data["stats"]
    assert st["all_notes"] == total and st["trimmed"] == 300 and st["all_links"] == st["total_links"] == 2
    assert st["scan_capped"] is False
    # Unchanged brain: the same tag, answered from memory.
    assert G.graph_with_etag([str(b)], include_orphans=True)[0] == etag
    # Another draw limit is another answer, so a browser never keeps the old one under the same tag.
    assert G.graph_with_etag([str(b)], include_orphans=True, max_nodes=10)[0] != etag


def test_the_scan_guard_still_stops_a_runaway_folder_and_says_so(monkeypatch, tmp_path):
    _fresh(monkeypatch, tmp_path)
    b = tmp_path / "brain"
    for i in range(5):
        _note(b / f"n{i}.md", "x")
    data = G.build_graph([str(b)], max_files=3, include_orphans=True)
    assert data["stats"]["scan_capped"] is True and data["stats"]["all_notes"] == 3
    assert G.graph_counts([str(b)], max_files=3) == {"nodes": 3, "links": 0, "capped": True}
    G._file_cache.clear()
    G._COUNTS.clear()
    assert G.graph_counts([str(b)])["capped"] is False


def test_the_routes_use_the_shipped_limits():
    src = (SERVER / "routes" / "graph.py").read_text(encoding="utf-8")
    assert "max_files" not in src and "max_nodes" not in src     # no second number beside SCAN_MAX and DRAW_MAX


def test_the_guides_no_longer_say_the_scan_stops_at_two_thousand():
    vi = (ROOT / "docs" / "03-do-thi-tri-thuc.md").read_text(encoding="utf-8")
    en = (ROOT / "docs" / "en" / "03-knowledge-graph.md").read_text(encoding="utf-8")
    assert "quét tối đa 2.000" not in vi and "scans up to 2,000" not in en
    assert "đang vẽ 2000" in vi and "drawing 2000" in en


if __name__ == "__main__":
    import sys
    try:
        import pytest
    except ImportError:
        print("bỏ qua: chưa cài pytest")
        sys.exit(0)
    sys.exit(pytest.main([__file__, "-q"]))
