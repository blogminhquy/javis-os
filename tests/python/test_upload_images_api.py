"""An image the owner drops or pastes into the dashboard chat reaches an API engine (2026-12-16).

    python tests/run.py upload_images_api        (NO network)

The report: on an API key (OpenRouter, Gemini API, Anthropic API...) a pasted screenshot was never seen. The upload lands
in STATE_DIR/.staging, outside the brain, and the API engines' only eyes were `javis_describe_image`, which needs the
ChatGPT plan and refused every path outside the brain. The model then told the user to paste the text instead.

Pinned here:
  1. `vision_input.upload_image_paths` reads the dashboard's upload block, keeps images the check allows, at most 4.
  2. `attach_upload_images` turns the last user message into text plus image parts; `drop_upload_images` undoes it
     with a note that the model cannot see images.
  3. `mcp_hub.owner_upload` opens the upload area on the owner's own turn only: never a customer bot's, a background
     job's or an account's turn, never a file outside the area.
  4. `image_gen.read_reference_image` leaves the brain only through `allow_outside`, and image_vision passes the
     owner-only check.
  5. The dashboard's API turn attaches the images and retries without them when the model refuses.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import base64
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="javis-upimg-")
os.environ.setdefault("JAVIS_STATE_DIR", _TMP)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import image_gen  # noqa: E402
import image_vision  # noqa: E402
import mcp_hub  # noqa: E402
import turn_context  # noqa: E402
import vision_input  # noqa: E402

fails = []


def check(name, cond, them=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(them) + "]") if them and not cond else ""))
    if not cond:
        fails.append(name)


# A real 1x1 picture: where Pillow is installed, vision_input opens the file before it sends it.
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
STAGE = Path(mcp_hub._vung_nhan_file())
STAGE.mkdir(parents=True, exist_ok=True)
SHOT = STAGE / "anh-dan-1.png"
SHOT.write_bytes(PNG)
NOTE = STAGE / "van-ban-dan-1.txt"
NOTE.write_text("chữ", encoding="utf-8")
(STAGE / "accounts" / "lan").mkdir(parents=True, exist_ok=True)
OTHER = STAGE / "accounts" / "lan" / "cua-lan.png"
OTHER.write_bytes(PNG)
OUTSIDE = Path(_TMP) / "ngoai.png"
OUTSIDE.write_bytes(PNG)
VAULT = Path(_TMP) / "brains" / "B"
(VAULT / "attachments").mkdir(parents=True, exist_ok=True)
(VAULT / "attachments" / "a.png").write_bytes(PNG)


def block(*paths, typed="trong ảnh có gì?"):
    """The dashboard's upload block (dashboard/app.js tinDocFile), shortened."""
    lines = "\n".join(f"- {p}" for p in paths)
    return (f"[File đính kèm để ĐỌC (đường dẫn):\n{lines}\nMặc định: chỉ đọc file rồi trả lời, KHÔNG tự lưu đi đâu.]"
            f"\n\n{typed}")


# ============================================================
# 1. Reading the upload block
# ============================================================
text = block(SHOT, NOTE, OUTSIDE)
check("images of the block, text files left out", vision_input.upload_image_paths(text) == [str(SHOT), str(OUTSIDE)])
check("the check decides each path", vision_input.upload_image_paths(text, lambda p: p == str(SHOT)) == [str(SHOT)])
check("a check that raises sends nothing", vision_input.upload_image_paths(text, lambda p: 1 / 0) == [])
check("no block, no image", vision_input.upload_image_paths(f"xem {SHOT}") == [])
many = block(*[STAGE / f"a{i}.png" for i in range(6)])
check("at most MAX_IMAGES", len(vision_input.upload_image_paths(many)) == vision_input.MAX_IMAGES)

# ============================================================
# 2. Attaching, and the retry without images
# ============================================================
msgs = [{"role": "system", "content": "S"}, {"role": "assistant", "content": "trước"}, {"role": "user", "content": block(SHOT)}]
out, ok = vision_input.attach_upload_images(msgs, lambda p: True)
last = out[-1]["content"]
check("attached: text then one image part", ok and isinstance(last, list) and last[0]["type"] == "text"
      and last[1]["type"] == "image_url" and last[1]["image_url"]["url"].startswith("data:image/png;base64,"))
check("the note tells the model to look, the path stays", vision_input.UPLOAD_IMAGE_NOTE in last[0]["text"]
      and str(SHOT) in last[0]["text"])
check("history and the caller's list untouched", out[:2] == msgs[:2] and isinstance(msgs[-1]["content"], str))
check("Anthropic shape: image block first", vision_input.to_anthropic(last)[0]["type"] == "image")
out2, ok2 = vision_input.attach_upload_images(msgs, lambda p: False)
check("nothing allowed: the list comes back as it was", not ok2 and out2[-1]["content"] == msgs[-1]["content"])
check("a last message that is not the user's is left alone",
      vision_input.attach_upload_images(msgs[:2], lambda p: True)[1] is False)
back = vision_input.drop_upload_images(out)
check("retry: plain text again, no image", isinstance(back[-1]["content"], str) and not vision_input.has_images(back))
check("retry: the note now says the images were removed", vision_input.UPLOAD_IMAGE_DROPPED in back[-1]["content"]
      and vision_input.UPLOAD_IMAGE_NOTE not in back[-1]["content"])
for s in (vision_input.UPLOAD_IMAGE_NOTE, vision_input.UPLOAD_IMAGE_DROPPED):
    check("model-facing notes: no em or en dash", chr(0x2014) not in s and chr(0x2013) not in s)

# ============================================================
# 3. owner_upload: the owner's own turn only
# ============================================================
check("no turn behind the call: closed", not mcp_hub.owner_upload(SHOT))


def with_turn(turn, fn):
    tok = turn_context.bind(turn)
    try:
        return fn()
    finally:
        turn_context.reset(tok)


owner = turn_context.make("dashboard", chat_id="s1", la_chu=True, session_id="s1")
bot = turn_context.make("zalo", sender_id="khach", chat_id="c1", la_chu=False)
background = turn_context.make("background")
check("owner's turn: their upload opens", with_turn(owner, lambda: mcp_hub.owner_upload(SHOT)))
check("owner's turn: an account's upload stays closed", not with_turn(owner, lambda: mcp_hub.owner_upload(OTHER)))
check("owner's turn: a file outside the area stays closed", not with_turn(owner, lambda: mcp_hub.owner_upload(OUTSIDE)))
check("owner's turn: '..' out of the area stays closed",
      not with_turn(owner, lambda: mcp_hub.owner_upload(STAGE / ".." / "ngoai.png")))
check("customer bot's turn: closed", not with_turn(bot, lambda: mcp_hub.owner_upload(SHOT)))
check("background job: closed", not with_turn(background, lambda: mcp_hub.owner_upload(SHOT)))

# ============================================================
# 4. The describe fallback leaves the brain only through allow_outside
# ============================================================
check("brain image reads as before", image_gen.read_reference_image("attachments/a.png", str(VAULT)).get("ok"))
check("upload refused with no door", not image_gen.read_reference_image(str(SHOT), str(VAULT)).get("ok"))
check("upload read through the door", image_gen.read_reference_image(str(SHOT), str(VAULT), allow_outside=lambda p: True).get("ok"))
check("a door that raises opens nothing",
      not image_gen.read_reference_image(str(SHOT), str(VAULT), allow_outside=lambda p: 1 / 0).get("ok"))
check("image_vision's door is the owner-only check", with_turn(owner, lambda: image_vision._owner_upload(SHOT))
      and not with_turn(bot, lambda: image_vision._owner_upload(SHOT)))
src_iv = (Path(SERVER) / "image_vision.py").read_text(encoding="utf-8")
check("describe_images reads through that door", "read_reference_image(p, vault_root, allow_outside=_owner_upload)" in src_iv)

# ============================================================
# 5. The dashboard's API turn (source pins: the turn needs a live socket)
# ============================================================
src = (Path(SERVER) / "main.py").read_text(encoding="utf-8")
check("the API turn attaches the owner's uploads",
      "vision_input.attach_upload_images(\n                                or_messages, mcp_hub._own_upload)" in src)
check("only for a provider that can carry images", "if vision_input.supported(prov):\n                            or_messages, _img_turn" in src)
check("a refusal is retried once without the images", "or_messages = vision_input.drop_upload_images(or_messages)" in src)
check("not after a tool ran, not for quota or an outage", "not _img_tool_ran and not _limit_hit" in src
      and "aux_engine.COOLDOWN_QUOTA_S, aux_engine.COOLDOWN_DOWN_S)):" in src)

if fails:
    print(f"\n{len(fails)} FAILED")
    sys.exit(1)
print("\nAll passed")
