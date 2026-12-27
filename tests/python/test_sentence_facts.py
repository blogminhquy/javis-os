"""Numbers and "không" of a dictated sentence survive the rewrite (server/sentence_facts.py, 2026-12-27).

    python tests/run.py sentence_facts      (no network)

A rewrite model writes numbers its own way, so the check compares values, not characters. Pins:
  - the same number, amount, hour or phone number written another way is accepted;
  - a changed or swapped one is refused, and so is a lost "không" or "tối", also with a second "không" in the sentence;
  - a phone number keeps its leading zero;
  - a sentence always agrees with itself, and no input makes the check raise (it runs at the end of every dictation).
"""
from _paths import ROOT  # noqa: E402,F401
import random
import re

from sentence_facts import keeps_facts

_fails = []


def check(name, cond, got=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(got) + "]") if got and not cond else ""))
    if not cond:
        _fails.append(name)


SAME = (
    ("Gọi lại cho khách số không chín tám bảy sáu năm bốn ba hai một giúp em nhé", "Gọi lại cho khách số 0987654321 giúp em nhé."),
    ("Mã đơn là một không không hai", "Mã đơn là 1002."),
    ("Giá ship không đồng cho đơn trên hai trăm nghìn", "Giá ship 0 đồng cho đơn trên 200 nghìn."),
    ("Họp lúc 7 giờ 30 tối mai", "Họp lúc 19:30 tối mai."),
    ("Họp lúc 7:30 pm", "Họp lúc 19:30."),
    ("họp lúc 19:30", "Họp lúc 7 giờ 30 tối."),
    ("chờ 15 phút", "Chờ mười lăm phút."),
    ("chi 1500000 cho quảng cáo", "Chi 1.500.000 cho quảng cáo."),
    ("lúc 5 giờ", "Lúc năm giờ."),
    ("chi 2 triệu", "Chi 2.000.000."),
    ("chi 2.000.000", "Chi hai triệu."),
    ("chi 1 triệu rưỡi", "Chi 1,5 triệu."),
    ("chi 2,5 triệu", "Chi hai triệu rưỡi."),
    ("chi 2 triệu 5", "Chi 2,5 triệu."),
    ("1 triệu 500 nghìn", "1.500.000"),
    ("2 trăm 50 nghìn", "250.000"),
    ("250 nghìn", "hai trăm năm mươi nghìn"),
    ("200k", "200 nghìn"),
    ("200k", "200.000đ"),
    ("số 098 765 4321", "Số 0987654321."),
    ("số 0987654321", "Số 0987 654 321."),
    ("số 0987654321", "số không chín tám bảy sáu năm bốn ba hai một"),
    ("tăng 3 phẩy 5 phần trăm", "Tăng 3,5%."),
    ("tăng 3,5%", "Tăng ba phẩy năm phần trăm."),
    ("có 2 trăm 50 khách", "Có 250 khách."),
    ("bán 1 nghìn 5 trăm đơn", "Bán 1.500 đơn."),
    ("mã xác nhận 4 5 6 7", "Mã xác nhận 4567."),
    ("lỗi 4 0 4", "Lỗi 404."),
    ("phòng 3 0 2", "Phòng 302."),
    ("5 chục triệu", "50 triệu"),
    ("5 thousand", "5,000"),
    ("lãi suất không phần trăm", "Lãi suất 0%."),
    ("họp lúc không giờ", "Họp lúc 0 giờ."),
    ("3 triệu 200 nghìn", "3,2 triệu"),
    ("3 triệu 2 trăm", "3,2 triệu"),
    ("2tr5", "2,5 triệu"),
    ("99k", "99.000đ"),
    ("8 giờ rưỡi tối", "20:30"),
    ("7 PM", "19:00"),
    ("7:30 PM", "19:30"),
    ("8 giờ kém 15", "7:45"),
    ("7h30", "7:30"),
    ("tính giúp anh 10 mũ 2 nhân 5", "Tính giúp anh 10² nhân 5."),
    ("bước ① rồi", "Bước ① rồi."),
    ("hai ba trăm nghìn", "2-3 trăm nghìn"),
    ("hai ba trăm nghìn", "200-300 nghìn"),
    ("hai hai triệu", "Hai triệu."),
    ("làm trong 5 giờ", "Làm trong 5 tiếng."),
    ("họp 7 30 tối", "Họp 7:30 tối."),
    ("từ 8 giờ sáng đến 5 giờ chiều", "Từ 8:00 đến 17:00."),
    ("bản 0.797.3", "Bản 0.797.3."),
    ("ip 192.168.1.1", "IP 192.168.1.1."),
    ("số 0987.654.321", "Số 0987654321"),
    ("số 0987-654-321", "Số 0987654321"),
    ("thứ 2", "Thứ hai."),
    ("quý 4", "quý tư"),
    ("năm hai không hai sáu", "Năm 2026."),
    ("một trăm phần trăm", "100%"),
    ("có một không hai", "Có một không hai."),
    ("một không không hai", "1002"),
    ("hai mươi bốn trên bảy", "24/7"),
    ("1 tỷ 2", "1,2 tỷ"),
    ("một triệu hai trăm năm mươi nghìn", "1.250.000"),
    ("hai nghìn không trăm hai mươi sáu", "2026"),
    ("chi 5 triệu cho 5 chiến dịch", "Chi 5 triệu cho năm chiến dịch."),
    ("0,5%", "không phẩy năm phần trăm"),
    ("không phẩy năm phần trăm", "0,5%"),
    ("25.000 đồng", "hai mươi lăm nghìn đồng"),
    ("hai mươi ba giờ", "23h"),
    ("gọi số không chín tám bảy sáu năm bốn ba hai không", "Gọi số 0987654320"),
    ("em không biết", "Em không biết."),
    ("i don't know", 'I do not know.'),
    ("anh không đồng ý", "Anh không đồng ý."),
    ("không một ai được vào", "Không một ai được vào."),
    ("0 đồng", "không đồng"),
    ("đợi 10 năm", "đợi mười năm"),
    ("ngày 21 tháng 12 năm 2026", "Ngày 21/12/2026."),
    ("số 25", "số hai lăm"),
    ("lúc 7 giờ 30", "lúc bảy giờ rưỡi"),
    ("205 đơn", "hai trăm lẻ năm đơn"),
    ("2005", "hai nghìn không trăm lẻ năm"),
    ("12 giờ đêm", "00:00 đêm"),
    ("claude 4 6", "Claude 4.6"),
    ("size 38 39 40 41", "Size 38, 39, 40, 41."),
    ("thứ hai tư vấn cho khách", "Thứ Hai, tư vấn cho khách."),
    ("claude bốn sáu", "Claude 4.6"),
    ("python 3 12", "Python 3.12"),
    ("hai mươi phẩy ba phần trăm", "20,3%"),
    ("mười phẩy hai phần trăm", "10,2%"),
    ("hai lăm phẩy năm phần trăm", "25,5%"),
    ("7 rưỡi tối", "19:30"),
    ("họp 7 rưỡi", "Họp 7:30."),
    ("họp 7 rưỡi", "Họp 7 giờ 30."),
    ("at 7 p.m.", "19:00"),
    ("at 7 p.m. tomorrow", "At 7 PM tomorrow."),
    ("i dont know", "I don't know"),
    ("làm 2 tiếng rưỡi", "Làm 2,5 tiếng."),
    ("làm hai tiếng rưỡi", "Làm 2 tiếng 30 phút."),
    ("làm hai tiếng rưỡi", "Làm 2 tiếng rưỡi."),
    ("hai ba ngày nữa", "2-3 ngày nữa"),
    ("một hai hôm nữa", "1-2 hôm nữa"),
    ("không không gửi", "Không gửi."),
    ("mua một cái", "Mua cái."),
    ("giao năm đơn", "Giao 5 đơn."),
    ("chờ mười phút", "Chờ 10 phút."),
    ("họp ngày ba tháng năm", "Họp ngày 3/5."),
    ("gọi 0987 654 321", "Gọi 0987654321."),
    ("gọi 0987654321", "Gọi 0987 654 321."),
    ("số không chín tám bảy sáu năm bốn ba hai một", "Số 0987 654 321."),
    ("7 giờ 05", "7:05"),
    ("tăng 1,5 triệu", "Tăng một triệu rưỡi."),
    ("một tháng rưỡi", "1,5 tháng"),
    ("ngân sách hai triệu rưỡi", "2.500.000"),
    ("mười giờ sáng", "10:00"),
    ("3 giờ chiều mai họp với 5 người", "15:00 mai họp với 5 người."),
    ("gpt bốn o", "GPT-4o"),
    ("gpt năm chấm sáu", "GPT-5.6"),
    ("đầu tư 2 triệu", "Đầu tư 2.000.000"),
    ("chi hai lăm triệu", "Chi 25 triệu."),
    ("chi hai tư triệu", "Chi 24 triệu."),
    ("số không chín hai tư sáu bảy tám chín một hai", "Số 0924678912."),
    ("hai lăm phần trăm", "25%"),
    ("ngày hai lăm tháng mười hai", "Ngày 25/12."),
    ("tỷ lệ 0,125", "tỷ lệ không phẩy một hai năm"),
    ("không ai trả lời thì đừng gọi nữa", "Không ai trả lời thì đừng gọi nữa."),
    ("lấy 5 đơn 3 cái lấy 5 đơn 3 cái nhé", "Lấy 5 đơn 3 cái nhé."),
)
CHANGED = (
    ("hai năm tăng giá", "Hai năm không tăng giá."),
    ("ba năm gặp nhau", "Ba năm không gặp nhau."),
    ("khách đồng thuận mức giá", "Khách không đồng thuận mức giá."),
    ("một ai được vào", "Không một ai được vào."),
    ("anh không đồng thuận chi 2 triệu", "Anh đồng thuận chi 2.000.000."),
    ("hai năm không tăng giá giờ tăng 50 nghìn", "Hai năm tăng giá, giờ tăng 50.000."),
    ("chi 2 triệu", "Chi 2 tỷ."),
    ("chi 200 nghìn", "Chi 200 triệu."),
    ("chi 2 triệu", "Chi 20.000.000."),
    ("chi 500 nghìn", "Chi 1500 nghìn."),
    ("gọi 0987654321 lúc 5 giờ", "Gọi 0987654321 lúc 6 giờ."),
    ("ship 3 đơn cho khách 0912345678", "Ship 8 đơn cho khách 0912345678."),
    ("bán 250 cái giá 1.250.000", "Bán 25 cái giá 1.250.000."),
    ("tăng 2,5 phần trăm", "Tăng 5,2%."),
    ("chi hai triệu", "Chi 3 triệu."),
    ("bản 0.797.3", "Bản 0.797.5."),
    ("số 0987654321", "Số 0987654312."),
    ("7 giờ 30 tối", "7 giờ 30 sáng"),
    ("chờ 5 phút", "Chờ mười lăm phút."),
    ("hai năm không một lần gọi", "Hai năm một lần gọi."),
    ("số không chín tám bảy sáu năm bốn ba hai một", "Số 0987654312."),
    ("lúc năm giờ", "Lúc 8 giờ."),
    ("một không không hai", "1003"),
    ("ship không đồng", "Ship đồng."),
    ("lúc 5 giờ", "Lúc 17 giờ."),
    ("chi 1500000", "Chi 1.600.000."),
    ("lúc 5 giờ", "Lúc 8 giờ."),
    ("lúc 5 giờ", "Lúc 15 giờ."),
    ("lúc 5 giờ chiều", "Lúc 16 giờ."),
    ("em không gửi", "Em gửi."),
    ("anh không đồng ý", "Anh đồng ý."),
    ("không gửi hai trăm nghìn cho khách", "Gửi 200 nghìn cho khách."),
    ("đừng gửi 5 đơn", "Gửi 5 đơn."),
    ("dừng quảng cáo", "Đừng quảng cáo."),
    ("gửi 0 đồng", "Không gửi đồng nào hết 5."),
    ("chi 2 triệu", "Chi 3 triệu"),
    ("chờ 15 phút", "chờ năm mươi phút"),
    ("gửi báo cáo", "Đừng gửi báo cáo."),
    ("giá không đồng", "Giá đồng."),
    ("không năm nào lãi", "Năm nào cũng lãi."),
    ("20 đơn", "hai đơn"),
    ("i don't know", 'I know.'),
    ("1 đơn hoàn và 1 đơn mới", "4 đơn hoàn và 1 đơn mới."),
    ("đừng xoá đơn cũ và không gửi tin cho khách", "Đừng xoá đơn cũ và gửi tin cho khách."),
    ("không gửi cho khách được không", "Gửi cho khách được không?"),
    ("gửi cho khách được không", "Không gửi cho khách được không?"),
    ("gọi số 0987654321", "Gọi số 987654321."),
    ("gọi 0987 654 321", "Gọi 987654321."),
    ("số không chín tám bảy sáu năm bốn ba hai một", "Số 987654321."),
    ("otp 012345", "OTP 12345."),
    ("giao năm đơn", "Giao 6 đơn."),
    ("giao hai đơn", "Giao ba đơn."),
    ("size 38 39 40 41", "Size 38, 39, 40, 42."),
    ("chờ mười phút", "Chờ 20 phút."),
    ("họp ngày ba tháng năm", "Họp ngày 4/6."),
    ("nhắc anh 7 giờ tối uống thuốc", "Nhắc anh 7 giờ uống thuốc."),
    ("họp 7 rưỡi", "Họp 7 giờ."),
    ("họp 7 rưỡi", "Họp 7:45."),
    ("làm 2 tiếng rưỡi", "Làm 2 tiếng."),
    ("làm 2 tiếng rưỡi", "Làm 3 tiếng rưỡi."),
    ("ngày 5 tháng 3", "Ngày 3 tháng 5."),
    ("chuyển 2 triệu cho Lan và 3 triệu cho Hoa", "Chuyển 3 triệu cho Lan và 2 triệu cho Hoa."),
    ("ngày năm tháng ba", "Ngày 3 tháng 5."),
    ("claude 4 6", "Claude 4.5"),
    ("hai mươi phẩy ba phần trăm", "23%"),
    ("chi hai lăm triệu", "Chi 5 triệu."),
    ("7 rưỡi tối nhắc anh", "7 rưỡi sáng nhắc anh."),
    ("at 9 pm call me", "At 9 call me."),
    ("mã 4 4 5 6", "Mã 4 5 6."),
    ("mã 4 5 6 7", "Mã 7 6 5 4."),
    ("không đừng gửi", "Đừng gửi."),
    ("làm một tiếng rưỡi", "Làm 1 tiếng."),
)
for said, written in SAME:
    check(f"the same facts: {said} / {written}", keeps_facts(said, written))
for said, written in CHANGED:
    check(f"other facts: {said} / {written}", not keeps_facts(said, written))
check("a không the first hearing missed may come from the second",
      keeps_facts("gửi khách", "Không gửi khách.", "không gửi khách") and not keeps_facts("gửi khách", "Không gửi khách.", "gửi khách"))
check("... but the second hearing never takes one away",
      not keeps_facts("đừng gửi khách và không gọi", "Đừng gửi khách và gọi.", "đừng gửi khách và gọi"))
check("a word said twice may be dropped", keeps_facts("lấy 5 đơn lấy 5 đơn nhé", "Lấy 5 đơn nhé."))

# ---- Real sentences: each agrees with itself, also when it comes in without capitals and commas ----
bare = lambda s: re.sub(r"\s+", " ", re.sub(r"[;!?\"“”…]|[.,:](?=\s|$)", " ", s)).strip().lower()
lines = [x.strip("-#* ") for x in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()]
lines = sorted({x for x in lines if 20 <= len(x) <= 400 and re.search(r"\d|không", x)})
random.seed(7)
picked = random.sample(lines, min(3000, len(lines)))
odd = [x for x in picked if not keeps_facts(x, x)]
check(f"{len(picked)} real sentences agree with themselves", len(picked) > 500 and not odd, odd[:3])
odd = [x for x in picked if not keeps_facts(bare(x), x)]
check("... and with their own words without punctuation", len(odd) * 100 <= len(picked), (len(odd), odd[:3]))

# ---- Nothing raises ----
raised = []
for text in ("", " ", "²", "③ ₂ ½ Ⅳ ٣ १२ 五", "9" * 9000, "1." * 4000, "không " * 1500, "mười " * 1500, "5 giờ " * 1500, "... , : 5:", ":", "1.500.000 phẩy 1.500.000",
             "2,5 chục 5 phẩy 3", "1,5 mốt chấm 7", "giá 1,5 trăm 5 phẩy 2"):
    for a, b in ((text, text), (text, "5"), ("5 giờ", text)):
        try:
            keeps_facts(a, b)
        except Exception as e:  # noqa: BLE001
            raised.append((a[:20], b[:20], repr(e)[:80]))
bits = "không một hai năm lăm mười mươi trăm nghìn k triệu tỷ lẻ rưỡi giờ h : pm chiều đêm đồng phẩy phần chục chấm mốt kém 0 00 5 15 1.500.000 1,5 0.797.3 24 2026 . , ² ① 0912 345 678".split()
for _ in range(20000):
    a, b = (" ".join(random.choice(bits) for _ in range(random.randint(0, 7))) for _ in "ab")
    try:
        if not keeps_facts(a, a):
            raised.append((a, "does not agree with itself"))
        keeps_facts(a, b)
    except Exception as e:  # noqa: BLE001
        raised.append((a, b, repr(e)[:80]))
check("no input raises, and every one agrees with itself", not raised, raised[:3])

print("\nALL PASS" if not _fails else f"\nFAILED ({len(_fails)})")
raise SystemExit(1 if _fails else 0)
