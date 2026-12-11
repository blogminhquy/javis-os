"""Bundled plugin: generate images with ChatGPT (OAuth) or fallback to Gemini (Antigravity CLI).

Registers javis_generate_image:
- Uses image_gen.generate_chatgpt when ChatGPT (OAuth) is connected.
- Falls back to image_gen.generate_gemini (Antigravity CLI `agy`, no API key) when ChatGPT is
  not connected or unavailable (no active account, paused, or quota exhausted).
- min_mode=safe: writes files and consumes quota, blocked in suggest mode.
- check_fn: blocks only when neither ChatGPT nor agy is available.

Also registers javis_describe_image (min_mode=readonly) using ChatGPT vision.
"""
from __future__ import annotations

import image_gen
import image_vision
import localefmt
import openai_oauth


_CHATGPT_UNAVAILABLE_HINTS = (
    "chưa kết nối chatgpt",
    "chatgpt (oauth) is not connected",
    "không có tài khoản chatgpt nào sẵn sàng",
    "no signed-in chatgpt account",
    "usage_limit_reached",
    "quota_exceeded",
    "tạm dừng",
    "paused",
)


def _chatgpt_connected() -> bool:
    try:
        return bool(openai_oauth.status().get("connected"))
    except Exception:
        return False


def _should_fallback_gemini(err: str) -> bool:
    low = str(err or "").lower()
    return any(h in low for h in _CHATGPT_UNAVAILABLE_HINTS)


def register(ctx):
    def _check_chatgpt():
        try:
            if not openai_oauth.status().get("connected"):
                return localefmt.chu(
                    "Chưa kết nối ChatGPT (OAuth). Vào trang Model đăng nhập ChatGPT rồi thử lại - "
                    "tính năng này dùng chính gói ChatGPT, không cần API key.",
                    "ChatGPT (OAuth) is not connected. Sign in to ChatGPT on the Models page and try again - "
                    "this uses your ChatGPT plan, no API key needed.")
        except Exception as e:
            return localefmt.chu(
                f"Không kiểm tra được kết nối ChatGPT: {e}",
                f"Could not check ChatGPT connection: {e}")
        return None

    def _check_generate():
        if _chatgpt_connected() or image_gen.find_agy():
            return None
        return localefmt.chu(
            "Chưa kết nối ChatGPT (OAuth) và chưa cài Antigravity CLI (agy) để vẽ bằng Gemini. "
            "Vào trang Model đăng nhập ChatGPT hoặc cài và đăng nhập agy rồi thử lại.",
            "Neither ChatGPT (OAuth) nor Antigravity CLI (agy) is available for image generation. "
            "Sign in to ChatGPT on the Models page or install and sign in to agy, then try again.")

    async def _gen(args, cctx):
        args = args or {}
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return "ERROR: missing 'prompt' (description of the image to generate)."
        aspect = str(args.get("aspect_ratio") or "square")
        quality = str(args.get("quality") or "medium")
        raw = args.get("images") or args.get("image") or []
        if isinstance(raw, str):
            raw = [raw]
        ref_images = [str(x).strip() for x in raw if str(x or "").strip()]

        if _chatgpt_connected():
            res = await image_gen.generate_chatgpt(prompt, aspect, quality,
                                                   vault_root=cctx.vault_root, images=ref_images)
            if not res.get("ok") and _should_fallback_gemini(res.get("error")) and image_gen.find_agy():
                res = await image_gen.generate_gemini(prompt, aspect,
                                                      vault_root=cctx.vault_root, images=ref_images)
        elif image_gen.find_agy():
            res = await image_gen.generate_gemini(prompt, aspect,
                                                  vault_root=cctx.vault_root, images=ref_images)
        else:
            return "ERROR: " + (_check_generate() or "no image provider available")

        if not res.get("ok"):
            return "ERROR: " + str(res.get("error") or "image generation failed")
        rel = res["rel_path"]
        ref_note = f" (using {res.get('refs') or 0} reference image(s))" if res.get("refs") else ""
        alt = prompt[:40].replace("]", "")
        if res.get("provider") == "gemini-antigravity":
            return (f"Generated image with Gemini (aspect {res['size']}){ref_note}, saved at {rel}. "
                    f"Embed it directly in your reply with markdown: ![{alt}]({rel})")
        return (f"Generated image ({res['size']}, quality {res['quality']}){ref_note}, saved at {rel}. "
                f"Embed it directly in your reply with markdown: ![{alt}]({rel})")

    ctx.register_tool(
        name="javis_generate_image",
        description=("Generate or edit an image using the signed-in ChatGPT plan; if ChatGPT is not connected "
                     "or unavailable, automatically falls back to Gemini via Antigravity CLI (agy), no API key needed. "
                     "Parameters: prompt (required description), images (optional list of reference image paths inside "
                     "the brain to preserve product, label, face, or layout), aspect_ratio (square|landscape|portrait), "
                     "quality (low|medium|high, used by ChatGPT). Always pass user-supplied reference image paths in "
                     "images instead of describing them in text. Embed the returned ![](path) in your reply."),
        handler=_gen, min_mode="safe", check_fn=_check_generate,
        schema={"type": "object", "properties": {
            "prompt": {"type": "string", "description": "Detailed description of the image to generate"},
            "aspect_ratio": {"type": "string", "enum": ["square", "landscape", "portrait"],
                             "description": "Aspect ratio, default square"},
            "quality": {"type": "string", "enum": ["low", "medium", "high"],
                        "description": "Detail/quality level (ChatGPT), default medium"},
            "images": {"type": "array", "items": {"type": "string"},
                       "description": ("Reference image paths inside the brain (e.g. attachments/item.jpg). "
                                       "Up to 4 images, each under 12MB.")}},
            "required": ["prompt"]},
    )

    async def _describe(args, cctx):
        args = args or {}
        raw = args.get("images") or args.get("image") or args.get("path") or []
        if isinstance(raw, str):
            raw = [raw]
        anh = [str(x).strip() for x in raw if str(x or "").strip()]
        if not anh:
            return "ERROR: thiếu 'images' (đường dẫn ảnh trong brain, vd attachments/abc.jpg)."
        res = await image_vision.describe_images(anh, str(args.get("question") or ""),
                                                 vault_root=cctx.vault_root)
        if not res.get("ok"):
            return "ERROR: " + str(res.get("error") or "không xem được ảnh")
        return f"ChatGPT đã xem {res['count']} ảnh:\n{res['text']}"

    ctx.register_tool(
        name="javis_describe_image",
        description=("XEM ẢNH trong brain: ChatGPT (gói đang đăng nhập) nhìn ảnh thật rồi tả lại bằng chữ, chép nguyên văn "
                     "chữ/số trong ảnh. Dùng khi bạn KHÔNG tự mở được file ảnh (tool đọc file chỉ đọc chữ, không cho thấy "
                     "ảnh). Tham số: images (đường dẫn ảnh trong brain, tối đa 4), question (cần tìm gì trong ảnh, tuỳ chọn)."),
        handler=_describe, min_mode="readonly", check_fn=_check_chatgpt,
        schema={"type": "object", "properties": {
            "images": {"type": "array", "items": {"type": "string"},
                       "description": "Đường dẫn ảnh trong brain (vd attachments/zalo/abc.jpg). Tối đa 4 ảnh."},
            "question": {"type": "string", "description": "Cần biết gì trong ảnh (tuỳ chọn), vd 'tổng tiền trên hoá đơn'"}},
            "required": ["images"]},
    )
