"""Team notifications must carry the team's brain so clicking them switches brains.

When a team notice is filed via `_team_notify` -> `_bo_vao_hom_thu`, the caller passes only
`web:<session_id>` without `brain`. Without resolving `brain` from the session store, the item is
saved with `brain=""` and `GET /inbox` omits `brain_ui`, so clicking the notification while viewing
another brain opens the Teams page in the wrong brain and shows "Team deleted".
"""
import asyncio
import os
import sys
import tempfile

_tmp = tempfile.mkdtemp(prefix="javis-team-noti-brain-")
os.environ["JAVIS_STATE_DIR"] = _tmp

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _paths  # noqa: E402,F401

import inbox  # noqa: E402
import main  # noqa: E402

fails = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name}" + (f" ({detail})" if detail else ""))
        fails.append(name)


brain_dir = os.path.join(_tmp, "brains", "CMO")
os.makedirs(brain_dir, exist_ok=True)
store = main.get_store()
sid = store.create_session(title="CMO Team", brain=brain_dir, channel="team:tm_test123")

# 1. Existing notice stored with empty brain still resolves brain_ui in GET /inbox.
legacy = inbox.add(
    'Nhóm "CMO Team" xin duyệt: Test legacy notice',
    kind="report",
    session_id=sid,
    source="team",
    label="Team",
    channel="team:tm_test123",
    brain="",
    read=False,
)
res = main.inbox_list(limit=20)
by_id = {it["id"]: it for it in res["items"]}
expected_ui = main._brain_ui_value(brain_dir)
check(
    "GET /inbox resolves brain_ui from session_id when stored brain is empty",
    by_id.get(legacy["id"], {}).get("brain_ui") == expected_ui,
    by_id.get(legacy["id"]),
)

# 2. _bo_vao_hom_thu fills brain from session when caller omits brain (like _team_notify).
item = asyncio.run(
    main._bo_vao_hom_thu(
        f"{main.WEB_CHAT_PREFIX}{sid}",
        'Điều phối gọi bạn trong nhóm "CMO Team": Cần chốt bài',
        kind="report",
        label="Team",
        source="team",
        group="question",
        level="urgent",
    )
)
check(
    "_bo_vao_hom_thu saves session brain when brain argument is empty",
    bool(item) and item.get("brain") == brain_dir,
    item,
)
res2 = main.inbox_list(limit=20)
by_id2 = {it["id"]: it for it in res2["items"]}
check(
    "newly filed team notice returns matching brain_ui in GET /inbox",
    bool(item) and by_id2.get(item["id"], {}).get("brain_ui") == expected_ui,
    by_id2.get(item["id"]) if item else None,
)

if fails:
    sys.exit(1)
print("ALL OK")
