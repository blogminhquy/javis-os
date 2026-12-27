"""Two-way sync between inbox tags and the chat labels of a personal Zalo account (2026-12-27).

    python tests/python/test_zalo_label_sync.py

A fake Zalo account stands in for javis-zalo: it answers `zalo_get_labels` and `zalo_edit_labels` in the shapes of
javis-zalo 1.18.0 (one label per chat, one versioned table). Every case edits one side or both, syncs, and reads both.
"""
import asyncio
import copy
import os
import tempfile

from _paths import ROOT, SERVER  # noqa: F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-labels-")

import conversations as C  # noqa: E402
import zalo_label_sync as S  # noqa: E402

fails = []


def check(name, cond, detail=None):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond or detail is None else f"  [{detail}]"))
    if not cond:
        fails.append(name)


class Zalo:
    """One Zalo account: labels in order, one label per chat, a version that grows with every write."""

    def __init__(self):
        self.labels, self.version, self.clock, self.writes, self.refuse, self.down = [], 1, 1700000000000, 0, set(), False
        self.serve = None       # an old answer to give instead of the real one
        self.batches = []       # the edits of every write asked for, refused ones too

    def add(self, name, color="#d91b1b", *chats):
        # javis-zalo and the app give a new label the id after the highest one, so a deleted label's id comes back.
        lb = {"id": max([x["id"] for x in self.labels] + [0]) + 1, "name": name, "emoji": "", "color": color,
              "createTime": self.clock, "threads": []}
        self.clock += 1000
        self.labels.append(lb)
        self.version += 1
        for c in chats:
            self.put(name, c)
        return lb

    def get(self, name):
        return next((x for x in self.labels if x["name"] == name), None)

    def put(self, name, chat):
        self.version += 1
        for x in self.labels:
            x["threads"] = [t for t in x["threads"] if t["threadId"] != chat]
        if name:
            self.get(name)["threads"].append({"threadId": chat, "threadType": 1 if chat.startswith("G") else 0})

    def label_of(self, chat):
        return next((x["name"] for x in self.labels if any(t["threadId"] == chat for t in x["threads"])), "")

    def names(self):
        return [x["name"] for x in self.labels]

    def answer(self):
        return {"count": len(self.labels), "labels": copy.deepcopy(self.labels), "version": self.version, "cached": False}

    async def call(self, tool, args):
        if self.down:
            raise RuntimeError("Not logged in")
        if tool == "zalo_get_labels":
            assert args == {"refresh": True}
            return self.serve or self.answer()
        assert tool == "zalo_edit_labels" and args["ops"], (tool, args)
        self.batches.append(args["ops"])
        if any(o["op"] in ("create", "rename") and o["name"] in self.refuse for o in args["ops"]):
            raise RuntimeError("Zalo refused the name")
        results = [self.edit(o) for o in args["ops"]]
        self.writes += 1
        self.version += 1
        return dict(self.answer(), changed=True, results=results)

    def edit(self, o):
        by_name = next((x for x in self.labels if x["name"].lower() == str(o.get("name", "")).lower()), None)
        lb = next((x for x in self.labels if x["id"] == o.get("id")), None) if "id" in o else by_name
        if o["op"] == "create":
            return {"op": "create", "ok": True, "id": (by_name or self.add(o["name"], o["color"]))["id"]}
        if o["op"] == "clear":
            self.put("", o["threadId"])
            return {"op": "clear", "ok": True}
        if lb is None:
            return {"op": o["op"], "ok": False, "error": "not_found"}
        if o["op"] == "rename":
            if by_name not in (None, lb):
                return {"op": "rename", "ok": False, "error": "duplicate", "id": by_name["id"]}
            lb["name"] = o["name"]
        elif o["op"] == "recolor":
            lb["color"] = o["color"]
        elif o["op"] == "delete":
            self.labels.remove(lb)
        else:
            assert o["threadType"] == (1 if o["threadId"].startswith("G") else 0), o
            self.put(lb["name"], o["threadId"])
        return {"op": o["op"], "ok": True, "id": lb["id"]}


def chat(conn, thread, channel="zalo_personal"):
    C.ghi_su_kien({"channel": channel, "account_id": conn, "chat_type": "group" if thread.startswith("G") else "private",
                   "external_chat_id": thread, "external_user_id": thread, "sender_name": thread,
                   "external_message_id": f"{conn}-{thread}-1", "sender_type": "customer", "text": "hi"})
    return C.conversation_id_of(channel, conn, thread)


def tags(cid):
    return [t["name"] for t in C.conversation_tags([cid]).get(cid, [])]


def tag(name):
    return next((t for t in C.list_tags() if t["name"] == name), None)


def on(cid, name, yes=True):
    return C.set_conversation_tag(cid, tag(name)["id"], yes)


renamed = []


def sync(conn, zalo, uid=""):
    return asyncio.run(S.sync(conn, zalo.call, uid=uid, on_rename=lambda names, _now: renamed.extend(names.items())))


def fresh():
    """Empty tag list, no chats, nothing synced."""
    with C._lock:
        db = C._conn()
        for t in ("inbox_tags", "conversation_tags", "zalo_label_links", "zalo_label_chats", "conversations", "messages", "customers"):
            db.execute(f"DELETE FROM {t}")
        db.execute("DELETE FROM sync_state")
        db.commit()
    renamed.clear()


def settled(zalo, conn="acc"):
    """One more sync changes nothing: no write, same names on both sides."""
    w, before = zalo.writes, C.list_tags()
    sync(conn, zalo)
    return zalo.writes == w and C.list_tags() == before


# ---- colours ----
check("Zalo's own colours map to the same tag colour and back",
      all(S.tag_color_of(h) == c for c, h in S.ZALO_COLORS.items()) and set(S.ZALO_COLORS) == set(C.TAG_COLORS))
check("a colour nobody knows is gray", S.tag_color_of("") == S.tag_color_of("red") == S.tag_color_of("#zzzzzz") == "gray")

# ---- first sync: nothing is lost on either side ----
fresh()
z = Zalo()
z.add("Customer", "#d91b1b", "u1", "G1", "u-not-in-javis")
z.add("Family", "#fac000", "u2")
a, b, c, g = chat("acc", "u1"), chat("acc", "u2"), chat("acc", "u3"), chat("acc", "G1")
C.create_tag("VIP", "purple")
C.create_tag("family", "blue")
on(b, "VIP")
on(c, "VIP")
sync("acc", z)
check("labels become tags, a name both sides had is one tag", sorted(t["name"] for t in C.list_tags()) == ["Customer", "VIP", "family"],
      C.list_tags())
check("the tag gets the label's colour, a tag that was there keeps its own",
      (tag("Customer")["color"], tag("family")["color"]) == ("red", "blue"))
check("labelled chats get the tag, groups too", tags(a) == ["Customer"] and tags(g) == ["Customer"], (tags(a), tags(g)))
check("a chat with both keeps its Zalo label and its tag", sorted(tags(b)) == ["VIP", "family"] and z.label_of("u2") == "Family")
check("a tagged chat without a label gets one on Zalo", z.label_of("u3") == "VIP" and z.get("VIP")["color"] == S.ZALO_COLORS["purple"])
check("a labelled chat Javis never saw is left alone", z.label_of("u-not-in-javis") == "Customer")
check("a second sync changes nothing", settled(z))
check("one write did all of the labels and one the chats", z.writes == 2, z.writes)

# ---- changed on Zalo ----
z.get("Customer")["name"] = "Buyer"
z.get("Buyer")["color"] = "#4bc377"
z.version += 1
sync("acc", z)
check("renamed and recoloured on Zalo: the same tag follows", tags(a) == ["Buyer"] and tag("Buyer")["color"] == "green"
      and not tag("Customer"), C.list_tags())
check("the rename is told, so a bot's list of labels to stay out of can follow", renamed == [("Customer", "Buyer")], renamed)
z.put("Family", "u1")
sync("acc", z)
check("moved to another label on Zalo", tags(a) == ["family"], tags(a))
z.put("", "u1")
sync("acc", z)
check("taken off on Zalo", tags(a) == [])
z.add("New", "#0068ff", "u1")
sync("acc", z)
check("made on Zalo and put on a chat", tags(a) == ["New"] and tag("New")["color"] == "blue")
late = chat("acc", "u-not-in-javis")
sync("acc", z)
check("a chat that turns up later gets its label's tag", tags(late) == ["Buyer"], tags(late))
z.labels.remove(z.get("New"))
z.version += 1
sync("acc", z)
check("deleted on Zalo: the tag goes too", tags(a) == [] and not tag("New"))
check("settled after changes on Zalo", settled(z))

# ---- changed in Javis ----
renamed.clear()
C.update_tag(tag("Buyer")["id"], name="Regular", color="teal")
sync("acc", z)
check("renamed and recoloured in Javis: the label follows with its chats", z.label_of("G1") == "Regular" and not z.get("Buyer")
      and z.get("Regular")["color"] == S.ZALO_COLORS["teal"] and renamed == [("Buyer", "Regular")], (z.labels, renamed))
on(a, "Regular")
sync("acc", z)
check("put on in Javis", z.label_of("u1") == "Regular")
on(a, "VIP")
sync("acc", z)
check("one label per chat: a new tag replaces the old one on both sides", tags(a) == ["VIP"] and z.label_of("u1") == "VIP",
      (tags(a), z.label_of("u1")))
on(a, "VIP", False)
sync("acc", z)
check("taken off in Javis", z.label_of("u1") == "")
C.create_tag("Draft", "gray")
sync("acc", z)
check("a tag no Zalo chat has is not sent to Zalo", not z.get("Draft"))
on(g, "Draft")
sync("acc", z)
check("and is made there the first time a Zalo chat gets it, for a group too", z.label_of("G1") == "Draft", z.labels)
C.delete_tag(tag("Draft")["id"])
sync("acc", z)
check("deleted in Javis: the label goes too", not z.get("Draft") and z.label_of("G1") == "" and not tag("Draft"))
check("settled after changes in Javis", settled(z))

# ---- a chat that had two tags from before ----
on(b, "family")
with C._lock:
    C._conn().execute("INSERT OR IGNORE INTO conversation_tags VALUES(?,?,?)", (b, tag("VIP")["id"], 5.0))
    C._conn().commit()
sync("acc", z)
on(b, "family", False)
sync("acc", z)
check("taking the label's tag off leaves the other one as the label", tags(b) == ["VIP"] and z.label_of("u2") == "VIP",
      (tags(b), z.label_of("u2")))

# ---- both sides at once ----
z.get("Regular")["name"] = "Zalo name"
z.version += 1
C.update_tag(tag("Regular")["id"], name="Javis name")
sync("acc", z)
check("renamed on both sides: Javis wins", bool(z.get("Javis name")) and not z.get("Zalo name") and not tag("Zalo name"), z.names())
z.put("VIP", "u1")
on(a, "Javis name")
sync("acc", z)
check("a chat changed on both sides: Javis wins", z.label_of("u1") == "Javis name" and tags(a) == ["Javis name"])
z.get("VIP")["name"], z.get("Family")["name"] = "Family", "VIP"      # swapped in the app
z.version += 1
before = {n: z.label_of(n) for n in ("u1", "u2", "u3")}
sync("acc", z)
check("two names swapped on Zalo stay two tags with the right chats",
      {n: (tags(i) or [""])[0].lower() for n, i in (("u1", a), ("u2", b), ("u3", c))} == {k: v.lower() for k, v in before.items()},
      (before, tags(a), tags(b), tags(c)))
check("settled after changes on both", settled(z))

# ---- things that go wrong ----
z.down = True
C.update_tag(tag("Javis name")["id"], name="Offline edit")
try:
    sync("acc", z)
    check("an unreachable Zalo is an error", False)
except RuntimeError as e:
    check("an unreachable Zalo is an error", "Not logged in" in str(e))
z.down = False
sync("acc", z)
check("and the edit made meanwhile goes out later", bool(z.get("Offline edit")), z.names())

C.create_tag("Refused", "red")
C.create_tag("Fine", "red")
z.refuse = {"Refused"}
on(a, "Refused")
on(c, "Fine")
for _ in range(2):
    try:
        sync("acc", z)
        check("a refused edit is told", False)
    except S.LabelSyncError as e:
        check("a refused edit is told", "refused" in str(e), e)
check("one refused name does not hold up the others", z.label_of("u3") == "Fine", z.labels)
check("the refused tag stays in Javis", tags(a) == ["Refused"])
z.refuse = set()
sync("acc", z)
check("and goes out once Zalo takes it", z.label_of("u1") == "Refused")

real = z.answer()
z.serve = dict(real, version=1, labels=[])
sync("acc", z)
check("an answer older than our last write is not used", tags(a) == ["Refused"])
z.serve = {"labels": [], "version": real["version"] + 5}
sync("acc", z)
check("no labels at all is not believed the first time", tags(a) == ["Refused"])
z.serve = None
sync("acc", z)
check("and one good answer later nothing was lost", tags(a) == ["Refused"] and settled(z))
z.serve = {"error": "boom"}
try:
    sync("acc", z)
    check("an answer without a label list is an error, never an empty list", False)
except RuntimeError:
    check("an answer without a label list is an error, never an empty list", tags(a) == ["Refused"])
z.serve = None
for name in z.names():
    z.labels.remove(z.get(name))
z.version += 1
sync("acc", z)
sync("acc", z)
check("every label really deleted on Zalo is believed the second time", tags(a) == [] and tags(c) == [], C.list_tags())

# ---- a write that got through although its answer was lost ----
fresh()
z = Zalo()
a = chat("acc", "u1")
z.add("One", "#d91b1b")
sync("acc", z)
C.create_tag("Two", "blue")
on(a, "Two")
C.update_tag(tag("One")["id"], name="Uno")
real_call = z.call


async def lost(tool, args):
    out = await real_call(tool, args)
    if tool == "zalo_edit_labels":
        raise RuntimeError("socket closed")
    return out
z.call = lost
try:
    sync("acc", z)
except S.LabelSyncError:
    pass
z.call = real_call
sync("acc", z)
check("a write whose answer was lost is not made twice", sorted(z.names()) == ["Two", "Uno"] and z.label_of("u1") == "Two"
      and len(C.list_tags()) == 2 and settled(z), (z.names(), C.list_tags()))

# ---- several Zalo accounts and other channels share the tag list ----
fresh()
z1, z2 = Zalo(), Zalo()
z1.add("VIP", "#d91b1b", "u1")
z2.add("VIP", "#0068ff", "w1")
z2.add("Only two", "#0068ff")
p, q, m = chat("one", "u1"), chat("two", "w1"), chat("page", "m1", "messenger")
sync("one", z1)
sync("two", z2)
check("one tag for both accounts, no label copied to an account that does not use it",
      len(C.list_tags()) == 2 and z1.names() == ["VIP"] and tags(p) == tags(q) == ["VIP"], (C.list_tags(), z1.names()))
C.create_tag("Late", "gray")
on(m, "VIP")
on(m, "Late")
check("other channels still carry several tags", tags(m) == ["VIP", "Late"], tags(m))
C.update_tag(tag("VIP")["id"], name="Gold", color="yellow")
sync("one", z1)
sync("two", z2)
check("renamed in Javis: every account follows", z1.names()[0] == "Gold" and z2.names()[0] == "Gold")
z2.get("Gold")["name"] = "Silver"
z2.version += 1
sync("two", z2)
sync("one", z1)
check("renamed in one Zalo app: only that account's chats move", tags(q) == ["Silver"] and tags(p) == ["Gold"]
      and sorted(tags(m)) == ["Gold", "Late"] and z1.label_of("u1") == "Gold", (tags(p), tags(q), tags(m), z1.names()))
z1.labels.remove(z1.get("Gold"))
z1.version += 1
sync("one", z1)
sync("one", z1)
check("deleted in the Zalo app: a tag another channel uses stays there", tags(p) == [] and "Gold" in tags(m))
check("the inbox says which accounts keep to one tag", sorted(C.one_tag_accounts()) == ["zalo_personal:one", "zalo_personal:two"])
check("and which tags are Zalo labels", tag("Silver").get("zalo") is True and "zalo" not in tag("Late"), C.list_tags())
S.forget_accounts(["one"])
check("a removed connection is forgotten", C.one_tag_accounts() == ["zalo_personal:one"] and "zalo" not in tag("Silver"))

# ---- another Zalo account signs in on the same connection ----
fresh()
z = Zalo()
z.add("Mine", "#d91b1b", "u1")
a = chat("acc", "u1")
sync("acc", z, uid="1000")
other = Zalo()
other.add("Theirs", "#0068ff", "x1")
x = chat("acc", "x1")
sync("acc", other, uid="2000")
check("nothing of the first account is written to the second", other.writes == 0 and other.names() == ["Theirs"] and tags(a) == ["Mine"])
check("and the second one's labels come in", tags(x) == ["Theirs"])

# ---- a deleted chat ----
C.delete_conversation(x)
sync("acc", other, uid="2000")
check("a chat deleted in Javis keeps its label on Zalo", other.label_of("x1") == "Theirs")

# ---- names that move from one label to another ----
def three(conn="acc"):
    """A fresh inbox and account: labels A, B and D, each on one chat, synced."""
    fresh()
    zz = Zalo()
    ids = {}
    for name, thread in (("A", "u1"), ("B", "u2"), ("D", "u3")):
        ids[name] = chat(conn, thread)
        zz.add(name, "#d91b1b", thread)
    sync(conn, zz)
    renamed.clear()
    return zz, ids


def pairs(zz, ids):
    """`{chat: (its tag, its label)}` in the order of `three`."""
    return [("/".join(tags(cid)), zz.label_of(t)) for cid, t in zip(ids.values(), ("u1", "u2", "u3"))]


for first, second in ((("B", "C"), ("A", "B")), (("A", "B"), ("D", "A"))):
    for reverse in (False, True):
        z, ids = three()
        if reverse:
            z.labels.reverse()
        by = {x["name"]: x for x in z.labels}
        by[first[0]]["name"], by[second[0]]["name"] = first[1], second[1]
        if first == ("A", "B"):
            by["B"]["name"] = "C"
        z.version += 1
        want = [z.label_of(t) for t in ("u1", "u2", "u3")]
        sync("acc", z)
        check(f"a chain of new names in the Zalo app ({first}, {second}, reversed={reverse}) mixes nothing up",
              pairs(z, ids) == [(n, n) for n in want] and settled(z) and len(C.list_tags()) == 3, (want, pairs(z, ids)))
        z, ids = three()
        if reverse:
            z.labels.reverse()
        if first == ("A", "B"):
            C.update_tag(tag("B")["id"], name="C")
        C.update_tag(tag(first[0])["id"], name=first[1])
        C.update_tag(tag(second[0])["id"], name=second[1])
        sync("acc", z)
        check(f"the same chain in Javis ({first}, {second}, reversed={reverse}) reaches Zalo in one go",
              pairs(z, ids) == [(n, n) for n in want] and settled(z) and len(C.list_tags()) == 3, (want, pairs(z, ids)))
z, ids = three()
ta, tb = tag("A")["id"], tag("B")["id"]
C.update_tag(ta, name="x")
C.update_tag(tb, name="A")
C.update_tag(ta, name="B")
sync("acc", z)
check("two names swapped in Javis", pairs(z, ids) == [("B", "B"), ("A", "A"), ("D", "D")] and settled(z), pairs(z, ids))
check("and the bots hear of the swap as a whole", dict(renamed) == {"A": "B", "B": "A"}, renamed)
for long_first in (True, False):
    fresh()
    long, z = "L" * 39 + "x", Zalo()     # a name as long as a tag can be leaves no room for a number behind it
    for name, thread in ((long, "u1"), ("B", "u2")) if long_first else (("B", "u2"), (long, "u1")):
        z.add(name, "#d91b1b", thread)
        chat("acc", thread)
    sync("acc", z)
    tl, tb = tag(long)["id"], tag("B")["id"]
    C.update_tag(tl, name="x")
    C.update_tag(tb, name=long)
    C.update_tag(tl, name="B")
    asyncio.run(asyncio.wait_for(S.sync("acc", z.call), 10))
    check(f"the same with a name of 40 characters (long name first: {long_first})",
          (z.label_of("u1"), z.label_of("u2")) == ("B", long) and settled(z), z.names())

z, ids = three()
z.add("New", "#0068ff", "u9")
C.update_tag(tag("A")["id"], name="New")
sync("acc", z)
check("a tag renamed to a label just made in the app: no endless refusal, no chat without its label",
      settled(z) and pairs(z, ids)[1:] == [("B", "B"), ("D", "D")] and pairs(z, ids)[0][0] == pairs(z, ids)[0][1] != "", pairs(z, ids))

# ---- the id of a deleted label comes back on a new one ----
z, ids = three()
z.labels.remove(z.get("D"))
z.add("E", "#0068ff", "u1")
sync("acc", z)
check("a new label with the id of a deleted one is a new tag, not a rename", pairs(z, ids) == [("E", "E"), ("B", "B"), ("", "")]
      and renamed == [] and settled(z) and not tag("D"), (pairs(z, ids), renamed))
z.labels.remove(z.get("E"))
z.add("E", "#0068ff", "u1")
sync("acc", z)
check("deleted and made again with the same name: still that tag", pairs(z, ids)[0] == ("E", "E") and settled(z))

# ---- a rename whose answer was lost is told to the bots ----
z, ids = three()
C.update_tag(tag("A")["id"], name="Anna")
real_call = z.call
z.call = lost
try:
    sync("acc", z)
except S.LabelSyncError:
    pass
z.call = real_call
sync("acc", z)
check("a rename that went through without an answer is still told", renamed == [("A", "Anna")], renamed)


def broken(_names, _now):
    raise OSError("disk full")


z.get("Anna")["name"] = "Ann"
z.version += 1
try:
    asyncio.run(S.sync("acc", z.call, on_rename=broken))
    check("a listener that fails is an error", False)
except OSError:
    check("a listener that fails is an error", tag("Ann") is not None)
renamed.clear()
sync("acc", z)
sync("acc", z)
check("and hears it on the next sync, once", renamed == [("Anna", "Ann")], renamed)

# ---- a tag deleted in Javis after its chats were moved in the app ----
fresh()
z = Zalo()
for name, threads in (("Old", ("u1", "u2", "u4")), ("New", ("u3",))):
    z.add(name, "#d91b1b", *threads)
two = {t: chat("acc", t) for t in ("u1", "u2", "u3", "u4")}
C.create_tag("Other")
with C._lock:                            # u4 has a second tag from before labels were synced
    C._conn().execute("INSERT INTO conversation_tags(conversation_id, tag_id, created_at) VALUES(?,?,1)", (two["u4"], tag("Other")["id"]))
    C._conn().commit()
sync("acc", z)
z.put("New", "u1")
z.put("New", "u2")
C.delete_tag(tag("Old")["id"])
sync("acc", z)
check("chats moved in the app, then the old tag deleted in Javis: they keep the new label",
      [z.label_of(t) for t in two] == ["New", "New", "New", "Other"] and [tags(i) for i in two.values()] ==
      [["New"], ["New"], ["New"], ["Other"]] and not z.get("Old") and settled(z), (z.labels, [tags(i) for i in two.values()]))

# ---- a chat that is new in the inbox ----
z, ids = three()
z.put("B", "u7")
new = chat("acc", "u7")
on(new, "D")
sync("acc", z)
check("a label the inbox never showed is not replaced by the tag put on meanwhile", z.label_of("u7") == "B"
      and sorted(tags(new)) == ["B", "D"] and settled(z), (z.label_of("u7"), tags(new)))
on(new, "A")
sync("acc", z)
check("a tag picked after that is", z.label_of("u7") == "A" and tags(new) == ["A"])

# ---- several edits Zalo refuses ----
z, ids = three()
z.refuse = {"No1", "No2", "No3", "No4"}
more = [chat("acc", f"m{i}") for i in range(8)]
for i, cid in enumerate(more):
    C.create_tag(f"No{i + 1}" if i < 4 else f"Yes{i}", "red")
    on(cid, f"No{i + 1}" if i < 4 else f"Yes{i}")
on(ids["A"], "B")
try:
    sync("acc", z)
    check("refused edits are told", False)
except S.LabelSyncError:
    check("refused edits are told", True)
check("four refused names do not hold up the rest", z.label_of("u1") == "B" and
      [z.label_of(f"m{i}") for i in range(8)] == ["", "", "", "", "Yes4", "Yes5", "Yes6", "Yes7"], z.names())
z.batches.clear()
on(ids["A"], "D")
try:
    sync("acc", z)
except S.LabelSyncError:
    pass
check("the next sync sends what is fine first", z.label_of("u1") == "D" and all(
    o.get("name") not in z.refuse for o in z.batches[0] if o["op"] == "create"), z.batches[0])
real_call = z.call


async def no_write(tool, args):
    if tool == "zalo_edit_labels":
        z.batches.append(args["ops"])
        raise RuntimeError("refused")
    return await real_call(tool, args)
z.call, tries = no_write, []
many = [chat("acc", f"n{i}") for i in range(60)]
for cid in many:
    on(cid, "B")
z.batches.clear()
try:
    sync("acc", z)
except S.LabelSyncError:
    pass
check("an account that takes no write at all is not hammered", 5 < len(z.batches) <= S.MAX_REFUSED, len(z.batches))
z.call = real_call
for i in range(40):                      # more refused names than one sync tries
    z.refuse.add(f"Bad{i}")
    C.create_tag(f"Bad{i}")
    on(chat("acc", f"b{i}"), f"Bad{i}")
for i in range(6):
    if i == 5:
        C.create_tag("Fine")
        on(chat("acc", "fine"), "Fine")
    try:
        sync("acc", z)
    except S.LabelSyncError:
        pass
    if not i:
        check("40 refused names do not hold up chats that go to a label Zalo has", all(z.label_of(f"n{k}") == "B" for k in range(60)))
check("nor, once they are known, a new name", z.label_of("fine") == "Fine", z.names())
many = [chat("acc", f"n{i}") for i in range(60, 70)]
for cid in many:
    on(cid, "B")
z.call = no_write


async def gone(tool, args):
    if tool == "zalo_edit_labels":
        z.batches.append(args["ops"])
        z.down = True
    return await real_call(tool, args)
z.call = gone
z.batches.clear()
try:
    sync("acc", z)
except S.LabelSyncError:
    pass
check("a session that died is not tried again and again", len(z.batches) == 1, len(z.batches))
z.call, z.down, z.refuse = real_call, False, set()
sync("acc", z)
check("and everything goes out afterwards", all(z.label_of(f"n{i}") == "B" for i in range(70)) and z.label_of("m0") == "No1"
      and settled(z))

# ---- the tag list is full ----
z, ids = three()
C.MAX_INBOX_TAGS, room = 3, C.MAX_INBOX_TAGS
z.add("Too many", "#0068ff", "u1")
sync("acc", z)
sync("acc", z)
check("a label that finds no room in the tag list keeps its chats", z.label_of("u1") == "Too many" and len(C.list_tags()) == 3, z.labels)
C.MAX_INBOX_TAGS = room
sync("acc", z)
check("and becomes a tag once there is room", pairs(z, ids)[0] == ("Too many", "Too many"), pairs(z, ids))
fresh()
z = Zalo()
C.MAX_INBOX_TAGS = 3
for name in ("t1", "t2", "t3"):
    C.create_tag(name)
z.add("Real label", "#d91b1b", "u1", "u2")
full = [chat("acc", t) for t in ("u1", "u2")]
for cid in full:
    on(cid, "t1")
sync("acc", z)
check("no room at the first sync: the label is left alone", z.label_of("u1") == "Real label" and tags(full[0]) == ["t1"])
on(full[1], "t2")
sync("acc", z)
check("a tag picked while there is no room still goes to Zalo", z.label_of("u2") == "t2" and z.label_of("u1") == "Real label", z.labels)
C.delete_tag(tag("t3")["id"])
sync("acc", z)
C.MAX_INBOX_TAGS = room
check("room again: the chat keeps its label and its tag", z.label_of("u1") == "Real label" and sorted(tags(full[0])) == ["Real label", "t1"]
      and settled(z), (z.labels, tags(full[0])))

print()
if fails:
    print(f"FAIL - test_zalo_label_sync: {len(fails)}")
    raise SystemExit(1)
print("OK - test_zalo_label_sync: all pass")
