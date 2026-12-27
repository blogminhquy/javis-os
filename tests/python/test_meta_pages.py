"""Test connector Facebook Trang (Graph API) BYO app (v0.9.90). Chạy tay / CI:

    python tests/run.py meta_pages

KHÔNG mạng (giả _get/_post). Phủ: catalog connector hợp lệ (provider meta, scope Trang, guide
localhost), plugin nạp đủ 5 tool + đúng min_mode (đọc readonly, đăng/trả lời full), gate chưa-kết-
nối, chọn Trang (1 Trang tự lấy, nhiều Trang bắt chỉ rõ), đăng bài dùng token Trang, trả lời
bình luận, đọc bình luận suy Trang từ post_id, và fb_pages_list KHÔNG lộ access_token của Trang.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - nạp server/ vào sys.path (xem tests/python/_paths.py)
import asyncio
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-metapages-"))

_fails = []
def check(n, c):
    print(("ok  " if c else "FAIL ") + n)
    if not c: _fails.append(n)


# ---- 1. Connector: đã dọn sang kho ----
# Khuôn connector `facebook-pages` rời `system/mcp-catalog.json` ở 0.55.36 và giờ sống trong gói
# `javis.facebook-pages` của repo kho (blogminhquy/javis-store). Những assert về HÌNH DẠNG của nó
# (provider, scope, fields, default_perm, phân loại tool, chữ cảnh báo) đi theo dữ liệu sang đó:
# `tools/kiem-tra.py` của repo kho chạy đúng các phép kiểm ấy trên mọi Pull Request.
#
# Giữ lại ở đây là giả vờ: dữ liệu đổi được trong kho mà KHÔNG cần bản Javis mới, nên một test
# ở repo này chỉ canh được bản chụp lúc dọn nhà chứ không canh được thứ người dùng thật sự cài.
# Phần bên dưới - plugin đi kèm - vẫn là mã của app nên vẫn kiểm ở đây.


# ---- 2. Plugin nạp + min_mode ----
spec = importlib.util.spec_from_file_location(
    "meta_pages_graph_test", str(ROOT / "system" / "plugins" / "meta-pages-graph" / "plugin.py"))
plug = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plug)


class _Ctx:
    def __init__(self): self.tools = []
    def register_tool(self, name, description, handler, schema=None, min_mode="readonly", check_fn=None, **k):
        self.tools.append({"name": name, "handler": handler, "min_mode": min_mode, "check_fn": check_fn})


ctx = _Ctx()
plug.register(ctx)
_real_rupload = plug._rupload   # later sections swap in fakes; the streaming check below needs the real one
_real_multipart = plug._post_multipart
byname = {t["name"]: t for t in ctx.tools}
check("plugin: đủ 13 tool", set(byname) == {"fb_pages_list", "fb_page_posts", "fb_page_comments",
                                            "fb_page_scheduled", "fb_page_insights", "fb_page_ig_posts", "fb_page_post", "fb_page_photo", "fb_page_album",
                                            "fb_page_video", "fb_page_edit", "fb_page_delete",
                                            "fb_page_reply"})
check("plugin: tool đọc = readonly",
      all(byname[n]["min_mode"] == "readonly" for n in ("fb_pages_list", "fb_page_posts", "fb_page_comments",
                                                         "fb_page_scheduled", "fb_page_insights", "fb_page_ig_posts")))
check("plugin: tool ghi (đăng/ảnh/album/video/sửa/xoá/trả lời) = full",
      all(byname[n]["min_mode"] == "full"
          for n in ("fb_page_post", "fb_page_photo", "fb_page_album", "fb_page_video",
                    "fb_page_edit", "fb_page_delete", "fb_page_reply")))

# chưa kết nối → _check chặn
plug._connected_id = lambda: None
plug._messenger_pages = lambda: []
check("plugin: _check chặn khi chưa nối Fanpage nào", "Chưa nối Fanpage" in (plug._check() or ""))


# ---- 3. Handler (giả token + _get/_post, không mạng) ----
async def handler_tests():
    plug._connected_id = lambda: "cfbp"
    async def _fake_token(): return "USERTOK"
    plug._token = _fake_token

    calls = {}
    pages_data = {"data": [{"id": "P1", "name": "Shop A", "category": "Retail",
                            "access_token": "PTOKA", "tasks": ["MANAGE", "CREATE_CONTENT"]}]}

    async def _fake_get(path, params, token):
        calls["get"] = (path, params, token)
        if path == "me/accounts":
            return pages_data
        if path.endswith("/feed"):
            return {"data": [{"id": "P1_10", "message": "hi", "permalink_url": "http://x"}]}
        if path.endswith("/comments"):
            return {"data": [{"id": "c1", "message": "hay qua", "from": {"name": "Khach"}}]}
        return {"data": []}

    async def _fake_post(path, data, token):
        calls["post"] = (path, data, token)
        return {"id": "NEWID"}

    plug._get = _fake_get
    plug._post = _fake_post

    # fb_pages_list: KHÔNG lộ access_token của Trang
    r_list = await plug._list({}, None)
    check("fb_pages_list: có tên Trang", "Shop A" in r_list)
    check("fb_pages_list: KHÔNG lộ page access_token", "PTOKA" not in r_list)

    # _resolve_page: 1 Trang → tự lấy, dùng token Trang
    pid, ptok, pname, err = await plug._resolve_page({}, "USERTOK")
    check("_resolve_page: 1 Trang tự lấy + token Trang", pid == "P1" and ptok == "PTOKA" and err is None)

    # fb_page_posts: gọi feed bằng TOKEN TRANG (không phải token cá nhân)
    await plug._posts({}, None)
    check("fb_page_posts: dùng token Trang gọi P1/feed",
          calls["get"][0] == "P1/feed" and calls["get"][2] == "PTOKA")

    # fb_page_comments: suy Trang từ post_id P1_10, đọc P1_10/comments
    await plug._comments({"post_id": "P1_10"}, None)
    check("fb_page_comments: đọc {post}/comments bằng token Trang",
          calls["get"][0] == "P1_10/comments" and calls["get"][2] == "PTOKA")
    r_noid = await plug._comments({}, None)
    check("fb_page_comments: thiếu post_id → ERROR", r_noid.startswith("ERROR"))

    # fb_page_post: POST P1/feed bằng token Trang, có message
    r_pub = await plug._publish({"message": "Xin chao ca nha"}, None)
    check("fb_page_post: POST P1/feed + token Trang + message",
          calls["post"][0] == "P1/feed" and calls["post"][2] == "PTOKA"
          and calls["post"][1].get("message") == "Xin chao ca nha")
    check("fb_page_post: trả ok + post_id", '"ok": true' in r_pub.lower() and "NEWID" in r_pub)
    r_pub_empty = await plug._publish({}, None)
    check("fb_page_post: thiếu message/link → ERROR", r_pub_empty.startswith("ERROR"))

    # fb_page_reply: POST {comment}/comments
    r_rep = await plug._reply({"comment_id": "c1", "message": "Cam on ban"}, None)
    check("fb_page_reply: POST c1/comments + token Trang",
          calls["post"][0] == "c1/comments" and calls["post"][2] == "PTOKA"
          and calls["post"][1].get("message") == "Cam on ban")
    check("fb_page_reply: trả ok + reply_id", '"ok": true' in r_rep.lower() and "NEWID" in r_rep)
    r_rep_nomsg = await plug._reply({"comment_id": "c1"}, None)
    check("fb_page_reply: thiếu message → ERROR", r_rep_nomsg.startswith("ERROR"))
    r_rep_notarget = await plug._reply({"message": "hi"}, None)
    check("fb_page_reply: thiếu comment_id/post_id → ERROR", r_rep_notarget.startswith("ERROR"))

    # fb_page_photo: URL → POST {page}/photos với url + caption (không cần vault)
    class _CtxNoVault:
        vault_root = None
    r_ph_url = await plug._publish_photo({"photo": "https://ex.com/a.jpg", "message": "cap"}, _CtxNoVault())
    check("fb_page_photo(URL): POST P1/photos + url + caption + token Trang",
          calls["post"][0] == "P1/photos" and calls["post"][1].get("url") == "https://ex.com/a.jpg"
          and calls["post"][1].get("caption") == "cap" and calls["post"][2] == "PTOKA")
    check("fb_page_photo: trả ok", '"ok": true' in r_ph_url.lower())
    r_ph_miss = await plug._publish_photo({}, _CtxNoVault())
    check("fb_page_photo: thiếu photo → ERROR", r_ph_miss.startswith("ERROR"))

    # fb_page_photo: file trong vault → upload multipart (fake _post_file, không mạng)
    vroot = Path(tempfile.mkdtemp(prefix="javis-fbvault-"))
    (vroot / "attachments").mkdir()
    (vroot / "attachments" / "a.jpg").write_bytes(b"img")

    class _CtxVault:
        vault_root = str(vroot)

    filecalls = {}

    async def _fake_post_file(pathg, fp, data, token, base=plug.GRAPH, timeout=900):
        filecalls["args"] = (pathg, str(fp), data, token, base)
        return {"id": "PH1", "post_id": "P1_PH"}

    plug._post_file = _fake_post_file
    r_ph_file = await plug._publish_photo({"photo": "attachments/a.jpg"}, _CtxVault())
    check("fb_page_photo(file): upload đúng file trong vault + token Trang",
          filecalls["args"][0] == "P1/photos" and filecalls["args"][1].endswith("a.jpg")
          and filecalls["args"][3] == "PTOKA")
    check("fb_page_photo(file): trả ok + photo_id", '"ok": true' in r_ph_file.lower() and "PH1" in r_ph_file)
    r_ph_out = await plug._publish_photo({"photo": "../ben-ngoai.jpg"}, _CtxVault())
    check("fb_page_photo: file NGOÀI vault → ERROR (sandbox)", r_ph_out.startswith("ERROR"))
    r_ph_novault = await plug._publish_photo({"photo": "attachments/a.jpg"}, _CtxNoVault())
    check("fb_page_photo: đường dẫn file mà không rõ vault/staging → ERROR",
          r_ph_novault.startswith("ERROR"))

    # File dán vào khung chat rơi vào STATE_DIR/.staging → phải đăng được (vụ 2026-07-27:
    # "không xác định được vault đang làm việc" dù ảnh do chính chủ vừa gửi).
    import config as _cfg
    staging = Path(_cfg.STATE_DIR) / ".staging" / "up_x"
    staging.mkdir(parents=True, exist_ok=True)
    (staging / "demo.jpg").write_bytes(b"img")
    r_ph_stage_abs = await plug._publish_photo({"photo": str(staging / "demo.jpg")}, _CtxNoVault())
    check("fb_page_photo: đường dẫn TUYỆT ĐỐI trong staging → đăng được",
          '"ok": true' in r_ph_stage_abs.lower())
    r_ph_stage_rel = await plug._publish_photo({"photo": "up_x/demo.jpg"}, _CtxNoVault())
    check("fb_page_photo: đường dẫn tương đối tính từ staging → đăng được",
          '"ok": true' in r_ph_stage_rel.lower())
    r_ph_state = await plug._publish_photo(
        {"photo": str(Path(_cfg.STATE_DIR) / "settings.json")}, _CtxNoVault())
    check("fb_page_photo: file trong STATE_DIR nhưng NGOÀI .staging → ERROR",
          r_ph_state.startswith("ERROR"))

    # fb_page_video: URL → file_url; file trong vault → đi host graph-video
    r_vd_url = await plug._publish_video(
        {"video": "https://ex.com/v.mp4", "message": "mo ta", "title": "T"}, _CtxNoVault())
    check("fb_page_video(URL): POST P1/videos + file_url + description + title",
          calls["post"][0] == "P1/videos" and calls["post"][1].get("file_url") == "https://ex.com/v.mp4"
          and calls["post"][1].get("description") == "mo ta" and calls["post"][1].get("title") == "T")
    check("fb_page_video: trả ok kèm ghi chú xử lý nền", '"ok": true' in r_vd_url.lower())
    (vroot / "clip.mp4").write_bytes(b"vid")
    await plug._publish_video({"video": "clip.mp4"}, _CtxVault())
    check("fb_page_video(file): upload qua host graph-video riêng",
          filecalls["args"][0] == "P1/videos" and filecalls["args"][4] == plug.GRAPH_VIDEO)
    r_vd_miss = await plug._publish_video({}, _CtxNoVault())
    check("fb_page_video: thiếu video → ERROR", r_vd_miss.startswith("ERROR"))

    # fb_page_video + thumbnail: the cover rides in the same multipart as field `thumb`
    mpcalls = {}

    async def _fake_multipart(pathg, files, data, token, base=plug.GRAPH, timeout=900):
        mpcalls["args"] = (pathg, {k: str(v) for k, v in (files or {}).items()}, dict(data or {}), token, base)
        return {"id": "V1"}

    plug._post_multipart = _fake_multipart
    (vroot / "bia.jpg").write_bytes(b"jpg")
    r_th = await plug._publish_video({"video": "clip.mp4", "thumbnail": "bia.jpg"}, _CtxVault())
    check("fb_page_video(file+thumbnail): source + thumb in one upload to graph-video",
          mpcalls["args"][0] == "P1/videos" and set(mpcalls["args"][1]) == {"source", "thumb"}
          and mpcalls["args"][1]["thumb"].endswith("bia.jpg") and mpcalls["args"][4] == plug.GRAPH_VIDEO
          and '"thumbnail"' in r_th)
    await plug._publish_video({"video": "https://ex.com/v.mp4", "thumbnail": "bia.jpg"}, _CtxVault())
    check("fb_page_video(URL+thumbnail): file_url + thumb file",
          set(mpcalls["args"][1]) == {"thumb"} and mpcalls["args"][2].get("file_url") == "https://ex.com/v.mp4")
    r_th_url = await plug._publish_video({"video": "clip.mp4", "thumbnail": "https://ex.com/a.jpg"}, _CtxVault())
    check("fb_page_video: thumbnail as a link → ERROR", r_th_url.startswith("ERROR"))
    (vroot / "bia.webp").write_bytes(b"webp")
    await plug._publish_video({"video": "clip.mp4", "thumbnail": "bia.webp"}, _CtxVault())
    check("fb_page_video: a WebP thumbnail is accepted", mpcalls["args"][1]["thumb"].endswith("bia.webp"))
    (vroot / "bia.gif").write_bytes(b"gif")
    r_th_gif = await plug._publish_video({"video": "clip.mp4", "thumbnail": "bia.gif"}, _CtxVault())
    check("fb_page_video: thumbnail not jpg/png → ERROR", r_th_gif.startswith("ERROR"))

    # reel=true: start → rupload → thumbnails(is_preferred) → finish PUBLISHED
    reel_seq = []

    async def _fake_post_reel(path, data, token):
        reel_seq.append(("post", path, dict(data or {})))
        return {"video_id": "R1"} if (data or {}).get("upload_phase") == "start" else {"success": True}

    async def _fake_rupload(vid, path, url, token):
        reel_seq.append(("rupload", vid, str(path)))
        return {"success": True}

    async def _fake_post_file_reel(pathg, fp, data, token, base=plug.GRAPH, timeout=900):
        reel_seq.append(("file", pathg, dict(data or {})))
        return {"success": True}

    plug._post = _fake_post_reel
    plug._rupload = _fake_rupload
    plug._post_file = _fake_post_file_reel
    r_reel = await plug._publish_video({"video": "clip.mp4", "thumbnail": "bia.jpg", "reel": True,
                                        "message": "mo ta"}, _CtxVault())
    steps = [(s[0], s[1]) for s in reel_seq]
    check("fb_page_video(reel): start → rupload → thumbnails → finish",
          steps == [("post", "P1/video_reels"), ("rupload", "R1"), ("file", "R1/thumbnails"),
                    ("post", "P1/video_reels")])
    check("fb_page_video(reel): thumbnail is_preferred + finish PUBLISHED with description",
          reel_seq[2][2].get("is_preferred") == "true"
          and reel_seq[3][2].get("video_state") == "PUBLISHED" and reel_seq[3][2].get("description") == "mo ta")
    check("fb_page_video(reel): reports the cover as attached", "đã gắn" in r_reel and '"reel"' in r_reel)
    plug._post = _fake_post
    plug._post_file = _fake_post_file

    # fb_page_album: up từng ảnh published=false rồi gom vào MỘT bài /feed
    seq = []

    async def _fake_post_seq(path, data, token):
        seq.append((path, dict(data or {}), token))
        return {"id": f"M{len(seq)}"}

    plug._post = _fake_post_seq
    r_alb = await plug._publish_album(
        {"photos": ["https://ex.com/1.jpg", "attachments/a.jpg"], "message": "Bộ ảnh"}, _CtxVault())
    check("fb_page_album: ảnh URL up published=false",
          seq[0][0] == "P1/photos" and seq[0][1].get("url") == "https://ex.com/1.jpg"
          and seq[0][1].get("published") == "false")
    check("fb_page_album: ảnh file up qua _post_file với published=false",
          filecalls["args"][0] == "P1/photos" and filecalls["args"][2].get("published") == "false")
    feed = seq[-1]
    check("fb_page_album: bài cuối POST P1/feed + message + đủ attached_media",
          feed[0] == "P1/feed" and feed[1].get("message") == "Bộ ảnh"
          and json.loads(feed[1].get("attached_media[0]", "{}")).get("media_fbid") == "M1"
          and json.loads(feed[1].get("attached_media[1]", "{}")).get("media_fbid") == "PH1")
    check("fb_page_album: trả ok + số ảnh", '"ok": true' in r_alb.lower() and '"photos": 2' in r_alb)
    r_alb_1 = await plug._publish_album({"photos": ["https://ex.com/1.jpg"]}, _CtxNoVault())
    check("fb_page_album: 1 ảnh → ERROR chỉ sang fb_page_photo", r_alb_1.startswith("ERROR"))
    r_alb_11 = await plug._publish_album({"photos": [f"https://ex.com/{i}.jpg" for i in range(11)]},
                                         _CtxNoVault())
    check("fb_page_album: 11 ảnh → ERROR trần 10", r_alb_11.startswith("ERROR") and "10" in r_alb_11)
    seq.clear()
    await plug._publish_album({"photos": "https://ex.com/1.jpg, https://ex.com/2.jpg"}, _CtxNoVault())
    check("fb_page_album: photos dạng chuỗi phẩy vẫn hiểu", len(seq) == 3 and seq[-1][0] == "P1/feed")

    # ---- Hẹn giờ (23/11/2026): bài nằm trong lịch của Trang, không đăng ngay ----
    import time as _time
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _Z
    plug._owner_tz = lambda: _Z("Asia/Ho_Chi_Minh")
    future = int(_time.time()) + 3 * 86400
    seq.clear()
    r_sp = await plug._publish({"message": "Sale cuối tuần", "schedule_at": future}, None)
    f = seq[-1]
    check("hẹn giờ fb_page_post: POST P1/feed published=false + scheduled_publish_time + SCHEDULED",
          f[0] == "P1/feed" and f[1].get("published") == "false"
          and f[1].get("scheduled_publish_time") == str(future)
          and f[1].get("unpublished_content_type") == "SCHEDULED" and f[2] == "PTOKA")
    check("hẹn giờ fb_page_post: trả scheduled + giờ đọc được", '"scheduled": true' in r_sp
          and '"scheduled_for"' in r_sp and "fb_page_delete" in r_sp)
    seq.clear()
    await plug._publish({"message": "Đăng ngay"}, None)
    check("không hẹn giờ: bài đăng ngay, không có trường hẹn giờ",
          "published" not in seq[-1][1] and "scheduled_publish_time" not in seq[-1][1])

    # Giờ không múi giờ đọc theo múi giờ của chủ
    naive = _dt.fromtimestamp(future, _Z("Asia/Ho_Chi_Minh")).replace(second=0, microsecond=0)
    ts, err = plug._parse_schedule({"schedule_at": naive.strftime("%Y-%m-%dT%H:%M")})
    check("schedule_at ISO không múi giờ = giờ Việt Nam", err is None and ts == int(naive.timestamp()))
    ts2, _e2 = plug._parse_schedule({"schedule_at": naive.strftime("%Y-%m-%d %H:%M")})
    check("schedule_at có dấu cách thay T vẫn hiểu", ts2 == ts)
    ts_ms, _e3 = plug._parse_schedule({"schedule_at": str(future * 1000)})
    check("schedule_at mili giây quy về giây", ts_ms == future)
    check("schedule_at rỗng = đăng ngay", plug._parse_schedule({"schedule_at": ""}) == (None, None))
    _n, e_soon = plug._parse_schedule({"schedule_at": int(_time.time()) + 300})
    check("schedule_at dưới 10 phút: ERROR nói rõ luật 10 phút", e_soon and e_soon.startswith("ERROR")
          and "10 phút" in e_soon)
    _n, e_bad = plug._parse_schedule({"schedule_at": "thứ hai tuần sau"})
    check("schedule_at không đọc được: ERROR kèm mẫu", e_bad and e_bad.startswith("ERROR") and "2026-11-25T09:00" in e_bad)
    seq.clear()
    r_soon = await plug._publish({"message": "x", "schedule_at": int(_time.time()) + 60}, None)
    check("giờ hẹn quá gần: không gọi Facebook", r_soon.startswith("ERROR") and not seq)

    # Album hẹn giờ: ảnh up temporary=true, bài /feed mang trường hẹn giờ
    seq.clear()
    filecalls.clear()
    r_sa = await plug._publish_album({"photos": ["https://ex.com/1.jpg", "attachments/a.jpg"], "message": "Album",
                                      "schedule_at": future}, _CtxVault())
    check("hẹn giờ album: ảnh URL up published=false + temporary=true",
          seq[0][0] == "P1/photos" and seq[0][1].get("published") == "false" and seq[0][1].get("temporary") == "true")
    check("hẹn giờ album: ảnh file up temporary=true",
          filecalls["args"][2].get("temporary") == "true" and filecalls["args"][2].get("published") == "false")
    f = seq[-1]
    check("hẹn giờ album: một bài /feed, đủ ảnh, có giờ hẹn",
          f[0] == "P1/feed" and f[1].get("scheduled_publish_time") == str(future)
          and json.loads(f[1].get("attached_media[1]", "{}")).get("media_fbid") == "PH1"
          and '"photos": 2' in r_sa and '"scheduled": true' in r_sa)
    seq.clear()
    await plug._publish_album({"photos": ["https://ex.com/1.jpg", "https://ex.com/2.jpg"]}, _CtxNoVault())
    check("album đăng ngay: ảnh KHÔNG temporary", "temporary" not in seq[0][1])

    # Ảnh đơn hẹn giờ: up temporary rồi gom vào MỘT bài /feed (đường Meta ghi trong tài liệu)
    seq.clear()
    r_sph = await plug._publish_photo({"photo": "https://ex.com/1.jpg", "message": "Một ảnh",
                                       "schedule_at": future}, _CtxNoVault())
    check("hẹn giờ fb_page_photo: up temporary rồi /feed có giờ hẹn + caption",
          len(seq) == 2 and seq[0][1].get("temporary") == "true" and seq[1][0] == "P1/feed"
          and seq[1][1].get("message") == "Một ảnh" and seq[1][1].get("scheduled_publish_time") == str(future)
          and '"scheduled": true' in r_sph)

    # fb_page_scheduled: đọc lịch chờ, sắp theo giờ đăng, kèm giờ đọc được
    got = {}

    async def _fake_get_sched(path, params, token):
        got["call"] = (path, params, token)
        if path == "me/accounts":
            return pages_data
        return {"data": [{"id": "P1_B", "message": "sau", "scheduled_publish_time": future + 3600},
                         {"id": "P1_A", "message": "trước", "scheduled_publish_time": float(future)}]}

    old_get = plug._get
    plug._get = _fake_get_sched
    r_sc = await plug._scheduled({}, None)
    plug._get = old_get
    check("fb_page_scheduled: đọc P1/scheduled_posts bằng token Trang",
          got["call"][0] == "P1/scheduled_posts" and got["call"][2] == "PTOKA")
    sc = json.loads(r_sc)
    check("fb_page_scheduled: sắp theo giờ đăng, có scheduled_for",
          [r["id"] for r in sc["data"]] == ["P1_A", "P1_B"] and sc["data"][0].get("scheduled_for")
          and sc["count"] == 2)
    check("fb_page_scheduled: KHÔNG lộ token", "PTOKA" not in r_sc)

    # fb_page_edit: sửa message bài đã đăng, tự suy Trang từ post_id
    seq.clear()
    r_ed = await plug._edit_post({"post_id": "P1_10", "message": "Nội dung sửa lại"}, None)
    check("fb_page_edit: POST {post_id} + message MỚI + token Trang",
          seq[-1][0] == "P1_10" and seq[-1][1].get("message") == "Nội dung sửa lại"
          and seq[-1][2] == "PTOKA")
    check("fb_page_edit: trả ok", '"ok": true' in r_ed.lower())
    r_ed_nomsg = await plug._edit_post({"post_id": "P1_10"}, None)
    check("fb_page_edit: thiếu message → ERROR", r_ed_nomsg.startswith("ERROR"))
    r_ed_noid = await plug._edit_post({"message": "x"}, None)
    check("fb_page_edit: thiếu post_id → ERROR", r_ed_noid.startswith("ERROR"))

    # fb_page_delete: DELETE {post_id} bằng token Trang, tự suy Trang từ post_id.
    # Xoá không hoàn tác được nên phải đọc bài TRƯỚC, và bài không đọc được thì
    # KHÔNG được gọi DELETE - tránh xoá mù vào id sai.
    dels = []
    async def _fake_delete(path, token):
        dels.append((path, token))
        return {"success": True}
    plug._delete = _fake_delete

    async def _get_with_post(path, params, token):
        if path == "P1_10":
            return {"id": "P1_10", "message": "Bài cũ cần xoá", "created_time": "2026-07-28T01:00:00+0000"}
        if path == "P1_99":
            return {"error": {"message": "Unsupported get request"}}
        return await _fake_get(path, params, token)
    plug._get = _get_with_post

    r_del = await plug._delete_post({"post_id": "P1_10"}, None)
    check("fb_page_delete: gọi DELETE đúng post_id + token Trang",
          dels and dels[-1][0] == "P1_10" and dels[-1][1] == "PTOKA")
    check("fb_page_delete: trả ok + kèm nội dung vừa xoá để đối chiếu",
          '"ok": true' in r_del.lower() and "Bài cũ cần xoá" in r_del)
    check("fb_page_delete: nói rõ không khôi phục được", "KHÔNG khôi phục" in r_del)

    n_before = len(dels)
    r_del_bad = await plug._delete_post({"post_id": "P1_99"}, None)
    check("fb_page_delete: bài không đọc được → ERROR và KHÔNG gọi DELETE",
          r_del_bad.startswith("ERROR") and len(dels) == n_before)

    r_del_noid = await plug._delete_post({}, None)
    check("fb_page_delete: thiếu post_id → ERROR", r_del_noid.startswith("ERROR"))
    plug._get = _fake_get

    # Nhiều Trang: không chỉ rõ → lỗi kèm danh sách; chỉ rõ tên → chọn đúng
    pages_data["data"].append({"id": "P2", "name": "Shop B", "category": "Retail", "access_token": "PTOKB"})
    _, _, _, err_multi = await plug._resolve_page({}, "USERTOK")
    check("_resolve_page: nhiều Trang mà không chỉ rõ → ERROR liệt kê Trang",
          err_multi and err_multi.startswith("ERROR") and "Shop A" in err_multi and "Shop B" in err_multi)
    pid2, ptok2, _, err2 = await plug._resolve_page({"page": "Shop B"}, "USERTOK")
    check("_resolve_page: khớp theo tên Trang", pid2 == "P2" and ptok2 == "PTOKB" and err2 is None)

    # format lỗi Graph
    check("_fmt: lỗi Graph → ERROR message",
          plug._fmt({"error": {"message": "boom"}}).startswith("ERROR: Facebook API: boom"))

asyncio.run(handler_tests())


# ---- 4. One connection (0.438.0): no facebook-pages connection -> the Pages of the Messenger card ----
spec2 = importlib.util.spec_from_file_location(
    "meta_pages_graph_msc", str(ROOT / "system" / "plugins" / "meta-pages-graph" / "plugin.py"))
plug2 = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(plug2)
import channel_accounts  # noqa: E402

aid, _loi = channel_accounts.create_account({
    "channel": "messenger", "token": "1234567890123 EAApagetokenmessenger" + "x" * 40 + " " + "d" * 32,
    "external_id": "1234567890123", "meta": {"bot_name": "Shop Messenger"}, "label": "Shop Messenger"})


async def messenger_tests():
    plug2._connected_id = lambda: None
    check("one connection: _check passes with a Page on the Messenger card", plug2._check() is None)
    tok = await plug2._token()
    check("one connection: _token points at the Messenger card", tok == plug2.MESSENGER)
    pages, err = await plug2._pages(tok)
    check("one connection: the Page comes from the Messenger account, with its Page token",
          err is None and len(pages) == 1 and pages[0]["id"] == "1234567890123"
          and pages[0]["name"] == "Shop Messenger" and pages[0]["access_token"].startswith("EAApagetokenmessenger"))
    calls = {}

    async def _fake_get(path, params, token):
        calls.setdefault("get", []).append(path)
        return {"data": []}

    async def _fake_post(path, data, token):
        calls["post"] = (path, data, token)
        return {"id": "NEW"}
    plug2._get, plug2._post = _fake_get, _fake_post
    await plug2._publish({"message": "Chào cả nhà"}, None)
    check("one connection: posting uses the Page token, no /me/accounts call",
          calls["post"][0] == "1234567890123/feed" and calls["post"][2].startswith("EAApagetokenmessenger")
          and "me/accounts" not in calls.get("get", []))
    r = await plug2._list({}, None)
    check("one connection: fb_pages_list shows the Page and never its token",
          "Shop Messenger" in r and "EAApagetokenmessenger" not in r)
    check("one connection: a missing posting permission says how to fix it",
          "pages_manage_posts" in plug2._fmt({"error": {"code": 200, "message": "(#200) not allowed"}}))
    # A facebook-pages connection still wins when present.
    plug2._connected_ids = lambda: ["cfbp"]
    import oauth_mcp

    async def _hdr(cid):
        return {"Authorization": "Bearer USERTOK2"}
    orig = oauth_mcp.auth_headers
    oauth_mcp.auth_headers = _hdr
    try:
        check("one connection: an existing facebook-pages connection still wins", await plug2._token() == "USERTOK2")
    finally:
        oauth_mcp.auth_headers = orig

asyncio.run(messenger_tests())


# ---- 5. Several facebook-pages connections (issue #1691): every enabled sign-in is used, a disabled one never ----
spec3 = importlib.util.spec_from_file_location(
    "meta_pages_graph_multi", str(ROOT / "system" / "plugins" / "meta-pages-graph" / "plugin.py"))
plug3 = importlib.util.module_from_spec(spec3)
spec3.loader.exec_module(plug3)


async def multi_connection_tests():
    import mcp_store
    import oauth_mcp
    conns = [{"id": "A", "connector_id": "facebook-pages", "enabled": True},
             {"id": "B", "connector_id": "facebook-pages", "enabled": True},
             {"id": "C", "connector_id": "facebook-pages", "enabled": True},      # never signed in
             {"id": "X", "connector_id": "google-sheets", "enabled": True}]
    signed_in = {"A", "B", "X"}
    asked = []

    async def _hdr(cid):
        return {"Authorization": "Bearer TOK" + cid}

    async def _fake_get(path, params, token):
        asked.append((path, token))
        if path == "me/accounts":
            if token == "TOKA":
                return {"data": [{"id": "PA", "name": "Shop A", "access_token": "PTOKA"},
                                 {"id": "PS", "name": "Shared", "access_token": "PTOKS_A"}]}
            if token == "TOKB":
                return {"data": [{"id": "PB", "name": "Shop B", "access_token": "PTOKB"},
                                 {"id": "PS", "name": "Shared", "access_token": "PTOKS_B"}]}
            return {"error": {"message": "bad token"}}
        return {"data": [{"id": path, "message": "post"}]}

    orig = (mcp_store.list_connections, oauth_mcp.status, oauth_mcp.auth_headers)
    mcp_store.list_connections = lambda: [dict(c) for c in conns]
    oauth_mcp.status = lambda cid: {"connected": cid in signed_in}
    oauth_mcp.auth_headers = _hdr
    plug3._get = _fake_get
    plug3._messenger_pages = lambda: []
    try:
        check("several connections: every enabled, signed-in one is used, in order",
              plug3._connected_ids() == ["A", "B"] and plug3._connected_id() == "A")
        tok = await plug3._token()
        check("several connections: one token per connection", tok == ("TOKA", "TOKB"))
        pages, err = await plug3._pages(tok)
        check("several connections: the Pages of both sign-ins, a shared Page once",
              err is None and [p["id"] for p in pages] == ["PA", "PS", "PB"])
        r = await plug3._list({}, None)
        check("several connections: fb_pages_list shows both and no token",
              "Shop A" in r and "Shop B" in r and "PTOK" not in r and "TOKA" not in r)
        asked.clear()
        r = await plug3._posts({"page_id": "PB"}, None)
        check("several connections: a Page of the SECOND connection is read with its own Page token",
              ("PB/feed", "PTOKB") in asked and not r.startswith("ERROR"))
        # A turned OFF: its token is never used, and its Pages are gone.
        conns[0]["enabled"] = False
        asked.clear()
        check("a disabled connection is skipped", plug3._connected_ids() == ["B"])
        check("a disabled connection: the remaining one gives a plain token", await plug3._token() == "TOKB")
        r = await plug3._list({}, None)
        check("a disabled connection: its token is never sent and its Pages are not listed",
              "Shop B" in r and "Shop A" not in r and all(t != "TOKA" for _p, t in asked))
        # All off: nothing connected (no Messenger card either).
        conns[1]["enabled"] = False
        check("every connection disabled: not connected", plug3._connected_id() is None and await plug3._token() is None
              and "Chưa nối Fanpage" in (plug3._check() or ""))
        # One sign-in broken: the other still answers; both broken: the error comes out.
        conns[0]["enabled"] = conns[1]["enabled"] = True
        pages, err = await plug3._pages(("TOKBAD", "TOKB"))
        check("one failing sign-in does not hide the other's Pages",
              err is None and [p["id"] for p in pages] == ["PB", "PS"])
        pages, err = await plug3._pages(("TOKBAD", "TOKBAD2"))
        check("every sign-in failing: the error is reported", pages is None and "bad token" in str(err))
    finally:
        mcp_store.list_connections, oauth_mcp.status, oauth_mcp.auth_headers = orig

asyncio.run(multi_connection_tests())

# Reels upload streams the file in pieces (a 1GB video must not sit in memory whole) and declares its size.
def _check_rupload_streams():
    import asyncio as _aio
    import tempfile as _tf
    import httpx as _httpx
    seen = {}

    def _handler(request):
        seen["body"] = request.read()
        seen["headers"] = dict(request.headers)
        seen["url"] = str(request.url)
        return _httpx.Response(200, json={"success": True})

    real_client = _httpx.AsyncClient

    class _Client(real_client):
        def __init__(self, *a, **k):
            k["transport"] = _httpx.MockTransport(_handler)
            super().__init__(*a, **k)

    data = bytes(range(256)) * 9000   # ~2.3MB: more than two pieces
    with _tf.TemporaryDirectory() as d:
        fp = Path(d) / "clip.mp4"
        fp.write_bytes(data)
        pieces = _aio.run(_collect(plug._file_chunks(fp)))
        _httpx.AsyncClient = _Client
        try:
            out = _aio.run(_real_rupload("R9", fp, "", "tok"))
        finally:
            _httpx.AsyncClient = real_client
    check("rupload: the file is read in pieces, not whole", len(pieces) == 3 and b"".join(pieces) == data)
    check("rupload: the whole file arrives with its size", out.get("success") and seen.get("body") == data
          and seen["headers"].get("file_size") == str(len(data)))
    check("rupload: same API version as GRAPH", seen.get("url", "").endswith(plug.GRAPH.rsplit("/", 1)[-1] + "/R9"))


async def _collect(agen):
    return [x async for x in agen]


_check_rupload_streams()


# Facebook's list of photo types has no WebP, and images pasted into a chat are stored as WebP: the upload converts them.
def _check_webp_upload():
    import base64
    import tempfile as _tf
    import httpx as _httpx
    import winproc
    plain = base64.b64decode("UklGRiIAAABXRUJQVlA4IBYAAAAwAQCdASoBAAEADsD+JaQAA3AAAAAA")
    clear = base64.b64decode("UklGRkoAAABXRUJQVlA4WAoAAAAQAAAAAAAAAAAAQUxQSAwAAAARBxAR/Q9ERP8DAABWUDggGAAAABQBAJ0BKgEAAQAA"
                             "AP4AAA3AAP7mtQAAAA==")
    seen, made = {}, []

    def _handler(request):
        seen["body"] = request.read()
        return _httpx.Response(200, json={"id": "PH1"})

    real = _httpx.AsyncClient, winproc.which_cached, winproc.run_capture

    class _Client(real[0]):
        def __init__(self, *a, **k):
            k["transport"] = _httpx.MockTransport(_handler)
            super().__init__(*a, **k)

    def _convert(args, timeout, grace=5.0):
        made.append(Path(args[-1]))
        made[-1].write_bytes(b"CONVERTED")
        return 0, ""

    def send(path):
        seen.clear()
        return asyncio.run(_real_multipart("P1/photos", {"source": path}, {}, "tok"))

    with _tf.TemporaryDirectory() as d:
        photo, logo, jpg = Path(d) / "anh.webp", Path(d) / "logo.webp", Path(d) / "a.jpg"
        photo.write_bytes(plain)
        logo.write_bytes(clear)
        jpg.write_bytes(b"JPG")
        _httpx.AsyncClient = _Client
        winproc.which_cached = lambda name: "/bin/ffmpeg"
        winproc.run_capture = _convert
        try:
            out = send(photo)
            check("webp: a photo goes up as JPEG", out.get("id") == "PH1" and b'filename="anh.jpg"' in seen["body"]
                  and b"image/jpeg" in seen["body"] and b"CONVERTED" in seen["body"])
            send(logo)
            check("webp: a transparent one goes up as PNG", b'filename="logo.png"' in seen["body"]
                  and b"image/png" in seen["body"])
            check("webp: the copies are gone and the files stay", len(made) == 2 and not any(p.exists() for p in made)
                  and photo.read_bytes() == plain and logo.read_bytes() == clear)
            send(jpg)
            check("webp: other types are sent as they are", len(made) == 2 and b'filename="a.jpg"' in seen["body"])
            winproc.run_capture = lambda *a, **k: (1, "bad file")
            send(photo)
            check("webp: a failed conversion sends the file as it is", b'filename="anh.webp"' in seen["body"])
            winproc.which_cached = lambda name: None
            send(photo)
            check("webp: without ffmpeg the file goes as it is", b'filename="anh.webp"' in seen["body"])
            winproc.which_cached, winproc.run_capture = real[1:]
            if winproc.which_cached("ffmpeg"):
                send(photo)
                check("webp: the real ffmpeg writes a JPEG", b"\xff\xd8\xff" in seen["body"])
                send(logo)
                check("webp: the real ffmpeg writes a PNG", b"\x89PNG" in seen["body"])
        finally:
            _httpx.AsyncClient, winproc.which_cached, winproc.run_capture = real


_check_webp_upload()

if _fails:
    print(f"\nFAIL - {len(_fails)} test: {_fails}")
    sys.exit(1)
print("\nOK - test_meta_pages: tất cả pass")
