"""Two-way sync between the inbox tags and the chat labels of a personal Zalo account ("thẻ phân loại").

Owner, 2026-12-27: one place to manage. A tag made, renamed, recoloured, deleted, put on or taken off in Javis does the
same in the Zalo app, and the other way round.

How: a three-way merge per Zalo connection. The store keeps what both sides had after the last sync (`zalo_label_links`:
which label is which tag; `zalo_label_chats`: each chat's label and tags). One sync reads the labels fresh, compares each
side with that base, and so knows WHO changed something:

  1. `pull`: what changed on Zalo goes into the inbox, in one transaction. What changed in Javis comes back as a list of
     edits, and its base stays as it was.
  2. The edits go to Zalo in one write (`zalo_edit_labels` of javis-zalo, which keeps changes made in the app meanwhile).
  3. `settle`: only the edits Zalo took move the base. Whatever failed is still a difference, so the next sync sends it
     again, and running a sync twice changes nothing.

Rules:
  - Zalo gives a chat ONE label; a Javis chat may carry several tags. On a synced account the inbox keeps to one as well
    (`conversations.set_conversation_tag`). Tags a chat already had stay until the owner picks another; the newest one is
    its label.
  - Both sides changed the same thing: Javis wins, that is where the owner works on it. A label deleted on one side is
    gone on both, whatever the other side did to it.
  - The tag list is shared by every channel and every Zalo account. A tag reaches an account the first time it is put on
    one of its chats. An edit in Javis goes to every account that has the label. An edit in one Zalo app stays with that
    account: a tag another account uses too is not renamed, the chats of this one move to a tag with the new name.
  - First sync: nothing is lost on either side. A labelled chat gets the tag next to the ones it has; a tagged chat
    without a label gets one. The same goes later for a chat that is new in the inbox.
  - Labelled Zalo chats the inbox has never seen are left alone, and get their tag when the chat turns up here.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set

import conversations as store

CHANNEL = "zalo_personal"
STATE_KEY = "zalo_labels:"       # + connection id, in sync_state
MAX_OPS = 400                    # edits per write (javis-zalo takes 500)
STALE_READS = 5                  # reads older than our last write in a row before believing them
READ_TIMEOUT_S = 20
WRITE_TIMEOUT_S = 60
MAX_REFUSED = 24                 # writes Zalo may refuse in one sync before the rest waits for the next one

# Tag colour -> the colour Zalo stores. The first six are Zalo's own defaults, teal and purple from its picker.
ZALO_COLORS = {"red": "#d91b1b", "pink": "#f31bc8", "orange": "#ff6905", "yellow": "#fac000", "green": "#4bc377",
               "blue": "#0068ff", "teal": "#2ac5bb", "purple": "#6f3fcf", "gray": "#7a869a"}

_stale: Dict[str, int] = {}      # connection id -> reads in a row that were older than our last write
_shrunk: Dict[str, bool] = {}    # connection id -> the last read had lost most of the labelled chats
_refused: Dict[str, Dict[str, None]] = {}        # connection id -> edits Zalo refused, the latest refusal last


class LabelSyncError(RuntimeError):
    """Zalo did not take some edits; everything else of the sync is done, and the next sync sends them again."""


def tag_color_of(zalo_color: Any) -> str:
    """The inbox tag colour closest to a Zalo colour ("#rrggbb"); gray when it is not a colour."""
    def rgb(h: str) -> tuple:
        return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
    s = str(zalo_color or "").strip().lower()
    try:
        if len(s) != 7 or s[0] != "#":
            raise ValueError(s)
        want = rgb(s)
    except ValueError:
        return "gray"
    if max(want) - min(want) < 40:       # black, white and the grays between them
        return "gray"
    return min((c for c in ZALO_COLORS if c != "gray"),
               key=lambda c: sum((a - b) ** 2 for a, b in zip(want, rgb(ZALO_COLORS[c]))))


def read_labels(data: Any) -> List[dict]:
    """`[{id, name, color, made, threads: [chat id]}]` from a `zalo_get_labels` answer; `made` is when the label was
    created (0 = unknown). Raises when it is not one: an answer without a list must never read as "every label was
    deleted"."""
    raw = data.get("labels") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        raise RuntimeError(f"no label list in the answer: {str(data)[:200]}")
    out = []
    for lb in raw:
        if not isinstance(lb, dict) or not isinstance(lb.get("id"), int):
            continue
        out.append({"id": lb["id"], "name": str(lb.get("name") or "").strip(), "color": str(lb.get("color") or "").lower(),
                    "made": int(lb.get("createTime") or 0),
                    "threads": [str(t.get("threadId")) for t in lb.get("threads") or []
                                if isinstance(t, dict) and t.get("threadId")]})
    return out


def state_of(conn_id: str) -> dict:
    """`{"at": time of the first sync, "version": label version last written or read, "uid": Zalo id, "seen": newest
    conversation of the last sync, "renamed": {label id: [old name, new name]} nobody was told of yet}`, {} before one."""
    try:
        d = json.loads(store.doc_trang_thai(STATE_KEY + str(conn_id), "") or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


# ============================================================
# 1. Zalo -> inbox, and what has to go the other way
# ============================================================
class _Merge:
    """One sync's pass over the store. Runs inside a transaction opened by `pull`."""

    def __init__(self, db, conn_id: str, labels: List[dict], seen: int):
        self.db, self.account, self.labels = db, conn_id, labels
        self.seen = seen                     # conversations after this one are new since the last sync (-1: all are)
        self.key = store._tai_khoan_id(CHANNEL, conn_id)
        self.edits: List[dict] = []          # {"op": for javis-zalo, ...what `settle` needs}
        self.renamed: Dict[int, tuple] = {}  # label id -> (old, new): label names that changed
        self.tags = {int(r["id"]): {"name": r["name"], "color": store._tag_color(r["color"])}
                     for r in db.execute("SELECT id, name, color FROM inbox_tags").fetchall()}
        self.links = {int(r["label_id"]): dict(r) for r in db.execute(
            "SELECT * FROM zalo_label_links WHERE account_id=?", (conn_id,)).fetchall()}
        self.saved = {i: dict(ln) for i, ln in self.links.items()}
        self.elsewhere = {int(r[0]) for r in db.execute(
            "SELECT DISTINCT tag_id FROM zalo_label_links WHERE account_id!=?", (conn_id,)).fetchall()}
        self.moved: Dict[int, int] = {}      # tag -> the tag this account's chats have instead (0 = none)

    # ---- tags ----
    @staticmethod
    def key_of(name: Any) -> str:
        """Two names with the same key are one name, for tags and for labels."""
        return store._tag_name(name).casefold()

    def by_name(self, name: str) -> int:
        key = self.key_of(name)
        return next((i for i, t in self.tags.items() if key and self.key_of(t["name"]) == key), 0)

    def new_tag(self, label: dict) -> int:
        """A tag for a Zalo label; 0 when it has no usable name or the list is full."""
        name = store._tag_name(label["name"])
        if not name or len(self.tags) >= store.MAX_INBOX_TAGS:
            return 0
        color = tag_color_of(label["color"])
        pos = self.db.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM inbox_tags").fetchone()[0]
        tid = int(self.db.execute("INSERT INTO inbox_tags(name, color, position, created_at) VALUES(?,?,?,?)",
                                  (name, color, int(pos), store._now())).lastrowid)
        self.tags[tid] = {"name": name, "color": color}
        return tid

    def set_tag(self, tid: int, **new) -> None:
        for k, v in new.items():
            self.db.execute(f"UPDATE inbox_tags SET {k}=? WHERE id=?", (v, tid))
            self.tags[tid][k] = v

    def link(self, label: dict, tid: int) -> None:
        t = self.tags[tid]
        self.links[label["id"]] = {"account_id": self.account, "label_id": label["id"], "tag_id": tid, "name": label["name"],
                                   "color": label["color"], "tag_name": t["name"], "tag_color": t["color"],
                                   "made": label["made"]}

    # ---- labels ----
    def merge_labels(self) -> Dict[int, int]:
        """Bring the two lists together. Returns label id -> tag id (0: its tag was deleted in Javis). A label that could
        not get a tag (the list is full) is not in it."""
        here = {lb["id"]: lb for lb in self.labels}
        gone = []
        for lid, ln in list(self.links.items()):
            lb = here.get(lid)
            if lb is None or (ln["made"] and lb["made"] and lb["made"] != ln["made"]):
                gone.append(self.links.pop(lid))        # deleted; its id may already belong to a new label
            elif lb["made"]:
                ln["made"] = lb["made"]
        free = {self.key_of(lb["name"]): lb for lb in self.labels if lb["id"] not in self.links}
        for old in gone:
            if old["tag_id"] not in self.tags:
                continue
            again = free.get(self.key_of(old["name"]))
            if again is not None:                       # deleted and made again: still that tag
                self.links[again["id"]] = dict(old, label_id=again["id"], made=again["made"])
            else:
                self.moved[old["tag_id"]] = 0
        self.renames_from_zalo(here)
        self.renames_to_zalo(here)
        for lid, ln in self.links.items():
            if ln["tag_id"] in self.tags:
                self.merge_color(here[lid], ln)
        # Two labels can end up as one tag (renamed to the same name): the first stays its label.
        out, used = {}, set()
        for lb in self.labels:
            ln = self.links.get(lb["id"])
            if ln is None:
                continue
            out[lb["id"]] = ln["tag_id"] if ln["tag_id"] in self.tags else 0
            if ln["tag_id"] in used:
                self.links.pop(lb["id"])
            used.add(ln["tag_id"])
        for lb in self.labels:
            if lb["id"] in out:
                continue
            tid = self.by_name(lb["name"]) or self.new_tag(lb)
            if not tid:
                continue
            out[lb["id"]] = tid
            if tid not in used:
                used.add(tid)
                self.link(lb, tid)
        return out

    def renamed_in_javis(self, ln: dict) -> bool:
        return self.tags[ln["tag_id"]]["name"] != ln["tag_name"]

    def renames_from_zalo(self, here: Dict[int, dict]) -> None:
        """Labels renamed in the app. All of them are decided before any tag changes its name: with B renamed to C and
        then A to B, the tag of A must not land on the old tag of B."""
        plan: Dict[int, str] = {}            # tag -> the name it gets
        label_of: Dict[int, int] = {}
        split = []                           # labels whose chats move to another tag
        for lid, ln in self.links.items():
            tid, lb = ln["tag_id"], here[lid]
            if tid not in self.tags or self.renamed_in_javis(ln) or lb["name"] == ln["name"]:
                continue
            self.renamed[lid] = (ln["name"], lb["name"])
            name = store._tag_name(lb["name"])
            if not name or name == self.tags[tid]["name"]:
                ln["name"] = lb["name"]
            elif tid in self.elsewhere:      # another account has this tag too, and nobody renamed it there
                split.append(lid)
            else:
                plan[tid], label_of[tid] = name, lid

        def clash() -> int:
            taken = {self.key_of(t["name"]): i for i, t in self.tags.items() if i not in plan}
            return next((i for i, n in plan.items() if taken.setdefault(self.key_of(n), i) != i), 0)
        while True:                          # a tag that cannot take its new name keeps the old one, which may be wanted too
            tid = clash()
            if not tid:
                break
            del plan[tid]
            split.append(label_of[tid])
        for tid, name in plan.items():
            self.set_tag(tid, name=name)
            self.links[label_of[tid]].update(name=here[label_of[tid]]["name"], tag_name=name)
        for lid in split:
            lb, tid = here[lid], self.links[lid]["tag_id"]
            to = self.by_name(lb["name"]) or self.new_tag(lb)
            if to and to != tid:
                self.moved[tid] = to
                self.link(lb, to)
            else:
                self.links[lid]["name"] = lb["name"]

    def renames_to_zalo(self, here: Dict[int, dict]) -> None:
        """Tags deleted or renamed in Javis: the edits for their labels."""
        want: Dict[int, str] = {}            # label -> the name it has to get
        for lid, ln in self.links.items():
            tag = self.tags.get(ln["tag_id"])
            if tag is None:                  # the link stays until Zalo has let go of the label
                self.edits.append({"op": {"op": "delete", "id": lid}})
            elif self.renamed_in_javis(ln):
                if store._tag_name(here[lid]["name"]) == tag["name"]:
                    # Both sides say the same, for example a write of ours whose answer never came back.
                    if here[lid]["name"] != ln["name"]:
                        self.renamed[lid] = (ln["name"], here[lid]["name"])
                    ln.update(name=here[lid]["name"], tag_name=tag["name"])
                else:
                    want[lid] = tag["name"]
        names = {lid: self.key_of(lb["name"]) for lid, lb in here.items()
                 if lid not in self.links or self.links[lid]["tag_id"] in self.tags}
        # Zalo has another label with that name already, and it stays: that one is the tag's label. This one keeps its
        # own name and comes back as a tag of its own, with its chats.
        while True:
            lid = next((i for i, n in want.items() if any(names[i2] == self.key_of(n) for i2 in names
                                                          if i2 != i and i2 not in want)), None)
            if lid is None:
                break
            del want[lid]
            self.links.pop(lid)
        # In an order Zalo takes: never to a name another label still has.
        while want:
            lid = next((i for i, n in want.items() if all(k != self.key_of(n) for i2, k in names.items() if i2 != i)), None)
            if lid is not None:
                name = want.pop(lid)
            else:                            # only circles are left (two names swapped): one steps aside first
                lid = next(iter(want))
                name = next(n for n in (f"{want[lid][:34]} ({k})" for k in range(2, len(names) + 3))   # 40 at most
                            if self.key_of(n) not in names.values())
            names[lid] = self.key_of(name)
            self.edits.append({"op": {"op": "rename", "id": lid, "name": name}})

    def merge_color(self, lb: dict, ln: dict) -> None:
        tid = ln["tag_id"]
        tag = self.tags[tid]
        if tag["color"] != ln["tag_color"]:  # recoloured in Javis
            if tag_color_of(lb["color"]) != tag["color"]:
                self.edits.append({"op": {"op": "recolor", "id": lb["id"], "color": ZALO_COLORS[tag["color"]]},
                                   "tag_color": tag["color"]})
            else:
                ln.update(color=lb["color"], tag_color=tag["color"])
        elif lb["color"] != ln["color"]:     # recoloured on Zalo
            if tid not in self.elsewhere:
                self.set_tag(tid, color=tag_color_of(lb["color"]))
            ln.update(color=lb["color"], tag_color=self.tags[tid]["color"])

    # ---- chats ----
    def merge_chats(self, tag_of: Dict[int, int]) -> None:
        db, key = self.db, self.key
        chats = {int(r["id"]): (str(r["external_chat_id"]), str(r["chat_type"])) for r in db.execute(
            "SELECT id, external_chat_id, chat_type FROM conversations WHERE channel_account_id=? AND (id IN"
            " (SELECT conversation_id FROM conversation_tags) OR id IN"
            " (SELECT conversation_id FROM zalo_label_chats WHERE account_id=?))", (key, self.account)).fetchall()}
        had: Dict[int, dict] = {}            # conversation -> {tag: time it was put on}
        for r in db.execute("SELECT ct.conversation_id, ct.tag_id, ct.created_at FROM conversation_tags ct"
                            " JOIN conversations c ON c.id=ct.conversation_id WHERE c.channel_account_id=?", (key,)).fetchall():
            had.setdefault(int(r[0]), {})[int(r[1])] = float(r[2] or 0)
        bases = {int(r["conversation_id"]): (int(r["tag_id"]), {int(x) for x in str(r["tags"]).split(",") if x})
                 for r in db.execute("SELECT * FROM zalo_label_chats WHERE account_id=?", (self.account,)).fetchall()}
        label_on: Dict[str, int] = {}        # Zalo chat id -> tag id of its label
        unknown = set()                      # chats whose label has no tag here: "no label" would be wrong
        for lb in self.labels:
            if lb["id"] not in tag_of:
                unknown.update(lb["threads"])
            elif tag_of[lb["id"]]:
                for t in lb["threads"]:
                    label_on.setdefault(t, tag_of[lb["id"]])
        ids = list(label_on)
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            for r in db.execute("SELECT id, external_chat_id, chat_type FROM conversations WHERE channel_account_id=?"
                                f" AND external_chat_id IN ({','.join('?' * len(part))})", (key, *part)).fetchall():
                chats[int(r["id"])] = (str(r["external_chat_id"]), str(r["chat_type"]))

        def now_is(tid: int) -> int:
            return self.moved.get(tid, tid)
        label_of = {ln["tag_id"]: lid for lid, ln in self.links.items()}
        new_labels: Dict[int, bool] = {}
        for cid, (chat, kind) in chats.items():
            before = had.get(cid, {})
            tags = {now_is(t): at for t, at in sorted(before.items(), key=lambda x: x[1])}
            tags.pop(0, None)
            on_zalo = label_on.get(chat, 0)
            base = bases.get(cid)
            was = now_is(base[0]) if base else 0
            known = {now_is(t) for t in base[1]} if base else set()
            newest = max(tags, key=lambda t: (tags[t], t), default=0)
            added = [t for t in tags if t not in known]
            first = base is None and cid > self.seen    # nobody could see its label here yet
            if chat in unknown and (first or not added):
                if first:                               # the tags it has now are not a change later on
                    _save_chat(db, self.account, cid, 0, set(before))
                continue
            # Its tag was deleted in Javis: that says nothing against a label picked in the app meanwhile.
            deleted = was not in self.tags and on_zalo
            if first:                                   # keep both
                want = on_zalo or newest
                if on_zalo:
                    tags.setdefault(on_zalo, store._now())
            elif added or (was and was not in tags and not deleted):    # changed in Javis
                want = max(added, key=lambda t: (tags[t], t)) if added else newest
            else:
                want = on_zalo
                if on_zalo != was:                                      # changed on Zalo
                    tags.pop(was, None)
                    if on_zalo:
                        tags.setdefault(on_zalo, store._now())
            for t in set(before) - set(tags):
                db.execute("DELETE FROM conversation_tags WHERE conversation_id=? AND tag_id=?", (cid, t))
            for t in set(tags) - set(before):
                db.execute("INSERT OR IGNORE INTO conversation_tags(conversation_id, tag_id, created_at) VALUES(?,?,?)",
                           (cid, t, tags[t]))
            if want == on_zalo:
                if base != (want, set(tags)):
                    _save_chat(db, self.account, cid, want, set(tags))
                continue
            op: Dict[str, Any] = {"op": "assign" if want else "clear", "threadId": chat, "threadType": 1 if kind == "group" else 0}
            if want and want in label_of:
                op["id"] = label_of[want]
            elif want:
                op["name"] = self.tags[want]["name"]
                new_labels[want] = True
            self.edits.append({"op": op, "chat": cid, "want": want, "tags": set(tags)})
        creates = [{"op": {"op": "create", "name": self.tags[t]["name"], "color": ZALO_COLORS[self.tags[t]["color"]]},
                    "tag": t, "tag_color": self.tags[t]["color"]} for t in new_labels]
        # Label edits first, then new labels, then the chats that use them.
        self.edits = ([e for e in self.edits if "chat" not in e] + creates + [e for e in self.edits if "chat" in e])

    def finish(self) -> None:
        db = self.db
        if self.links != self.saved:         # this runs every minute: a sync that found nothing writes nothing
            db.execute("DELETE FROM zalo_label_links WHERE account_id=?", (self.account,))
            for ln in self.links.values():
                _save_link(db, ln)
        for tid in self.moved:       # a tag that left this account and nothing else uses is gone with it
            db.execute("DELETE FROM inbox_tags WHERE id=? AND NOT EXISTS (SELECT 1 FROM conversation_tags WHERE tag_id=?)"
                       " AND NOT EXISTS (SELECT 1 FROM zalo_label_links WHERE tag_id=?)", (tid, tid, tid))


def _save_link(db, ln: dict) -> None:
    db.execute("INSERT OR REPLACE INTO zalo_label_links(account_id, label_id, tag_id, name, color, tag_name, tag_color, made)"
               " VALUES(?,?,?,?,?,?,?,?)", tuple(ln[k] for k in ("account_id", "label_id", "tag_id", "name", "color",
                                                                 "tag_name", "tag_color", "made")))


def _save_chat(db, account: str, cid: int, label_tag: int, tags: set) -> None:
    if label_tag or tags:
        db.execute("INSERT OR REPLACE INTO zalo_label_chats(conversation_id, account_id, tag_id, tags) VALUES(?,?,?,?)",
                   (cid, account, label_tag, ",".join(str(t) for t in sorted(tags))))
    else:
        db.execute("DELETE FROM zalo_label_chats WHERE conversation_id=?", (cid,))


def _save_state(db, conn_id: str, state: dict) -> None:
    db.execute("INSERT OR REPLACE INTO sync_state(key, value, updated_at) VALUES(?,?,?)",
               (STATE_KEY + conn_id, json.dumps(state), store._now()))


def _with_renames(state: dict, renamed: Dict[int, tuple]) -> dict:
    """`state` with these renames waiting to be told; one after another on the same label is one rename."""
    waiting = {k: list(v) for k, v in (state.get("renamed") or {}).items()}
    for lid, (old, new) in renamed.items():
        waiting[str(lid)] = [waiting.get(str(lid), [old])[0], new]
    waiting = {k: v for k, v in waiting.items() if v[0] and v[0] != v[1]}
    out = {k: v for k, v in state.items() if k != "renamed"}
    return dict(out, renamed=waiting) if waiting else out


def _in_transaction(fn: Callable):
    with store._lock:
        db = store._conn()
        db.execute("BEGIN IMMEDIATE")
        try:
            out = fn(db)
            db.commit()
            return out
        except BaseException:
            db.rollback()
            raise


def pull(conn_id: str, labels: List[dict], version: Any = None, uid: str = "") -> List[dict]:
    """Put what changed on Zalo into the inbox. Returns the edits that have to go to Zalo, for `settle` afterwards."""
    conn_id = str(conn_id)

    def run(db):
        state = state_of(conn_id)
        if uid and state.get("uid") and state["uid"] != uid:
            # Another Zalo account signed in on this connection. The chats of the old one keep their tags, and none of
            # them is sent to the new account: its base says "no label, these tags", which is not a change.
            db.execute("DELETE FROM zalo_label_links WHERE account_id=?", (conn_id,))
            db.execute("DELETE FROM zalo_label_chats WHERE account_id=?", (conn_id,))
            db.execute("INSERT INTO zalo_label_chats(conversation_id, account_id, tag_id, tags)"
                       " SELECT c.id, ?, 0, GROUP_CONCAT(ct.tag_id) FROM conversations c JOIN conversation_tags ct"
                       " ON ct.conversation_id=c.id WHERE c.channel_account_id=? GROUP BY c.id",
                       (conn_id, store._tai_khoan_id(CHANNEL, conn_id)))
        db.execute("DELETE FROM zalo_label_chats WHERE account_id=? AND conversation_id NOT IN (SELECT id FROM conversations)",
                   (conn_id,))
        m = _Merge(db, conn_id, labels, seen=int(state.get("seen") or 0) if state.get("at") else -1)
        m.merge_chats(m.merge_labels())
        m.finish()
        newest = db.execute("SELECT MAX(id) FROM conversations WHERE channel_account_id=?", (m.key,)).fetchone()[0]
        new = _with_renames(dict(state, at=state.get("at") or store._now(), version=version,
                                 uid=uid or state.get("uid") or "", seen=max(int(newest or 0), int(state.get("seen") or 0))),
                            m.renamed)
        if new != state:
            _save_state(db, conn_id, new)
        return m.edits
    return _in_transaction(run)


def forget_accounts(kept: List[str]) -> None:
    """Drop what is remembered about connections that no longer exist, so their labels do not count as "used by
    another account"."""
    kept = [str(x) for x in kept]
    marks = ",".join("?" * len(kept)) or "''"

    def run(db):
        for table in ("zalo_label_links", "zalo_label_chats"):
            db.execute(f"DELETE FROM {table} WHERE account_id NOT IN ({marks})", kept)
        db.execute(f"DELETE FROM sync_state WHERE key LIKE ? AND key NOT IN ({marks})",
                   [STATE_KEY + "%"] + [STATE_KEY + x for x in kept])
    _in_transaction(run)


# ============================================================
# 2 and 3. Inbox -> Zalo
# ============================================================
def settle(conn_id: str, edits: List[dict], done: dict) -> List[str]:
    """Remember the edits Zalo took, from its answer. Returns what it refused, in words for the log."""
    conn_id, failed, renamed = str(conn_id), [], {}
    results, version = done["results"], done.get("version")
    made = {lb["id"]: lb["made"] for lb in read_labels(done)} if "labels" in done else {}

    def run(db):
        for e, r in zip(edits, results):
            op = e["op"]
            if not (isinstance(r, dict) and r.get("ok")):
                failed.append(f"{op['op']} {op.get('name') or op.get('id') or ''}: {(r or {}).get('error')}")
                continue
            if op["op"] == "delete":
                db.execute("DELETE FROM zalo_label_links WHERE account_id=? AND label_id=?", (conn_id, op["id"]))
            elif op["op"] == "rename":
                old = db.execute("SELECT name FROM zalo_label_links WHERE account_id=? AND label_id=?",
                                 (conn_id, op["id"])).fetchone()
                renamed[op["id"]] = (renamed.get(op["id"], (str(old[0]) if old else "",))[0], op["name"])
                db.execute("UPDATE zalo_label_links SET name=?, tag_name=? WHERE account_id=? AND label_id=?",
                           (op["name"], op["name"], conn_id, op["id"]))
            elif op["op"] == "recolor":
                db.execute("UPDATE zalo_label_links SET color=?, tag_color=? WHERE account_id=? AND label_id=?",
                           (op["color"], e["tag_color"], conn_id, op["id"]))
            elif op["op"] == "create":
                _save_link(db, {"account_id": conn_id, "label_id": r["id"], "tag_id": e["tag"], "name": op["name"],
                                "color": op["color"], "tag_name": op["name"], "tag_color": e["tag_color"],
                                "made": made.get(r["id"], 0)})
            else:
                _save_chat(db, conn_id, e["chat"], e["want"], e["tags"])
        state = state_of(conn_id)
        new = _with_renames(dict(state, version=state.get("version") if version is None else version), renamed)
        if new != state:
            _save_state(db, conn_id, new)
    _in_transaction(run)
    if len(results) < len(edits):
        failed.append(f"{len(edits) - len(results)} edits without an answer")
    return failed


def _tell(conn_id: str, on_rename: Optional[Callable[[Dict[str, str], List[dict]], None]], shown: List[dict]) -> None:
    """Pass the renames on, with the labels Zalo has now, then forget them. They are stored with the change itself, so a restart or an error in
    between only makes them wait for the next sync."""
    waiting = state_of(conn_id).get("renamed") or {}
    if not waiting:
        return
    if on_rename:
        on_rename({old: new for old, new in waiting.values()}, shown)

    def run(db):
        _save_state(db, conn_id, {k: v for k, v in state_of(conn_id).items() if k != "renamed"})
    _in_transaction(run)


def known_labels(conn_id: str) -> Optional[Set[str]]:
    """The label names of a Zalo account after its last sync, None when it was never synced."""
    if not state_of(conn_id).get("at"):
        return None
    with store._lock:
        return {str(r[0]) for r in store._conn().execute("SELECT name FROM zalo_label_links WHERE account_id=?",
                                                         (str(conn_id),)).fetchall()}


def _lost_most(conn_id: str, labels: List[dict]) -> bool:
    """The answer has no label at all, or under half of the labelled chats known here (10 or more)."""
    with store._lock:
        db = store._conn()
        links = db.execute("SELECT COUNT(*) FROM zalo_label_links WHERE account_id=?", (conn_id,)).fetchone()[0]
        chats = db.execute("SELECT COUNT(*) FROM zalo_label_chats WHERE account_id=? AND tag_id!=0", (conn_id,)).fetchone()[0]
    return bool(links and not labels) or (chats >= 10 and sum(len(lb["threads"]) for lb in labels) * 2 < chats)


def _edit_key(edit: dict) -> str:
    return json.dumps(edit["op"], sort_keys=True)


async def _readable(call: Callable[[str, dict], Awaitable[Any]]) -> bool:
    """After a refused write: does Zalo still answer at all? If not, it is not about that edit."""
    try:
        read_labels(await asyncio.wait_for(call("zalo_get_labels", {"refresh": True}), READ_TIMEOUT_S))
        return True
    except Exception:        # noqa: BLE001 - whatever it is, nothing gets through now
        return False


async def sync(conn_id: str, call: Callable[[str, dict], Awaitable[Any]], uid: str = "",
               on_rename: Optional[Callable[[Dict[str, str], List[dict]], None]] = None) -> Optional[List[dict]]:
    """One sync of one connection. `call(tool, args)` runs a tool of its javis-zalo, `on_rename({old: new}, labels)` hears
    of the labels that got another name, all of them at once (names can be swapped), and of the labels as they are then.
    Returns Zalo's labels as they are
    afterwards (for the bot's label cache), or None when the answer was not used. Raises when Zalo cannot be read or did
    not take every edit; the next call picks up from there. One at a time per connection (the caller's job)."""
    conn_id = str(conn_id)
    data = await asyncio.wait_for(call("zalo_get_labels", {"refresh": True}), READ_TIMEOUT_S)
    labels, version = read_labels(data), data.get("version")
    state = await asyncio.to_thread(state_of, conn_id)
    same_account = not (uid and state.get("uid") and uid != state["uid"])
    if same_account:
        # Zalo can still answer with the table from before our own last write: the owner did not change it back.
        last = state.get("version")
        if isinstance(version, (int, float)) and isinstance(last, (int, float)) and version < last:
            _stale[conn_id] = _stale.get(conn_id, 0) + 1
            if _stale[conn_id] < STALE_READS:
                return None
        # Most labels gone at once is believed the second time: one bad answer must not empty the inbox.
        if await asyncio.to_thread(_lost_most, conn_id, labels) and not _shrunk.get(conn_id):
            _shrunk[conn_id] = True
            return None
    _stale.pop(conn_id, None)
    _shrunk.pop(conn_id, None)

    edits = await asyncio.to_thread(pull, conn_id, labels, version, uid)
    shown, failed = data["labels"], []
    await asyncio.to_thread(_tell, conn_id, on_rename, shown)
    # The labels, the chats that go to one of them, then new labels and their chats. What Zalo refused before comes after
    # the others of its kind, the one refused longest ago first, so it holds up nothing else.
    keys = {_edit_key(e) for e in edits}
    known = _refused[conn_id] = {k: None for k in _refused.get(conn_id, {}) if k in keys}
    rank = {k: i for i, k in enumerate(known)}
    names = {e["op"]["name"]: rank[_edit_key(e)] for e in edits if e["op"]["op"] == "create" and _edit_key(e) in rank}

    def refused_at(e: dict) -> int:
        """Its place among the refused edits (a chat of a refused new label: that of the label), -1 when it is none."""
        return names.get(e["op"].get("name"), rank.get(_edit_key(e), -1))
    groups: List[List[dict]] = [[], [], [], [], [], []]
    for e in edits:
        chat = "chat" in e
        on_new = e["op"]["op"] == "create" or (chat and "name" in e["op"])
        groups[(3 if on_new else 0) + (2 if refused_at(e) >= 0 else int(chat))].append(e)
    for group in (groups[2], groups[5]):
        group.sort(key=refused_at)
    parts = [group[i:i + MAX_OPS] for group in groups for i in range(0, len(group), MAX_OPS)]
    refusals, missing = 0, set()     # `missing`: new labels refused just now, their chats have nowhere to go
    while parts:
        part = [e for e in parts.pop(0) if "chat" not in e or e["op"].get("name") not in missing]
        if not part:
            continue
        try:
            done = await asyncio.wait_for(call("zalo_edit_labels", {"ops": [e["op"] for e in part]}), WRITE_TIMEOUT_S)
            if not isinstance(done, dict) or not isinstance(done.get("results"), list):
                raise RuntimeError(str(done)[:300])
        except asyncio.TimeoutError:
            failed.append(f"no answer in {WRITE_TIMEOUT_S}s")
            break                    # it may have gone through: the next sync sees what Zalo has
        except Exception as ex:      # noqa: BLE001 - told to the caller below, after the rest had its turn
            refusals += 1
            if len(part) == 1:
                known.pop(_edit_key(part[0]), None)
                known[_edit_key(part[0])] = None
                if part[0]["op"]["op"] == "create":
                    missing.add(part[0]["op"]["name"])
            stop = refusals >= MAX_REFUSED or (refusals == 1 and not await _readable(call))
            if len(part) > 1 and not stop:       # halve until the refused edit stands alone
                parts[:0] = [part[:len(part) // 2], part[len(part) // 2:]]
                continue
            failed.append(f"{part[0]['op']['op']}: {type(ex).__name__}: {str(ex)[:300]}")
            if stop:
                break
            continue
        shown = done["labels"] if isinstance(done.get("labels"), list) else shown
        failed += await asyncio.to_thread(settle, conn_id, part, done)
        await asyncio.to_thread(_tell, conn_id, on_rename, shown)
    if failed:
        raise LabelSyncError("; ".join(failed)[:900])
    return shown
