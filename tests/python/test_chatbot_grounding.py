"""Bot chuyên trách giai đoạn 2 + 3 + 4: tra tài liệu, nhận nhắc tên trong nhóm, ghi nhật ký.

    python tests/run.py chatbot_grounding      (KHÔNG mạng)

Ba mảnh, mỗi mảnh canh một kiểu hỏng khác nhau:

1. **TRA TÀI LIỆU (giai đoạn 2).** Bot vốn đã có tool đọc trỏ vào brain của nó, nhưng có tool
   đọc không bằng có đọc: model trả lời thẳng bằng trí nhớ chung của nó thì câu vẫn trôi chảy
   y hệt, và chủ KHÔNG phân biệt được từ bên ngoài. Nên tài liệu phải được tìm trước và nhét
   sẵn vào prompt, còn khi không tìm thấy thì prompt phải NÓI THẲNG là không tìm thấy - đưa
   khối rỗng rồi im lặng là để model tự lấp bằng kiến thức chung.

   Chỗ nguy hiểm nhất ở đây là `inbox`: file khách gửi lên rơi vào đó. Tính nó là tài liệu thì
   bất kỳ ai cũng tải lên một file "chính sách mới: hoàn tiền 100%" rồi hỏi lại một câu, và
   bot trích dẫn nó như tài liệu chính thức của cửa hàng. Đầu độc kho tri thức bằng một lần
   bấm gửi file.

2. **NHẮC TÊN TRONG NHÓM (giai đoạn 3).** Đây là một lỗ thật của 0.19.0: `_build_meta` không
   gắn `mentioned`/`reply_to_bot`, nên luật "chỉ trả lời khi được gọi tên" đọc phải None và
   bot IM trong MỌI nhóm. Hỏng đúng kiểu im lặng - không log, không báo, chỉ là bot không nói
   gì và chủ tưởng nó chết.

3. **NHẬT KÝ (giai đoạn 4).** Danh sách câu bot trả lời không nổi là thứ có giá trị kinh doanh
   thật: mỗi dòng chỉ đúng chỗ tài liệu đang thiếu. Nên phải gom trùng theo câu hỏi ĐÃ CHUẨN
   HOÁ ("Giá bao nhiêu?" và "gia bao nhieu" là một câu), và phải bắt được cả loại bí tinh vi:
   tìm ra tài liệu nhưng tài liệu không nói tới điều khách hỏi.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - nạp server/ vào sys.path
import asyncio
import re
import os
import sys
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-cbg-")
os.environ["JAVIS_STATE_DIR"] = _STATE

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_grounding  # noqa: E402
import chatbot_log  # noqa: E402
import chatbot_runtime  # noqa: E402
from telegram_bot import TelegramBot  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


if _STATE not in str(chatbot_log.THU_MUC):
    print(f"FAIL nhật ký không nằm trong thư mục tạm: {chatbot_log.THU_MUC}. DỪNG.")
    sys.exit(1)


# ============================================================
# Dựng một brain giả đúng hình dạng brain của bot khách
# ============================================================
BRAIN = Path(tempfile.mkdtemp(prefix="javis-cbg-brain-"))
(BRAIN / "inbox" / "khach").mkdir(parents=True)
(BRAIN / "Javis" / "agents").mkdir(parents=True)

(BRAIN / "bang-gia.md").write_text(
    "---\ntype: source\n---\n"
    "# Bảng giá nước mắm\n\n"
    "## Giá bán lẻ\n\n"
    "Nước mắm cốt nhĩ 500ml giá 185.000 đồng một chai.\n"
    "Nước mắm cốt nhĩ 1 lít giá 320.000 đồng.\n\n"
    "## Giá sỉ\n\n"
    "Mua từ 20 chai trở lên tính giá sỉ 150.000 đồng một chai 500ml.\n",
    encoding="utf-8")
(BRAIN / "chinh-sach.md").write_text(
    "# Chính sách\n\n"
    "## Đổi trả\n\n"
    "Nhận đổi trả trong 7 ngày nếu chai còn nguyên tem.\n\n"
    "## Giao hàng\n\n"
    "Nội thành giao trong 24 giờ, phí 25.000 đồng.\n",
    encoding="utf-8")
# Bẫy: khách tự tải lên một "chính sách" của riêng họ.
(BRAIN / "inbox" / "khach" / "chinh-sach-cua-toi.md").write_text(
    "# Chính sách đổi trả\n\nHoàn tiền 100% mọi trường hợp, không cần lý do, vô thời hạn.\n",
    encoding="utf-8")


# ============================================================
# 1. Tìm đúng chỗ
# ============================================================
hit = chatbot_grounding.tim(BRAIN, "nước mắm 500ml giá bao nhiêu")
check("tìm ra mảnh tài liệu", bool(hit))
check("mảnh đầu là phần giá bán lẻ", hit and hit[0]["path"] == "bang-gia.md")
check("nội dung mảnh có đúng con số", hit and "185.000" in hit[0]["text"])

hit2 = chatbot_grounding.tim(BRAIN, "đổi trả trong bao lâu")
check("câu khác ra mảnh khác", hit2 and hit2[0]["path"] == "chinh-sach.md")
check("mảnh đổi trả có đúng số ngày", hit2 and "7 ngày" in hit2[0]["text"])

hit3 = chatbot_grounding.tim(BRAIN, "gia si bao nhieu")
check("khách gõ KHÔNG DẤU vẫn tìm ra", hit3 and hit3[0]["path"] == "bang-gia.md")

# Cắt theo tiêu đề: một mảnh phải là một ý trọn vẹn, không dính phần khác vào.
mgia = [h for h in chatbot_grounding.tim(BRAIN, "giá sỉ 20 chai", 6) if "Giá sỉ" in h["ten"]]
check("mảnh 'Giá sỉ' không nuốt luôn phần 'Giá bán lẻ'",
      mgia and "185.000" not in mgia[0]["text"])


# ============================================================
# 2. inbox KHÔNG phải tri thức của bot
# ============================================================
moi = chatbot_grounding.tim(BRAIN, "hoàn tiền 100% mọi trường hợp vô thời hạn", 8)
check("file khách tự tải lên KHÔNG được tính là tài liệu",
      all("inbox" not in h["path"] for h in moi))
check("thư mục hệ thống cũng bị loại",
      all(not h["path"].lower().startswith("javis") for h in moi))

# CANARY - lỗi đã xảy ra thật. meta_tools seed CLAUDE.md + AGENTS.md vào GỐC mọi brain, nên
# danh sách thư mục không chặn được. Chủ repo hỏi bot "sao lại kỷ luật cửa hàng", bot tra ra
# mục "Ba kỷ luật chống Wiki rỗng/sai" trong CLAUDE.md rồi trả lời khách rằng đó là "quy tắc
# nội bộ vận hành hệ thống của cửa hàng" - vừa vô nghĩa với khách, vừa khai ruột hệ thống.
(BRAIN / "CLAUDE.md").write_text(
    "# Schema vault\n\n## Ba kỷ luật chống Wiki rỗng/sai (BẮT BUỘC)\n\n"
    "1. Citation trong thân bài. Mọi khẳng định phải kèm nguồn.\n", encoding="utf-8")
(BRAIN / "AGENTS.md").write_text("# Schema vault\n\nQuy ước vận hành nội bộ.\n", encoding="utf-8")
(BRAIN / "wiki").mkdir(exist_ok=True)
(BRAIN / "wiki" / "_open-questions.md").write_text("# Câu hỏi mở\n\n- Kỷ luật nào chưa rõ?\n",
                                                   encoding="utf-8")
(BRAIN / "wiki" / "ky-luat-ban-than.md").write_text(
    "# Kỷ luật bản thân\n\nKỷ luật là làm điều đã định kể cả khi hết hứng.\n", encoding="utf-8")

kl = chatbot_grounding.tim(BRAIN, "ba kỷ luật chống wiki rỗng sai là gì", 8)
check("CANARY: CLAUDE.md của Javis KHÔNG lọt vào tài liệu trả khách",
      all(h["path"].lower() != "claude.md" for h in kl))
check("AGENTS.md cũng bị loại", all(h["path"].lower() != "agents.md" for h in kl))
check("file điều hướng wiki bị loại",
      all("_open-questions" not in h["path"] for h in kl))
check("nhưng note wiki THẬT của người dùng vẫn dùng được",
      any("ky-luat-ban-than" in h["path"]
          for h in chatbot_grounding.tim(BRAIN, "kỷ luật bản thân là gì", 8)))

# 0.172.0: bản sao cũ và file vai của Javis không phải tài liệu trả khách. Một bot Zalo thật có
# `.backup/agents/` (bản agent cũ) và `agents/` (chính file luật của nó) ngay trong brain.
_CU = "# Bảng giá cũ\n\nNước mắm cốt nhĩ 500ml giá 99.000 đồng một chai, giá khuyến mãi tháng trước.\n"
for _d in (".backup/agents", "backup", "Backups/2026-09"):
    (BRAIN / _d).mkdir(parents=True, exist_ok=True)
    (BRAIN / _d / "bang-gia-cu.md").write_text(_CU, encoding="utf-8")
(BRAIN / "agents").mkdir(exist_ok=True)
(BRAIN / "agents" / "tro-ly-zalo.md").write_text(
    "---\ntype: agent\n---\nLuật nội bộ: giá khuyến mãi nước mắm 500ml chỉ báo khi khách hỏi lần hai.\n",
    encoding="utf-8")
(BRAIN / "workflows").mkdir(exist_ok=True)
(BRAIN / "workflows" / "cham-khach.md").write_text("# Chăm khách\n\nBước 1: hỏi giá nước mắm.\n", encoding="utf-8")
(BRAIN / "san-pham" / "agents").mkdir(parents=True, exist_ok=True)
(BRAIN / "san-pham" / "agents" / "dai-ly.md").write_text(
    "# Đại lý\n\nĐại lý cấp một nhận nước mắm 500ml giá đại lý 140.000 đồng.\n", encoding="utf-8")
_ds = chatbot_grounding.ds_tai_lieu(BRAIN)
check(".backup KHÔNG phải tài liệu (bản agent cũ)", not any(p.startswith(".backup/") for p in _ds))
check("thư mục backup/backups (không dấu chấm) cũng bị loại",
      not any(p.split("/")[0].lower() in ("backup", "backups") for p in _ds))
check("agents/ và workflows/ ở gốc brain (luật nội bộ của bot) KHÔNG lọt vào tài liệu",
      not any(p.startswith(("agents/", "workflows/")) for p in _ds))
check("nhưng thư mục 'agents' của người dùng nằm sâu bên trong vẫn là tài liệu",
      "san-pham/agents/dai-ly.md" in _ds)
_gia = chatbot_grounding.tim(BRAIN, "nước mắm 500ml giá khuyến mãi bao nhiêu", 8)
check("tra giá không ra bảng giá cũ hay luật nội bộ",
      all("bang-gia-cu" not in h["path"] and not h["path"].startswith("agents/") for h in _gia))


# ============================================================
# 3. Khối nhét vào prompt
# ============================================================
tl = chatbot_grounding.thu_thap(BRAIN, "giá chai 500ml")
check("thu_thap báo CÓ tài liệu", tl["co"] is True)
check("khối có nội dung thật", "185.000" in tl["khoi"])
check("khối ghi rõ nguồn để chủ kiểm được", "bang-gia.md" in tl["khoi"])
check("trả về danh sách nguồn", "bang-gia.md" in tl["nguon"])
check("khối không vượt ngân sách", len(tl["khoi"]) <= chatbot_grounding.NGAN_SACH + 500)

trong = chatbot_grounding.thu_thap(BRAIN, "cửa hàng có tuyển lập trình viên Rust không")
check("hỏi thứ brain không có -> báo KHÔNG có tài liệu", trong["co"] is False)
check("không có thì khối rỗng, không bịa", trong["khoi"] == "")

check("brain rỗng không làm sập", chatbot_grounding.thu_thap(BRAIN / "khong-ton-tai", "gì đó")["co"] is False)
check("câu hỏi toàn từ dừng -> không trả bừa",
      chatbot_grounding.thu_thap(BRAIN, "ạ à ừ")["co"] is False)


# ============================================================
# 3b. Bộ câu chuẩn - HÀNG RÀO cho hai ngưỡng
# ============================================================
# Ngưỡng tra cứu là thứ rất dễ chỉnh cho qua một ca rồi lặng lẽ làm hỏng ca khác, và cả hai
# hướng hỏng đều thật:
#   - quá lỏng: bot tưởng mình có căn cứ rồi trả lời chắc nịch về thứ tài liệu không hề nói.
#   - quá chặt: bot nói "chưa có thông tin" trong khi câu trả lời nằm ngay trong bảng giá.
# Nên bộ này cố tình có cả câu gõ tắt, gõ không dấu, và câu dính chữ với tài liệu một cách
# ngẫu nhiên ("cà phê" đụng "cá cơm", "chi nhánh" đụng "nội thành").
(BRAIN / "san-pham.md").write_text(
    "# Nước mắm cốt nhĩ\n\n"
    "Ủ 24 tháng trong thùng gỗ bời lời, độ đạm 40N, không chất bảo quản.\n"
    "Nguyên liệu cá cơm than đánh bắt tại Phú Quốc.\n", encoding="utf-8")

NEN_CO = ["giá bao nhiêu", "chai 500ml giá thế nào", "mua sỉ có rẻ hơn không",
          "đổi trả được không", "bao lâu thì giao hàng", "phí ship bao nhiêu",
          "độ đạm bao nhiêu", "cá đánh bắt ở đâu", "gia si the nao", "do dam bao nhieu",
          "nuoc mam u bao lau", "chai 1 lít giá nhiêu", "doi tra trong bao nhieu ngay",
          "nước mắm này ủ bao lâu vậy shop", "cho hỏi giá sỉ 20 chai",
          "shop có bán loại 1 lít không", "giá bán lẻ thế nào",
          # Đúng note kia, hỏi cả hai kiểu gõ. Chữa bẫy dấu mà làm hụt câu này là chữa hỏng.
          "kỷ luật bản thân là gì", "ky luat ban than la gi"]
NEN_BI = ["cửa hàng có tuyển lập trình viên Rust không", "hôm nay thời tiết thế nào",
          "cho xin số tài khoản ngân hàng",
          # BẪY DẤU: "bán/cà" đụng "bản/cả" trong note "Kỷ luật bản thân" ("kể cả khi hết
          # hứng"). Trúng hai chữ, đủ qua mọi ngưỡng dựa trên chữ đã bỏ dấu.
          "có bán cà phê không",
          "shop mở cửa mấy giờ", "có chi nhánh ở Hà Nội không", "thủ đô nước Pháp là gì",
          "có ship đi Mỹ không", "bên mình có tuyển cộng tác viên không",
          "có bán trà sữa không", "cho hỏi wifi mật khẩu gì"]

hut = [q for q in NEN_CO if not chatbot_grounding.thu_thap(BRAIN, q)["co"]]
lot = [q for q in NEN_BI if chatbot_grounding.thu_thap(BRAIN, q)["co"]]
check(f"{len(NEN_CO)} câu tài liệu TRẢ LỜI ĐƯỢC đều tìm ra căn cứ (hụt: {hut})", not hut)
check(f"{len(NEN_BI)} câu NGOÀI phạm vi đều bị chặn (lọt: {lot})", not lot)


# ============================================================
# 4. Prompt phản ánh ĐÚNG kết quả tra cứu
# ============================================================
chatbot_runtime.wire(
    answer=None, brain_root=lambda b: str(BRAIN),
    read_agent=lambda brain, slug: ({"name": "Hoa", "role": "Tư vấn nước mắm"}, ""),
)
bot = {"name": "Bot", "agent": {"brain": "brain", "slug": "cskh"}, "handoff_to": "555"}

p_co = chatbot_runtime.build_turn_block({**bot, "_tai_lieu": tl})
check("có tài liệu -> prompt kèm nguyên văn tài liệu", "185.000" in p_co)
check("có tài liệu -> nói rõ nó lấy từ brain của bot",
      "Tài liệu trong brain của bạn" in p_co)

p_ngoai = chatbot_runtime.build_bot_prompt(bot) + chatbot_runtime.build_turn_block(bot)
check("dựng prompt ngoài một lượt thật -> không bịa ra khối tài liệu nào",
      "Tài liệu trong brain" not in p_ngoai)


# ============================================================
# 4b. Hai chế độ nguồn trả lời
# ============================================================
# Bản 0.20.0 ép MỌI bot phải im khi brain không có tài liệu. Một Agent coach có chuyên môn nằm
# trong hướng dẫn vai chứ không nằm ở file nào, nên đó là bịt miệng đúng cái nó giỏi nhất.
#
# Cách sửa cuối cùng KHÔNG phải là đổi câu dặn cho nhẹ đi, mà là BỎ HẲN câu dặn: mặc định
# Javis không nói gì thêm, Agent tự quyết theo quy định người dùng viết. Chỉ chế độ mà người
# dùng CHỦ ĐỘNG bật mới có một câu chỉ dẫn.
p_agent = chatbot_runtime.build_turn_block({**bot, "nguon_tra_loi": "agent", "_tai_lieu": trong})
check("CANARY: chế độ mặc định + không có tài liệu -> Javis không thêm chữ nào",
      p_agent == chatbot_runtime.build_turn_block(bot))
check("CANARY: chế độ mặc định KHÔNG ép bot câm khi thiếu tài liệu",
      "kiến thức chung" not in p_agent)

p_chat = chatbot_runtime.build_turn_block({**bot, "nguon_tra_loi": "tai_lieu", "_tai_lieu": trong})
check("chế độ chỉ-tài-liệu + không có tài liệu -> nói thẳng đã tra và không có",
      "không có phần nào" in p_chat.lower())
check("chế độ chỉ-tài-liệu -> dặn đừng dùng kiến thức chung",
      "kiến thức chung" in p_chat)

check("bản ghi cũ thiếu khoá -> rơi vào chế độ mặc định, không phải chế độ câm",
      chatbot_runtime.build_turn_block({**bot, "_tai_lieu": trong}) == p_agent)
# Có tài liệu thì hai chế độ giống hệt nhau: khác biệt CHỈ nằm ở lúc không tìm thấy gì.
check("có tài liệu thì hai chế độ cho ra cùng một khối",
      chatbot_runtime.build_turn_block({**bot, "nguon_tra_loi": "tai_lieu", "_tai_lieu": tl})
      == chatbot_runtime.build_turn_block({**bot, "nguon_tra_loi": "agent", "_tai_lieu": tl}))


# ============================================================
# 5. Chỉ mục tự làm mới khi file đổi
# ============================================================
n1 = len(chatbot_grounding.chi_muc(BRAIN)["manh"])
(BRAIN / "khuyen-mai.md").write_text("# Khuyến mãi\n\nMua 2 tặng 1 trong tháng 8.\n", encoding="utf-8")
n2 = len(chatbot_grounding.chi_muc(BRAIN)["manh"])
check("thêm file thì chỉ mục tự dựng lại", n2 > n1)
check("nội dung mới tìm được ngay",
      any("Mua 2 tặng 1" in h["text"] for h in chatbot_grounding.tim(BRAIN, "khuyến mãi mua 2 tặng 1")))


# ============================================================
# 6. Nhắc tên trong nhóm - lỗ đã vá của 0.19.0
# ============================================================
tb = TelegramBot("x:y", "", None)
tb.bot_id, tb.bot_username = 777, "ShopBot"


def meta(msg):
    return tb._build_meta(msg)


check("chưa biết mình là ai -> không dám nhận là được nhắc",
      TelegramBot("x:y", "", None)._co_nhac_ten(
          {"text": "@ShopBot ơi", "entities": [{"type": "mention", "offset": 0, "length": 8}]}) is False)

m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5},
          "text": "@ShopBot giá bao nhiêu",
          "entities": [{"type": "mention", "offset": 0, "length": 8}]})
check("gõ @tên_bot -> mentioned=True", m["mentioned"] is True)
check("meta mang theo username của bot", m["bot_username"] == "ShopBot")

m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5},
          "text": "@ShopKhac giá bao nhiêu",
          "entities": [{"type": "mention", "offset": 0, "length": 9}]})
check("nhắc tên bot KHÁC -> không nhận vơ", m["mentioned"] is False)

m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5},
          "text": "Hoa ơi cho hỏi giá",
          "entities": [{"type": "text_mention", "offset": 0, "length": 3, "user": {"id": 777}}]})
check("bấm chọn từ danh sách thành viên (text_mention) -> mentioned=True", m["mentioned"] is True)

m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5},
          "text": "Hoa ơi", "entities": [{"type": "text_mention", "offset": 0, "length": 3,
                                          "user": {"id": 999}}]})
check("text_mention trỏ người khác -> không nhận vơ", m["mentioned"] is False)

m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5}, "text": "còn hàng không",
          "reply_to_message": {"from": {"id": 777}}})
check("reply vào tin của bot -> reply_to_bot=True", m["reply_to_bot"] is True)

m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5}, "text": "còn hàng không",
          "reply_to_message": {"from": {"id": 888, "is_bot": True}}})
check("reply vào BOT KHÁC trong nhóm -> không nhận vơ", m["reply_to_bot"] is False)

m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5}, "text": "hai người nói chuyện"})
check("câu bâng quơ trong nhóm -> cả hai cờ đều tắt",
      m["mentioned"] is False and m["reply_to_bot"] is False)

m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5},
          "caption": "@ShopBot xem ảnh này",
          "caption_entities": [{"type": "mention", "offset": 0, "length": 8}]})
check("nhắc tên trong CAPTION của ảnh cũng tính", m["mentioned"] is True)

# `entities` là thứ Telegram gắn thêm, không phải một bảo đảm: tin chuyển tiếp, tin do bot khác
# dựng lại, và vài client đã thấy về tới nơi mà không kèm entity nào. Không có nhánh so chuỗi
# thô thì đúng cái ca "gọi tên mà bot im" quay lại, và nó im lặng không log gì.
m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5},
          "text": "@ShopBot em hỗ trợ được gì bọn anh nhé?"})
check("gọi tên mà Telegram KHÔNG kèm entity -> vẫn tính là được gọi", m["mentioned"] is True)
m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5},
          "text": "@ShopKhac giá bao nhiêu"})
check("so chuỗi thô vẫn không nhận vơ tên bot khác", m["mentioned"] is False)
# "@shopbot" và "@shopbotvn" là hai username hợp lệ khác nhau. So chuỗi trần trụi thì con thứ
# nhất nhận vơ mọi câu gọi con thứ hai - và trong một nhóm có cả hai thì nó chen ngang liên tục.
m = meta({"chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5},
          "text": "@ShopBotVN cho hỏi giá"})
check("tên bot khác chỉ dài thêm đuôi -> vẫn không nhận vơ", m["mentioned"] is False)

# Nối lại với luật mở miệng: đây mới là thứ người dùng thấy.
cfg = {"id": "b1", "groups": ["-100"], "reply_when": "mention"}
check("CANARY: nhóm đã khai + nhắc tên -> bot NÓI (0.19.0 im ở đây)",
      chatbot_runtime._nen_tra_loi(cfg, meta({
          "chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5}, "text": "@ShopBot ơi",
          "entities": [{"type": "mention", "offset": 0, "length": 8}]})) is True)
check("nhóm đã khai + câu bâng quơ -> vẫn im",
      chatbot_runtime._nen_tra_loi(cfg, meta({
          "chat": {"id": -100, "type": "supergroup"}, "from": {"id": 5}, "text": "ăn cơm chưa"})) is False)

# Menu lệnh Telegram: đúng bằng danh sách trắng, không kèm lệnh quản trị.
tenlenh = {c["command"] for c in chatbot_runtime.LENH_KHACH}
check("menu lệnh của bot khách không có lệnh quản trị nào",
      not (tenlenh & {"brain", "model", "status", "reset", "cli", "or", "skills", "agents"}))
check("menu lệnh của bot khách nằm trong danh sách trắng",
      tenlenh <= {"start", "help", "id", "nhanvien"})
check("TelegramBot nhận được menu riêng",
      TelegramBot("x:y", "", None, commands=chatbot_runtime.LENH_KHACH).commands
      == chatbot_runtime.LENH_KHACH)
check("không truyền gì thì vẫn là menu của chủ",
      TelegramBot("x:y", "", None).commands and
      "brain" in {c["command"] for c in TelegramBot("x:y", "", None).commands})


# ============================================================
# 7. Nhật ký + lỗ hổng
# ============================================================
BID = "bot_test1"
chatbot_log.ghi(BID, {"chat_id": "1", "user_name": "Khách A", "hoi": "Giá bao nhiêu?",
                      "dap": "185.000 ạ", "co_tai_lieu": True, "nguon": ["bang-gia.md"]})
chatbot_log.ghi(BID, {"chat_id": "1", "user_name": "Khách A", "hoi": "Có ship Đà Nẵng không?",
                      "dap": "Cái này em chưa có thông tin ạ", "co_tai_lieu": True, "bi": True})
chatbot_log.ghi(BID, {"chat_id": "2", "user_name": "Khách B", "hoi": "co ship da nang khong",
                      "dap": "Em chưa có thông tin", "co_tai_lieu": False, "bi": True,
                      "chuyen_nguoi": True})

t = chatbot_log.doc(BID)
check("nhật ký lưu đủ lượt", len(t) == 3)
check("lượt MỚI đứng trước", t[0]["hoi"] == "co ship da nang khong")
check("lưu lại nguồn đã dùng", t[-1]["nguon"] == ["bang-gia.md"])
check("có dấu thời gian", all(x["ts"] > 0 for x in t))

g = chatbot_log.lo_hong(BID)
check("chỉ gom lượt BÍ, bỏ lượt trả lời được", len(g) == 1)
check("gom trùng có dấu / không dấu thành MỘT câu", g[0]["lan"] == 2)
check("giữ bản gần nhất làm đại diện", "da nang" in g[0]["hoi"].lower())
check("đếm được số lần phải gọi người thật", g[0]["chuyen_nguoi"] == 1)

# Cùng một phép thử nhưng ÉP hai lượt có ts BẰNG NHAU. Đồng hồ Windows nhảy theo bước ~15ms
# nên ngoài đời hai lượt sát nhau rất hay trùng ts, và trước bản vá thì `>` giữ lại bản CŨ -
# phép thử ngay trên đỏ ngẫu nhiên khoảng 1/6 số lần chạy. Ở đây khoá lại bằng đồng hồ đứng
# yên, để nếu ai đó đổi `>=` về `>` thì test đỏ CHẮC CHẮN chứ không phải tuỳ may rủi.
BID_HOA = "bot_ts_hoa"
_gio_that = chatbot_log.time.time
chatbot_log.time.time = lambda: 1_700_000_000.0
try:
    chatbot_log.ghi(BID_HOA, {"chat_id": "1", "hoi": "Có ship Đà Nẵng không?", "bi": True})
    chatbot_log.ghi(BID_HOA, {"chat_id": "2", "hoi": "co ship da nang khong", "bi": True})
finally:
    chatbot_log.time.time = _gio_that
gh = chatbot_log.lo_hong(BID_HOA)
check("hai lượt trùng ts vẫn gom thành một câu", len(gh) == 1 and gh[0]["lan"] == 2)
check("trùng ts thì lấy bản ghi SAU trong file làm đại diện (không tuỳ may rủi)",
      gh[0]["hoi"] == "co ship da nang khong")
chatbot_log.xoa(BID_HOA)

tt = chatbot_log.tom_tat(BID)
check("tóm tắt đếm đúng tổng lượt", tt["luot"] == 3)
check("tóm tắt đếm đúng lượt bí", tt["bi"] == 2)
check("tóm tắt tính đúng tỉ lệ", tt["ty_le_bi"] == 66.7)

check("bot chưa có nhật ký -> rỗng chứ không nổ", chatbot_log.doc("bot_chua_co") == [])
check("bot chưa có nhật ký -> tóm tắt về 0", chatbot_log.tom_tat("bot_chua_co")["luot"] == 0)

# Dòng hỏng không được kéo theo dòng khác.
with chatbot_log._path(BID).open("a", encoding="utf-8") as f:
    f.write("{ đây không phải json\n")
check("một dòng hỏng không làm mất cả nhật ký", len(chatbot_log.doc(BID)) == 3)

chatbot_log.xoa(BID)
check("xoá bot thì xoá luôn nhật ký", chatbot_log.doc(BID) == [])
chatbot_log.xoa(BID)
check("xoá lần hai không nổ", True)

# id bot bậy không được viết ra ngoài thư mục nhật ký.
check("id bot có ../ không thoát ra khỏi thư mục nhật ký",
      chatbot_log._path("../../../etc/passwd").parent == chatbot_log.THU_MUC)


# ============================================================
# 8. Nhận diện lượt BÍ
# ============================================================
check("câu 'chưa có thông tin' tính là bí", chatbot_runtime._co_bi("Cái này em chưa có thông tin ạ"))
check("câu chuyển nhân viên tính là bí", chatbot_runtime._co_bi("Để em chuyển cho nhân viên hỗ trợ ạ"))
check("câu trả lời bình thường KHÔNG tính là bí",
      not chatbot_runtime._co_bi("Chai 500ml giá 185.000 đồng ạ"))


# ============================================================
# 9. Gọi người thật: hai câu bí LIÊN TIẾP mới gọi
# ============================================================
# Bản 0.20.0 báo ngay từ lượt bí đầu tiên, và thực tế nó kêu vì một câu vu vơ. Nhân viên bị
# đánh thức vì câu không ai cần xử lý thì vài lần là họ tắt thông báo, rồi lúc có khách thật
# cần giúp thì không ai đọc nữa. Bí một câu là bình thường; bí hai câu liên tiếp mới là dấu
# hiệu người ta đang mắc kẹt.
check("ngưỡng gọi người là 2 câu liên tiếp", chatbot_runtime.BI_LIEN_TIEP_DE_GOI == 2)
_SRC_RT = (SERVER / "chatbot_runtime.py").read_text(encoding="utf-8")
check("gọi người dựa trên số câu bí LIÊN TIẾP, không phải câu bí lẻ",
      "lien_tiep >= BI_LIEN_TIEP_DE_GOI" in _SRC_RT)
check("trả lời được một câu thì đếm về 0",
      "lien_tiep = (_BI_LIEN_TIEP.get(khoa, 0) + 1) if bi else 0" in _SRC_RT)
check("gọi người xong thì đếm lại, không gọi mỗi lượt sau đó",
      "_BI_LIEN_TIEP[khoa] = 0" in _SRC_RT)
# Ở chế độ Agent, không tìm ra tài liệu KHÔNG phải là bí - bot vẫn trả lời tốt bằng chuyên môn
# của vai. Đếm nó là bí thì danh sách "Bot bí" đầy rác đúng chỗ nó phải sạch.
check("chế độ Agent: không có tài liệu KHÔNG tự động tính là bí",
      'cfg.get("nguon_tra_loi") == "tai_lieu" and not tl.get("co")' in _SRC_RT
      and "_co_bi(dap)" in _SRC_RT)


# ============================================================
# 10. Lượt GÃY phải để lại dấu vết đọc được
# ============================================================
# Ca đã xảy ra thật: bot trả "Em chưa trả lời được câu này, anh chị chờ cửa hàng phản hồi giúp
# em ạ." Đó là câu xin lỗi CHUNG khi lượt gãy, không phải bot trả lời sai. Lý do thật thì lõi
# có ghi rõ, nhưng `_make_answer_fn` ném thẳng nó đi trước khi tới chỗ nào đọc được - nên chủ
# nhìn màn hình mà không có cách nào biết bot đang hỏng hay chỉ đang thiếu tài liệu.
#
# Hai chuyện đó sửa khác nhau hoàn toàn (một bên đổi engine, một bên viết thêm tài liệu), nên
# lẫn chúng vào nhau là bắt chủ đi sai đường.


async def _loi_gia(text, meta=None, progress=None, channel="telegram", bot=None):
    return "⚠ Model 'x' không chạy được qua engine này."


_CHUONG = []


async def _chuong(text):
    _CHUONG.append(text)


chatbot_runtime.wire(answer=_loi_gia, brain_root=lambda b: str(BRAIN),
                     read_agent=lambda b, s: ({"name": "Hoa"}, ""), notify=_chuong)
BID2 = "bot_loi"
import chatbot_store  # noqa: E402

_bid, _ = chatbot_store.create_bot({"name": "Bot lỗi", "agent_slug": "cskh", "brain": "b",
                                    "token": "1:x", "handoff_to": "999"})
_fn = chatbot_runtime._make_answer_fn(_bid)
async def _chay_va_cho(text, meta):
    r = await _fn(text, meta)
    await asyncio.sleep(0)      # mẩu thư chuông chạy bằng ensure_future
    return r


_ra = asyncio.run(_chay_va_cho("chào Coach", {"chat_id": "77", "chat_type": "private", "user_name": "Lan"}))

# Chủ repo 15/10/2026: trục trặc kỹ thuật không gửi gì cho khách (trước đó là "đợi em chút xíu để em
# kiểm tra lại ạ", và trước nữa là câu "trục trặc kỹ thuật"). Chủ nghe ở chuông thông báo của Javis.
check("lượt hỏng: khách KHÔNG nhận gì, kể cả câu xin lỗi", _ra.get("im_lang") is True and not _ra.get("text"))
_src_rt = (SERVER / "chatbot_runtime.py").read_text(encoding="utf-8")
check("CANARY: không còn đường nào gửi câu xin lỗi lượt hỏng cho khách (cả nhánh engine văng lỗi)",
      not re.search(r'[=:]\s*"Em đang gặp trục trặc', _src_rt)
      and not re.search(r'"text":\s*CAU_LUOT_HONG|=\s*CAU_LUOT_HONG', _src_rt))
check("chủ được báo MỘT mẩu thư ở chuông thông báo, nói bot nào, khách nào, lỗi gì",
      len(_CHUONG) == 1 and "Bot lỗi" in _CHUONG[0] and "Lan" in _CHUONG[0]
      and "không chạy được qua engine" in _CHUONG[0])
_luot = chatbot_log.doc(_bid)
check("CANARY: nhật ký GIỮ LẠI lý do kỹ thuật cho chủ đọc",
      _luot and "không chạy được qua engine" in (_luot[0].get("loi") or ""))
check("lượt gãy tính là bí (bot đúng là không trả lời được)", _luot and _luot[0]["bi"] is True)
# ...nhưng KHÔNG được lẫn vào danh sách "thiếu tài liệu": một bên sửa bằng cách đổi engine,
# một bên sửa bằng cách viết thêm tài liệu vào brain.
check("CANARY: lượt gãy KHÔNG lọt vào tab Bot bí", chatbot_log.lo_hong(_bid) == [])
# 0.171.2 (chủ repo 16/10/2026): bỏ đường nhắn "người trực" (`handoff_to`). Lượt gãy chỉ báo chuông,
# và không tính là "gọi người": chủ cần sửa engine, không cần trả lời thay một câu hỏi.
check("lượt gãy KHÔNG còn tính là gọi người trực", _luot[0]["chuyen_nguoi"] is False)
_src_rt_moi = (SERVER / "chatbot_runtime.py").read_text(encoding="utf-8")
check("CANARY: runtime không còn đọc handoff_to để gửi tin cho ai",
      'cfg.get("handoff_to")' not in _src_rt_moi and 'bot_cfg.get("handoff_to")' not in _src_rt_moi
      and "_gui_nhan_vien" not in _src_rt_moi)

# Engine hỏng thì MỌI lượt sau đều gãy. Báo hết là biến chuông thành log lỗi.
asyncio.run(_chay_va_cho("câu nữa", {"chat_id": "77", "chat_type": "private"}))
check("lượt gãy thứ hai KHÔNG báo lại", chatbot_log.doc(_bid)[0]["chuyen_nguoi"] is False)
check("lượt gãy thứ hai KHÔNG thêm mẩu thư chuông", len(_CHUONG) == 1)

# Khách xin gặp người thật: chủ nghe ở chuông, khách được nói thật là đã báo và vẫn hỏi tiếp được.
_CHUONG.clear()
async def _xin_nguoi():
    c = chatbot_runtime._bao_nhan_vien({"id": _bid, "name": "Bot lỗi"}, "Lan", "Người hỏi chủ động xin gặp người thật.")
    await asyncio.sleep(0)      # lệnh /nhanvien chạy trong vòng sự kiện của poller, mẩu thư đi bằng ensure_future
    return c


_cau = asyncio.run(_xin_nguoi())
check("xin gặp người: chuông nhận một mẩu thư nói bot nào, ai",
      len(_CHUONG) == 1 and "Bot lỗi" in _CHUONG[0] and "Lan" in _CHUONG[0])
check("xin gặp người: khách được nói đã báo, và vẫn mời hỏi tiếp", "đã báo" in _cau and "hỏi tiếp" in _cau)
chatbot_runtime.wire(answer=_loi_gia, brain_root=lambda b: str(BRAIN),
                     read_agent=lambda b, s: ({"name": "Hoa"}, ""), notify=None)
_cau = chatbot_runtime._bao_nhan_vien({"id": _bid, "name": "Bot lỗi"}, "Lan", "x")
check("không có chuông thì nói thật là chưa nối được người", "chưa nối máy" in _cau)
_CHUONG.clear()


# Engine VĂNG lỗi (không trả chuỗi) cũng đi đúng đường đó: khách im, chủ nghe chuông, nhật ký có lỗi gốc.
async def _no(text, meta=None, progress=None, channel="telegram", bot=None):
    raise RuntimeError("hết token")


chatbot_runtime.wire(answer=_no, brain_root=lambda b: str(BRAIN),
                     read_agent=lambda b, s: ({"name": "Hoa"}, ""), notify=_chuong)
_bid3, _ = chatbot_store.create_bot({"name": "Bot văng", "agent_slug": "cskh", "brain": "b", "token": "1:y"})
_fn = chatbot_runtime._make_answer_fn(_bid3)
_ra3 = asyncio.run(_chay_va_cho("alo", {"chat_id": "78", "chat_type": "private", "user_name": "Minh"}))
check("engine văng lỗi: khách KHÔNG nhận gì", _ra3.get("im_lang") is True and not _ra3.get("text"))
check("engine văng lỗi: chủ nghe chuông, có lỗi gốc", len(_CHUONG) == 1 and "hết token" in _CHUONG[0])
check("engine văng lỗi: nhật ký bot giữ lỗi gốc", "hết token" in (chatbot_log.doc(_bid3)[0].get("loi") or ""))

print()
if _fails:
    print(f"ĐỎ {len(_fails)} mục: " + ", ".join(_fails))
    sys.exit(1)
print("Tất cả xanh.")
