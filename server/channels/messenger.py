"""Facebook Messenger channel (official Messenger Platform by Meta), 0.134.0: a dedicated bot
answers a Facebook Page's inbox through `messenger_bot.MessengerBot`, fed by the
`/messenger/webhook` route.

The account secret is the three credentials of one Page in one string, "<page id> <page access
token> <app secret>", because the channel-account store keeps one encrypted secret per account.
`messenger_bot.split_credentials` tells the parts apart by shape.
"""
from __future__ import annotations

from channels import KenhSpec
import localefmt

# The Page inbox and Instagram DMs (with comments) of the connected Pages.
NETWORKS = ("facebook", "instagram")

SPEC = KenhSpec(
    id="messenger", nhan="Messenger", kind="bot", logo="messenger", mau="#0866FF",
    lay_token=("Cần Javis có tên miền HTTPS. Ở developers.facebook.com tạo app, thêm sản phẩm Messenger, gắn "
               "Fanpage, đặt webhook bằng địa chỉ và mã xác minh hiện bên dưới (tick messages và "
               "messaging_postbacks, message_echoes, feed), rồi dán ba thứ cách nhau dấu cách: Page ID, token Trang, App secret."),
    tom_tat=("Hộp thư và bình luận Fanpage Facebook. Chỉ chat riêng; ngoài 24 giờ kể từ tin cuối của khách thì "
             "không nhắn lại được. Trả lời người ngoài cần chuyển app Meta sang chế độ Live."),
    nang_luc={"nhom": False, "gui_chu": True, "gui_file": True},
    en={
        "lay_token": ("Javis needs an HTTPS domain. On developers.facebook.com create an app, add the Messenger "
                      "product, connect your Facebook Page, set the webhook with the address and verify token "
                      "shown below (tick messages, messaging_postbacks, message_echoes and feed), then paste three things separated "
                      "by spaces: the Page ID, the Page token, the App secret."),
        "tom_tat": ("Your Facebook Page inbox and comments. Private chats only; no message once 24 hours have passed "
                    "since the customer's last one. Replying to the public needs the Meta app switched to Live."),
    },
)

# The route Meta calls. The Channels form shows it with the verify token (GET /channels/webhook-info).
WEBHOOK_PATH = "/messenger/webhook"
# Step-by-step guide linked from the add-account form (0.436.1): file names in docs/ and docs/en/.
GUIDE = {"vi": "31-messenger-tung-buoc.md", "en": "31-messenger-step-by-step.md"}
# The Apps page has a card that connects a Page with Facebook Login and sets the webhook up (0.436.2): the
# add-account form points there, and a Page connected on that card is already a channel here.
CONNECT_CARD = True
# One bot may serve up to 100 Pages (owner 2026-11-04; other channels keep 20). Meta pushes every Page to the
# one webhook route, so a Page holds no connection or poller while the bot runs. The Page's linked Instagram account
# rides on the same channel account, so this cap covers Instagram too.
MAX_ACCOUNTS_PER_BOT = 100


def _Transport():
    from messenger_bot import MessengerBot
    return MessengerBot


class _Lazy:
    def __call__(self, *a, **kw):
        return _Transport()(*a, **kw)


Transport = _Lazy()


async def verify_token(token: str) -> dict:
    import httpx
    from messenger_bot import split_credentials, whoami
    cr = split_credentials(token)
    thieu = [n for n, k in (("Page ID", "page_id"), ("Page access token", "access_token"),
                            ("App secret", "app_secret")) if not cr.get(k)]
    if thieu:
        return {"ok": False, "error": localefmt.chu("Còn thiếu: " + ", ".join(thieu),
                                                    "Missing: " + ", ".join(thieu))}
    async with httpx.AsyncClient(timeout=15) as c:
        info = await whoami(c, cr["page_id"], cr["access_token"], cr["app_secret"])
    if not info.get("ok"):
        return {"ok": False, "error": info.get("error", "")}
    return {"ok": True, "username": info.get("username", ""), "bot_name": info.get("bot_name", ""),
            "vao_duoc_nhom": False, "account_type": ""}


async def gui(tk: dict, chat_id: str, text: str, chat_type: str = "private", reply_comment: dict = None):
    """`reply_comment` ({"id", "name"}, 2026-11-30): in a comment thread, answer under that one comment."""
    token = str(tk.get("token") or "").strip()
    if not token:
        return False, localefmt.chu("tài khoản Messenger này chưa có thông tin đăng nhập",
                                    "this Messenger account has no credentials yet")
    bot = _Transport()(token, "", None, giau_trang_thai=True)
    if reply_comment:
        return await bot.send_text(chat_id, text, reply_comment=reply_comment)
    return await bot.send_text(chat_id, text)


async def send_images(tk: dict, chat_id: str, paths: list) -> dict:
    token = str(tk.get("token") or "").strip()
    if not token:
        return {"ok": False, "error": localefmt.chu("thiếu thông tin đăng nhập Messenger", "missing Messenger credentials")}
    return await _Transport()(token, "", None, giau_trang_thai=True).send_images(paths, chat_id)


async def send_file(tk: dict, chat_id: str, path: str, caption: str = "", chat_type: str = "private"):
    """Send one image or file the owner picked in the inbox (2026-11-24). `(ok, error)`, as `gui`."""
    token = str(tk.get("token") or "").strip()
    if not token:
        return False, localefmt.chu("tài khoản Messenger này chưa có thông tin đăng nhập",
                                    "this Messenger account has no credentials yet")
    bot = _Transport()(token, "", None, giau_trang_thai=True)
    return await bot.send_file(path, caption, chat=chat_id)


# Instagram chats arrive through the same Page (0.447.0), told apart by the chat id: "ig:<user>" for a direct message,
# "igc:<comment id>" for a comment thread (messenger_bot.IG_PREFIX / IG_COMMENT_PREFIX; not imported here so the
# registry stays light). Everything else on this channel is Facebook.
_INSTAGRAM_PREFIXES = ("ig:", "igc:")


def network_of_chat(external_chat_id: str) -> str:
    """Core hook (conversations.chat_network): the network a stored chat belongs to."""
    return "instagram" if str(external_chat_id or "").startswith(_INSTAGRAM_PREFIXES) else "facebook"
