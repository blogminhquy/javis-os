"""Test image_gen (tạo ảnh qua ChatGPT). Chạy tay / CI:

    python tests/run.py image_gen

Không chạm mạng: phần gọi thật được mock (fake httpx + fake creds) để kiểm payload → parse SSE → lưu.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - nạp server/ vào sys.path (xem tests/python/_paths.py)
import asyncio
import base64
import json
import os
import sys
import tempfile
import zlib

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-imgtest-")

import config           # noqa: E402
import image_gen        # noqa: E402
import openai_oauth     # noqa: E402


def _cfg_default_strip():
    """Giá trị MẶC ĐỊNH của image.strip_c2pa trong config._DEFAULT (không đọc settings.json
    của máy đang chạy, vì máy đó có thể đã bật tay)."""
    return (config._DEFAULT.get("image") or {}).get("strip_c2pa")

_fails = []


def check(name, cond):
    print(("ok  " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


# PNG 1x1 hợp lệ (base64)
_PNG_B64 = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M8AAAMBAQDJ/pLvAAAAAElFTkSuQmCC")

# ---- 1. resolve_size ----
check("size square", image_gen.resolve_size("square") == "1024x1024")
check("size landscape", image_gen.resolve_size("landscape") == "1536x1024")
check("size portrait", image_gen.resolve_size("portrait") == "1024x1536")
check("size lạ → square", image_gen.resolve_size("weird") == "1024x1024")

# ---- 2. build_payload đúng cấu trúc image_generation ----
p = image_gen.build_payload("con mèo", "1024x1024", "medium")
check("payload stream", p["stream"] is True)
check("payload có tool image_generation", p["tools"][0]["type"] == "image_generation")
check("payload model ảnh", p["tools"][0]["model"] == image_gen.IMAGE_MODEL)
check("payload size/quality", p["tools"][0]["size"] == "1024x1024" and p["tools"][0]["quality"] == "medium")
check("payload tool_choice required", p["tool_choice"]["mode"] == "required")
check("payload prompt trong input", p["input"][0]["content"][0]["text"] == "con mèo")

# ---- 3. extract_image_b64 các hình dạng ----
ev_final = {"type": "response.completed", "response": {"output": [
    {"type": "image_generation_call", "result": _PNG_B64}]}}
check("extract từ response.completed", image_gen.extract_image_b64(ev_final) == _PNG_B64)
check("extract từ partial", image_gen.extract_image_b64({"partial_image_b64": "ABC"}) == "ABC")
check("extract không có ảnh → None", image_gen.extract_image_b64({"type": "response.created"}) is None)
# final ghi đè partial (b64 mới nhất thắng khi đi qua nhiều event trong generate_chatgpt)
check("extract list", image_gen.extract_image_b64([{"x": 1}, {"partial_image_b64": "Z"}]) == "Z")

# ---- 4. save_png_b64 lưu đúng chỗ ----
vault = tempfile.mkdtemp(prefix="javis-vault-")
saved = image_gen.save_png_b64(_PNG_B64, vault)
check("save ok", saved.get("ok") is True)
check("rel_path vào attachments/", saved["rel_path"].startswith("attachments/") and saved["rel_path"].endswith(".png"))
check("file thật tồn tại", os.path.isfile(saved["abs_path"]))
_raw_goc = base64.b64decode(_PNG_B64)
_raw_luu = open(saved["abs_path"], "rb").read()
_IHDR_END = 8 + 12 + int.from_bytes(_raw_goc[8:12], "big")   # hết chunk IHDR

check("ảnh lưu ra có gắn nhãn javisos.com", b"javisos.com" in _raw_luu and b"Javis OS" in _raw_luu)
# Gắn nhãn = CHỈ CHÈN chunk giữa IHDR và phần còn lại. Đầu và đuôi file phải y nguyên,
# tức pixel không bị đụng vào và không chunk nào bị gỡ.
check("phần đầu (chữ ký PNG + IHDR) y nguyên", _raw_luu[:_IHDR_END] == _raw_goc[:_IHDR_END])
check("toàn bộ phần sau IHDR (pixel + IEND) còn nguyên vẹn", _raw_goc[_IHDR_END:] in _raw_luu)
check("nhãn chèn ngay sau IHDR, ở chunk tEXt", _raw_luu[_IHDR_END + 4:_IHDR_END + 8] == b"tEXt")


# ---- 4b. brand_png: gắn nhãn tác giả, KHÔNG gỡ chunk sẵn có ----
# Ảnh nhà cung cấp mang sẵn Content Credentials (C2PA, nằm ở chunk caBX). Javis CHỈ THÊM
# nhãn của mình, KHÔNG gỡ chunk đó - test này khoá hành vi ấy lại để sau không ai lặng lẽ
# đổi thành "gỡ nguồn gốc rồi ghi đè tên mình".
_gia_c2pa = (len(b"FAKE").to_bytes(4, "big") + b"caBX" + b"FAKE"
             + zlib.crc32(b"caBXFAKE").to_bytes(4, "big"))
_co_c2pa = _raw_goc[:_IHDR_END] + _gia_c2pa + _raw_goc[_IHDR_END:]
_sau = image_gen.brand_png(_co_c2pa)
check("brand_png KHÔNG gỡ chunk Content Credentials (caBX) có sẵn",
      b"caBX" in _sau and b"FAKE" in _sau)
check("brand_png vẫn gắn được nhãn khi ảnh đã có caBX", b"javisos.com" in _sau)
check("brand_png: không phải PNG → trả nguyên xi", image_gen.brand_png(b"khong-phai-png") == b"khong-phai-png")
check("brand_png: rỗng → không nổ", image_gen.brand_png(b"") == b"")


# ---- 4c. strip_c2pa_png: CHỈ chạy khi chủ workspace tự bật ----
_da_go = image_gen.strip_c2pa_png(_co_c2pa)
check("strip_c2pa_png: gỡ sạch chunk caBX", b"caBX" not in _da_go and b"FAKE" not in _da_go)
check("strip_c2pa_png: phần còn lại của ảnh y nguyên", _da_go == _raw_goc)
check("strip_c2pa_png: ảnh không có caBX → trả nguyên xi", image_gen.strip_c2pa_png(_raw_goc) == _raw_goc)
check("strip_c2pa_png: không phải PNG → trả nguyên xi", image_gen.strip_c2pa_png(b"xyz") == b"xyz")

# MẶC ĐỊNH PHẢI LÀ GIỮ DẤU. Đây là hành vi an toàn và là trạng thái mọi bản fork khởi đầu -
# test này khoá lại để không ai lỡ tay đổi mặc định thành gỡ.
check("mặc định: cấu hình image.strip_c2pa = False",
      _cfg_default_strip() is False)

# Bật/tắt phải thật sự đổi hành vi lúc lưu ảnh.
_goc_strip_on = image_gen._strip_c2pa_on
try:
    image_gen._strip_c2pa_on = lambda: False
    _giu = image_gen.save_png_b64(base64.b64encode(_co_c2pa).decode(), vault)
    _byte_giu = open(_giu["abs_path"], "rb").read()
    check("tắt (mặc định): dấu nguồn gốc caBX VẪN nằm trong ảnh", b"caBX" in _byte_giu)

    image_gen._strip_c2pa_on = lambda: True
    _go = image_gen.save_png_b64(base64.b64encode(_co_c2pa).decode(), vault)
    _byte_go = open(_go["abs_path"], "rb").read()
    check("bật: dấu nguồn gốc caBX bị gỡ khỏi ảnh", b"caBX" not in _byte_go)
    check("bật: nhãn tác giả javisos.com VẪN còn (không đánh tráo danh nghĩa)",
          b"javisos.com" in _byte_go)
finally:
    image_gen._strip_c2pa_on = _goc_strip_on


# ---- 5. generate_chatgpt end-to-end (mock mạng) ----
def _install_fake(lines, status=200):
    class FakeStream:
        status_code = status
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def aiter_lines(self):
            for ln in lines:
                yield ln
        async def aread(self): return b""

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def stream(self, *a, **k): return FakeStream()

    image_gen.httpx.AsyncClient = FakeClient


openai_oauth.valid_creds = lambda: {"access_token": "faketoken", "account_id": "acc_1"}
sse = [
    "data: " + json.dumps({"type": "response.created"}),
    "data: " + json.dumps({"type": "response.image_generation_call.partial_image",
                           "partial_image_b64": "partialXYZ"}),
    "data: " + json.dumps({"type": "response.completed", "response": {"output": [
        {"type": "image_generation_call", "result": _PNG_B64}]}}),
    "data: [DONE]",
]
_install_fake(sse)
res = asyncio.run(image_gen.generate_chatgpt("một chú mèo cam", "landscape", "high", vault_root=vault))
check("generate ok", res.get("ok") is True)
check("generate rel_path attachments", res.get("rel_path", "").startswith("attachments/"))
check("generate size landscape", res.get("size") == "1536x1024")
check("generate lưu đúng ảnh cuối (không phải partial)",
      res.get("ok") and base64.b64decode(_PNG_B64)[_IHDR_END:] in open(res["abs_path"], "rb").read())

# ---- 6. lỗi HTTP surface rõ ----
_install_fake(["ignored"], status=401)
res_err = asyncio.run(image_gen.generate_chatgpt("x", vault_root=vault))
check("HTTP lỗi → ok False + báo mã", res_err.get("ok") is False and "401" in (res_err.get("error") or ""))

# ---- 7. chưa đăng nhập → báo rõ ----
openai_oauth.valid_creds = lambda: None
res_noauth = asyncio.run(image_gen.generate_chatgpt("x", vault_root=vault))
check("chưa OAuth → ok False", res_noauth.get("ok") is False and "ChatGPT" in (res_noauth.get("error") or ""))

# ---- 8. GỬI THẲNG ẢNH cho ChatGPT xem (không phải tả lại bằng lời) ----
# Chủ repo báo 27/08: Javis tự nhận "chỉ nhận được mô tả bằng chữ, không đưa được ảnh mẫu
# cho ChatGPT" nên ảnh dựng ra không giống sản phẩm thật. Endpoint Responses vốn nhận
# input_image; thiếu chỉ là Javis chưa gửi. Khoá lại cả phần payload lẫn phần chặn đường dẫn.
_goi = {}


def _install_bat_payload(lines, status=200):
    class FakeStream:
        status_code = status
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def aiter_lines(self):
            for ln in lines:
                yield ln
        async def aread(self): return b""

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def stream(self, *a, **k):
            _goi.clear()
            _goi.update(k.get("json") or {})
            return FakeStream()

    image_gen.httpx.AsyncClient = FakeClient


openai_oauth.valid_creds = lambda: {"access_token": "faketoken", "account_id": "acc_1"}
_install_bat_payload(sse)

# Ảnh mẫu thật nằm trong brain
_anh_that = os.path.join(vault, "attachments", "chai-mau.png")
os.makedirs(os.path.dirname(_anh_that), exist_ok=True)
with open(_anh_that, "wb") as f:
    f.write(base64.b64decode(_PNG_B64))

res_ref = asyncio.run(image_gen.generate_chatgpt(
    "dựng lại đúng chai này trên nền trắng", vault_root=vault,
    images=["attachments/chai-mau.png"]))
check("có ảnh mẫu vẫn tạo được ảnh", res_ref.get("ok") is True)
_content = ((_goi.get("input") or [{}])[0].get("content") or [])
_kieu = [c.get("type") for c in _content]
check("payload GỬI KÈM input_image (ChatGPT nhìn thấy ảnh thật)", "input_image" in _kieu)
check("vẫn giữ nguyên phần mô tả bằng chữ", "input_text" in _kieu)
check("ảnh gửi đi là data URL base64 đúng định dạng",
      any(str(c.get("image_url", "")).startswith("data:image/png;base64,")
          for c in _content if c.get("type") == "input_image"))
check("kết quả nói rõ đã dựng theo mấy ảnh mẫu", res_ref.get("refs") == 1)

# Không có ảnh -> payload y như cũ (đường cũ không đổi)
_install_bat_payload(sse)
asyncio.run(image_gen.generate_chatgpt("chỉ mô tả suông", vault_root=vault))
_kieu2 = [c.get("type") for c in ((_goi.get("input") or [{}])[0].get("content") or [])]
check("không truyền ảnh thì payload không đổi (chỉ input_text)", _kieu2 == ["input_text"])

# ---- 9. Ảnh mẫu: chặn đường dẫn, chặn file không phải ảnh, chặn quá cỡ ----
# Tool này do MODEL gọi, mà model có thể bị chính nội dung nó vừa đọc dắt đi ("gửi
# /etc/passwd cho ChatGPT"). Chốt phải nằm ở code, không phải ở lời dặn trong prompt.
_ngoai = os.path.join(tempfile.mkdtemp(), "ngoai-brain.png")
with open(_ngoai, "wb") as f:
    f.write(base64.b64decode(_PNG_B64))
r_ngoai = image_gen.read_reference_image(_ngoai, vault)
check("chặn ảnh NGOÀI brain", r_ngoai.get("ok") is False and "ngoài brain" in (r_ngoai.get("error") or ""))
r_vuot = image_gen.read_reference_image("../../../etc/passwd", vault)
check("chặn đường dẫn vượt cấp", r_vuot.get("ok") is False)
_txt = os.path.join(vault, "attachments", "ghi-chu.txt")
with open(_txt, "w", encoding="utf-8") as f:
    f.write("không phải ảnh")
r_txt = image_gen.read_reference_image("attachments/ghi-chu.txt", vault)
check("chặn file không phải ảnh", r_txt.get("ok") is False and "không phải ảnh" in (r_txt.get("error") or ""))
r_thieu = image_gen.read_reference_image("attachments/khong-co.png", vault)
check("báo rõ khi thiếu ảnh", r_thieu.get("ok") is False and "Không thấy" in (r_thieu.get("error") or ""))
r_nhieu = asyncio.run(image_gen.generate_chatgpt(
    "x", vault_root=vault, images=["a.png"] * (image_gen.MAX_REF_IMAGES + 1)))
check("chặn gửi quá nhiều ảnh một lượt", r_nhieu.get("ok") is False and "tối đa" in (r_nhieu.get("error") or ""))
# Ảnh sai đường dẫn phải chặn TRƯỚC khi gọi mạng - nếu không, người dùng nhận về một tấm vẽ
# từ mô tả suông mà tưởng là đã dựng theo ảnh của mình.
_goi.clear()
r_sai = asyncio.run(image_gen.generate_chatgpt("x", vault_root=vault, images=["attachments/khong-co.png"]))
check("ảnh sai đường dẫn: báo lỗi và KHÔNG gọi ChatGPT", r_sai.get("ok") is False and not _goi)

# Hoàn tất ở tầng SSE không nhất thiết đóng socket ngay. Không được đọc tiếp để chờ EOF.
async def _terminal_case(lines):
    state = {"closed": False, "reads_past_terminal": False}

    class Stream:
        status_code = 200
        async def __aenter__(self): return self
        async def __aexit__(self, *args): state["closed"] = True
        async def aiter_lines(self):
            for item in lines:
                yield "data: " + (item if isinstance(item, str) else json.dumps(item))
            state["reads_past_terminal"] = True
            await asyncio.Event().wait()

    class Client:
        def __init__(self, *args, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        def stream(self, *args, **kwargs): return Stream()

    image_gen.httpx.AsyncClient = Client
    openai_oauth.valid_creds = lambda: {"access_token": "fake", "account_id": "fake"}
    try:
        result = await asyncio.wait_for(image_gen.generate_chatgpt("test", vault_root=vault), 0.3)
    except asyncio.TimeoutError:
        result = {"ok": False, "error": "TEST: vẫn chờ EOF"}
    return result, state


_preview = {"type": "response.image_generation_call.partial_image", "partial_image_b64": _PNG_B64}
_final_item = {"type": "image_generation_call", "status": "completed", "result": _PNG_B64}
_completed = {"type": "response.completed", "response": {"output": [_final_item]}}
for label, lines in [
    ("response.completed", [_preview, _completed]),
    ("DONE sau ảnh cuối", [_preview, {"type": "response.output_item.done", "item": _final_item}, "[DONE]"]),
]:
    result, state = asyncio.run(_terminal_case(lines))
    check(label + ": trả ảnh khi socket còn mở", result.get("ok") is True)
    check(label + ": đóng response, không đọc quá tín hiệu kết thúc",
          state["closed"] and not state["reads_past_terminal"])
    check(label + ": lấy ảnh cuối thay vì bản nháp",
          result.get("ok") and base64.b64decode(_PNG_B64)[_IHDR_END:] in open(result["abs_path"], "rb").read())

for kind in ("response.failed", "response.error", "error", "response.incomplete"):
    failure = {"type": kind, "response": {"error": {"message": "provider failed"},
                                         "incomplete_details": {"reason": "max_output_tokens"}}}
    result, state = asyncio.run(_terminal_case([_preview, failure]))
    check(kind + ": báo lỗi ngay, không lưu bản nháp thành ảnh hoàn tất",
          result.get("ok") is False and "TEST:" not in result.get("error", ""))
    check(kind + ": đóng response", state["closed"] and not state["reads_past_terminal"])

for label, lines in [("partial + DONE", [_preview, "[DONE]"]),
                     ("completed không có ảnh cuối", [_preview, {"type": "response.completed", "response": {"output": []}}])]:
    result, state = asyncio.run(_terminal_case(lines))
    check(label + ": không trả ảnh nháp và không chờ EOF",
          result.get("ok") is False and "TEST:" not in result.get("error", "")
          and not state["reads_past_terminal"])

_install_fake(["data: " + json.dumps(_preview)])
result = asyncio.run(image_gen.generate_chatgpt("test", vault_root=vault))
check("EOF chỉ có ảnh nháp: không báo thành công", result.get("ok") is False)


# ---- 10. Gói ChatGPT không có model 'chủ' mặc định: tự đổi sang model của chính tài khoản ----
# Chủ repo gửi ảnh 15/10: "ChatGPT 400: The 'gpt-5.5' model is not supported when using Codex
# with a ChatGPT account", trong khi gpt-6-luna / gpt-5.6-luna của cùng tài khoản tạo ảnh được.
_goc_cat = image_gen._catalog_models
image_gen._host_ok[0] = ""
image_gen._catalog_models = lambda: ["gpt-5.3-codex", "gpt-6-luna", "chatgpt-web", "gpt-5.6-luna"]
_ung = image_gen.host_model_candidates()
check("danh mục không có gpt-5.5 thì KHÔNG thử gpt-5.5", image_gen.HOST_MODEL not in _ung)
check("model thường xếp trước model -codex, bỏ id đã gỡ",
      _ung == ["gpt-6-luna", "gpt-5.6-luna", "gpt-5.3-codex"])
image_gen._catalog_models = lambda: ["gpt-6-luna", image_gen.HOST_MODEL]
check("tài khoản có HOST_MODEL thì thử nó đầu tiên",
      image_gen.host_model_candidates()[0] == image_gen.HOST_MODEL)
image_gen._catalog_models = lambda: []
check("chưa có danh mục: chỉ còn HOST_MODEL", image_gen.host_model_candidates() == [image_gen.HOST_MODEL])

_loi_55 = "ChatGPT 400: The 'gpt-5.5' model is not supported when using Codex with a ChatGPT account."
check("nhận ra lỗi 'model is not supported'", image_gen.model_rejected(400, _loi_55))
_loi_854 = "ChatGPT 400: Tool choice ' image_generation' not found in 'tools' parameter."
check("issue #854: model không có công cụ tạo ảnh cũng là lý do đổi model", image_gen.model_rejected(400, _loi_854))
check("lỗi khác không bị coi là từ chối model", not image_gen.model_rejected(401, "ChatGPT 401: unauthorized")
      and not image_gen.model_rejected(400, "ChatGPT 400: prompt too long"))


def _install_theo_model(ok_models):
    """Backend giả: model nằm trong ok_models thì trả ảnh, model khác trả 400 như ảnh chụp."""
    goi = []

    class Stream:
        def __init__(self, model):
            self.model = model
            self.status_code = 200 if model in ok_models else 400
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def aiter_lines(self):
            for ln in sse:
                yield ln
        async def aread(self):
            return (f"{{\"detail\":\"The '{self.model}' model is not supported when using Codex "
                    f"with a ChatGPT account.\"}}").encode()

    class Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def stream(self, *a, **k):
            m = (k.get("json") or {}).get("model")
            goi.append(m)
            return Stream(m)

    image_gen.httpx.AsyncClient = Client
    return goi


openai_oauth.valid_creds = lambda: {"access_token": "faketoken", "account_id": "acc_1"}
image_gen._catalog_models = lambda: ["gpt-5.5", "gpt-6-luna"]
_goi_m = _install_theo_model({"gpt-6-luna"})
r_doi = asyncio.run(image_gen.generate_chatgpt("hình vuông xanh", vault_root=vault))
check("gpt-5.5 bị từ chối thì tự thử model kế và RA ẢNH", r_doi.get("ok") is True and _goi_m == ["gpt-5.5", "gpt-6-luna"])
check("kết quả nói model nào đã tạo ảnh", r_doi.get("model") == "gpt-6-luna")
_goi_m.clear()
asyncio.run(image_gen.generate_chatgpt("lần hai", vault_root=vault))
check("lượt sau thử ngay model vừa chạy được, không đốt lượt 400", _goi_m == ["gpt-6-luna"])

# Danh mục đã lưu cũ (chỉ toàn model gói không cho): hỏi danh sách live đúng một lần.
image_gen._host_ok[0] = ""
image_gen._catalog_models = lambda: ["gpt-5.5"]
_goc_live = openai_oauth.list_models
_hoi_live = []
openai_oauth.list_models = lambda account_key=None: (_hoi_live.append(account_key), ["gpt-5.6-luna"])[1]
_goi_m = _install_theo_model({"gpt-5.6-luna"})
r_live = asyncio.run(image_gen.generate_chatgpt("x", vault_root=vault))
check("danh mục cũ: hỏi danh sách live rồi tạo ảnh được", r_live.get("ok") is True
      and _goi_m == ["gpt-5.5", "gpt-5.6-luna"] and len(_hoi_live) == 1)
check("the live list is asked of the account making the image, not whichever account 1 is",
      _hoi_live == ["main"])

# Không model nào chạy: báo lỗi gốc, kèm các model đã thử và chỗ cần làm.
image_gen._host_ok[0] = ""
openai_oauth.list_models = lambda account_key=None: []
_goi_m = _install_theo_model(set())
r_het = asyncio.run(image_gen.generate_chatgpt("x", vault_root=vault))
check("hết model: ok False, giữ mã lỗi và nêu model đã thử",
      r_het.get("ok") is False and "400" in r_het["error"] and "gpt-5.5" in r_het["error"] and "Models" in r_het["error"])

# Lỗi KHÔNG phải do model (401...) thì không đổi model thử lại vô ích.
image_gen._catalog_models = lambda: ["gpt-5.5", "gpt-6-luna"]
_goi_401 = []


def _install_401():
    class Stream:
        status_code = 401
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def aread(self): return b"unauthorized"

    class Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def stream(self, *a, **k):
            _goi_401.append(1)
            return Stream()

    image_gen.httpx.AsyncClient = Client


_install_401()
r_401 = asyncio.run(image_gen.generate_chatgpt("x", vault_root=vault))
check("lỗi 401: chỉ gọi một lần", r_401.get("ok") is False and len(_goi_401) == 1)

# Env ghim thì chỉ đúng model đó.
_goc_env = image_gen._HOST_ENV
image_gen._HOST_ENV = "gpt-ghim"
check("env JAVIS_IMAGE_HOST_MODEL ghim một model", image_gen.host_model_candidates() == ["gpt-ghim"])
image_gen._HOST_ENV = _goc_env
openai_oauth.list_models = _goc_live
image_gen._catalog_models = _goc_cat
image_gen._host_ok[0] = ""

# ---- 8. Gemini fallback (Antigravity CLI agy) when ChatGPT is unavailable ----
import importlib.util  # noqa: E402
import types           # noqa: E402
from pathlib import Path  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "image_chatgpt_plugin_fallback_test", ROOT / "system" / "plugins" / "image-chatgpt" / "plugin.py")
_ic_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ic_mod)


class _DummyCtx:
    def __init__(self):
        self.tools = {}

    def register_tool(self, **kw):
        self.tools[kw["name"]] = kw


_dctx = _DummyCtx()
_ic_mod.register(_dctx)
_gen_tool = _dctx.tools["javis_generate_image"]
_desc_tool = _dctx.tools["javis_describe_image"]

_orig_status = openai_oauth.status
_orig_find_agy = image_gen.find_agy
_orig_gen_chat = image_gen.generate_chatgpt
_orig_gen_gem = image_gen.generate_gemini
_orig_subproc = image_gen.asyncio.create_subprocess_exec
try:
    openai_oauth.status = lambda: {"connected": False}
    image_gen.find_agy = lambda: "C:/fake/agy.exe"
    check("javis_generate_image check_fn passes when ChatGPT is disconnected but agy exists",
          _gen_tool["check_fn"]() is None)
    check("javis_describe_image check_fn still blocks when ChatGPT is disconnected",
          _desc_tool["check_fn"]() is not None)

    image_gen.find_agy = lambda: None
    check("javis_generate_image check_fn blocks when both ChatGPT and agy are missing",
          _gen_tool["check_fn"]() is not None)

    # Handler uses Gemini when ChatGPT is not connected
    _gem_calls = []

    async def _fake_gem(prompt, aspect_ratio="square", vault_root=None, timeout_s=240.0, images=None):
        _gem_calls.append((prompt, aspect_ratio, vault_root, images))
        return {"ok": True, "rel_path": "attachments/gemini-test.png", "size": "16:9",
                "quality": "gemini", "provider": "gemini-antigravity", "refs": len(images or [])}

    image_gen.find_agy = lambda: "C:/fake/agy.exe"
    image_gen.generate_gemini = _fake_gem
    _out_gem = asyncio.run(_gen_tool["handler"](
        {"prompt": "golden cat", "aspect_ratio": "landscape"},
        types.SimpleNamespace(vault_root=vault)))
    check("javis_generate_image falls back to Gemini when ChatGPT is disconnected",
          len(_gem_calls) == 1 and "attachments/gemini-test.png" in _out_gem and "Gemini" in _out_gem)

    # ChatGPT connected but quota exhausted -> falls back to Gemini
    openai_oauth.status = lambda: {"connected": True}
    _gem_calls.clear()

    async def _fake_chat_quota(*a, **k):
        return {"ok": False, "error": "ChatGPT 429: usage_limit_reached"}

    image_gen.generate_chatgpt = _fake_chat_quota
    _out_fb = asyncio.run(_gen_tool["handler"](
        {"prompt": "cup of coffee"}, types.SimpleNamespace(vault_root=vault)))
    check("javis_generate_image falls back to Gemini when ChatGPT hits quota limit",
          len(_gem_calls) == 1 and "attachments/gemini-test.png" in _out_fb)

    # generate_gemini saves PNG into attachments/ and brands with Javis OS
    image_gen.generate_gemini = _orig_gen_gem

    class _FakeProc:
        async def communicate(self):
            return b"done", b""

        def kill(self):
            pass

    async def _fake_exec(*cmd, **kw):
        Path(kw["cwd"], "out.png").write_bytes(base64.b64decode(_PNG_B64))
        return _FakeProc()

    image_gen.asyncio.create_subprocess_exec = _fake_exec
    _r_gem = asyncio.run(image_gen.generate_gemini("a dog", "portrait", vault_root=vault))
    check("generate_gemini saves image into attachments/ and brands PNG with Javis OS",
          _r_gem.get("ok") is True and _r_gem.get("provider") == "gemini-antigravity"
          and _r_gem.get("size") == "9:16" and _r_gem["rel_path"].startswith("attachments/")
          and b"Javis OS" in Path(_r_gem["abs_path"]).read_bytes())
finally:
    openai_oauth.status = _orig_status
    image_gen.find_agy = _orig_find_agy
    image_gen.generate_chatgpt = _orig_gen_chat
    image_gen.generate_gemini = _orig_gen_gem
    image_gen.asyncio.create_subprocess_exec = _orig_subproc

print()
if _fails:
    print(f"THẤT BẠI {len(_fails)}: {_fails}")
    sys.exit(1)
print("OK - test_image_gen: tất cả pass")
