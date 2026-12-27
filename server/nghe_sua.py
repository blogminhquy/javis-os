"""Sửa chữ NGHE NHẦM theo ngữ cảnh, trước khi câu nói đi vào bộ não.

Vì sao có lớp này (0.59.24): người dùng nói lẫn tiếng Việt và tiếng Anh, và máy nghe (Web
Speech của trình duyệt lẫn Whisper) chép từ tiếng Anh thành từ gần âm: "Javis" thành "David",
"Jarvis", "Gia vít", "Ja vịt"; tên công cụ, tên dự án cũng cùng số phận. Câu đến bộ não mang
từ sai đó, Javis trả lời bám nghĩa đen ("David là ai?") nghe rất buồn cười. Sửa ở tầng máy
nghe thì không được: Web Speech không nhận từ điển riêng, còn Whisper chỉ nhận một gợi ý.

Cách làm, ba lớp bổ trợ nhau:
  1. `goi_y_whisper` - đưa bộ từ vựng vào tham số `prompt` của Whisper để nó ưu tiên viết
     đúng những tên này (hotwords). Chỉ Groq Whisper có, Web Speech không.
  2. `sua` - hai luật khác nhau cho hai loại từ (2026-12-27):
     - TÊN TRỢ LÝ ("Javis"): so khớp MỜ THEO ÂM. Mỗi từ (hoặc cặp từ, vì "Javis" hay bị tách
       thành "Gia vít") được rút về một khoá âm (bỏ dấu, gộp những âm máy nghe hay lẫn: j/gi/d/z,
       v/w, đuôi s/t/d). Trùng gần như hoàn toàn thì sửa ở mọi vị trí; trùng vừa phải thì CHỈ sửa
       khi đứng ở vị trí GỌI TÊN (đầu câu, trước "ơi", sau "hey"...).
     - MỌI TỪ KHÁC (thuật ngữ AI, từ người dùng khai): chỉ sửa khi mặt chữ đã là chính từ đó viết
       tách ra ("open router"), hoặc lệch đúng một chữ cái và thứ máy chép KHÔNG phải một từ có
       thật ("Jemini"). Khoá âm bỏ hết dấu nên quá thô cho nhóm này: nó từng đổi "hạn chót" thành
       "Anthropic", "quá dài" thành "Claude", "Claude Code" thành "Claude Codex".
  3. Bộ não giọng được dặn (voice_brain.SYSTEM_PROMPT) rằng câu đến từ máy nghe và phải hiểu
     theo ngữ cảnh. Những ca lớp 2 cố ý bỏ qua (xem `_NGOI_THU_BA`) trông cậy vào lớp này.

Ranh giới của lớp 2, phải giữ để không sửa bừa:
  - KHÔNG SỬA GÌ THÌ TRẢ LẠI Y NGUYÊN (cùng luật với stt.loc_ao_giac): ghép lại nguyên văn
    từng đoạn, không tách rồi nối bằng khoảng trắng.
  - Từ đứng sau "cho", "với", "của"... là đang nói về NGƯỜI THỨ BA ("nhắn cho David là...")
    thì để yên, kể cả khi trùng âm hoàn toàn. Thà sót một lần gọi tên còn hơn đổi tên bạn của
    người dùng thành tên trợ lý.
  - Từ trùng âm mà theo sau là một từ VIẾT HOA khác ("David Beckham") là tên riêng hai chữ,
    để yên.
  - Sửa xong chạy lại phải ra đúng chuỗi đó (idempotent), vì câu có thể đi qua lớp này hai lần
    (endpoint /stt rồi lại WebSocket).

Module này KHÔNG đọc settings: nhận chữ + bộ từ vựng, trả chữ. `vocabulary(cfg)` ở dưới chỉ là
hàm tiện ích rút bộ từ vựng từ settings cho chỗ gọi, để ba cửa nghe (mic dashboard, Telegram,
Zalo) dùng cùng một danh sách.
"""
import difflib
import re
import unicodedata

# Tên trợ lý luôn có mặt, không cần người dùng khai. Bộ từ vựng người dùng thêm nằm ở
# settings `voice.hotwords` (chuỗi, ngăn bằng dấu phẩy hoặc xuống dòng).
BASE_VOCABULARY = ("Javis",)
# Thuật ngữ AI và sản phẩm hay bị nghe nhầm, đưa vào LỚP SỬA luôn (không chỉ mồi Whisper). "Groq" và
# "Grok" đều có, nên cả hai được giữ như máy chép; "Grox" gần cả hai như nhau thì để model viết lại quyết (2026-12-27).
AI_TERMS = ("Javis OS", "Groq", "Grok", "Claude", "ChatGPT", "Gemini", "OpenAI", "OpenRouter",
             "DeepSeek", "Ollama", "Whisper", "Codex", "Antigravity", "Anthropic", "Telegram")
MAX_VOCABULARY = 60          # Whisper chỉ nhìn ~224 token cuối của prompt; hơn nữa là vô ích
MAX_GHEP = 3              # ghép tối đa 3 tiếng liền nhau làm một ứng viên ("Gia vít", "Open Router")
MAX_GOI_Y = 600           # trần độ dài prompt gửi Whisper (stt.groq_nghe cũng cắt ở mức này)

# Từ tiếng Anh người Việt hay nói xen, CHỈ để mồi Whisper, không đưa vào lớp sửa mờ `sua` (sửa
# mờ với cả chục từ thông dụng thì dễ đổi nhầm từ tiếng Việt). Vì sao cần (0.64.67): Whisper
# được ép `language=vi`, gặp "GitHub Actions" nó viết theo âm Việt thành "huyết áp Action".
# Prompt có sẵn vài từ tiếng Anh viết nguyên chính tả là tiền lệ để nó giữ chính tả tiếng Anh
# cho cả những từ không có trong danh sách.
TU_TIENG_ANH_MOI = (
    "GitHub", "GitHub Actions", "commit", "push", "pull request", "merge", "deploy", "server",
    "VPS", "API", "API key", "MCP", "workflow", "agent", "skill", "dashboard", "prompt",
    "model", "token", "bug", "log", "Claude Code", "Codex", "Facebook Ads", "landing page",
    # 0.231.0: AI products the owner names all the time; "ChatGPT" came out as "chắc gpt".
    "ChatGPT", "OpenAI", "Claude", "Gemini", "Grok", "OpenRouter", "Antigravity", "Telegram", "Zalo",
    "livestream", "inbox", "content", "marketing", "email",
)

# Trùng âm từ mức này trở lên: sửa ở mọi vị trí (thực tế là trùng khoá âm hoàn toàn).
NGUONG_MOI_NOI = 0.95
# Trùng âm từ mức này trở lên: chỉ sửa khi đứng ở vị trí gọi tên.
NGUONG_GOI_TEN = 0.8
# Khoá âm ngắn hơn mức này chỉ được sửa khi trùng HOÀN TOÀN: "đặt" (dat) so với "davit" đã
# được 0,75, đủ để một câu lệnh bình thường mất chữ cuối.
KHOA_MIN_MO = 4

# Từ đứng TRƯỚC vị trí gọi tên: "hey Javis", "ok Javis", "này Javis", "cảm ơn Javis".
_MO_DAU = frozenset("""
hey hi hello ok okay alo alô này ê ơi à ừ ờ ừm um rồi thôi nào chào ơn xin cám cảm thanks thank
""".split())
# Từ đứng SAU vị trí gọi tên: "Javis ơi", "Javis à", "Javis này".
_KET_GOI = frozenset("ơi à ạ nhé nha này ei ê hey".split())
# Từ đứng trước cho biết đang nói về NGƯỜI THỨ BA, không phải gọi trợ lý.
_NGOI_THU_BA = frozenset("""
cho với của gặp tên ông bà chú cô bác cậu mợ dì thằng con
to with for from named mr mrs ms miss
""".split())
# Ranh giới câu trong đoạn ngăn cách giữa hai từ.
_RANH_CAU = re.compile(r"[.!?…\n,;:()\[\]\"“”]")
_TU = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?", re.U)   # một "tiếng": chữ cái, không số
# Hotwords are spelling hints, never permission to change a command or amount.
PROTECTED_WORDS = frozenset("""
không chẳng chưa đừng chớ dừng hủy huỷ bật tắt mở đóng xóa xoá gửi chuyển
thêm bớt tăng giảm mua bán đặt đọc ghi lưu sửa xong chỉ trừ trước sau
một hai ba bốn tư năm sáu bảy tám chín mười mươi trăm nghìn ngàn triệu tỷ
no not never don't stop cancel enable disable open close delete send transfer
one two three four five six seven eight nine ten hundred thousand million
""".split())
# Everyday Vietnamese function words, compared WITH their tone marks (2026-11-13). A group of two or three syllables
# that holds one of them is ordinary speech far more often than a misheard name: "đã viết" has nearly the sound key of
# "Javis" and "cần và" exactly that of "Canva", so "rồi đã viết xong" became "rồi Javis xong" and "anh cần và em" became
# "anh Canva em". Such a group is only taken when it is already spelled like the term; the rewrite model, which reads
# the whole sentence and its context, decides the rest. One syllable alone ("David") is never held back by this.
COMMON_WORDS = frozenset("""
đã sẽ đang vì và cần có là mà thì để khi nếu như nhưng hay hoặc cũng rất lại còn vẫn đều được bị phải nên muốn
biết làm đi đến ra vào lên xuống về ở trong ngoài trên dưới đó kia ấy đây thế vậy gì sao ai tôi anh em mình chị
bạn nó họ các những cái việc người
""".split())
# Khối ngữ cảnh dashboard chèn TRƯỚC lời nói: FILE ĐANG MỞ (đang mở file trong trình sửa) rồi
# NGỮ CẢNH GIAO DIỆN. Cả hai không phải lời nói. 0.65.29: trước chỉ nhận khối sau, nên khi đang mở
# file thì khối FILE bị tính là lời nói; dòng JAVIS_NGHE (chỉ có lời nói) bị coi là cắt chữ, và
# cả lượt lặng lẽ rơi sang bộ não chính dù đã chọn bộ não trả lời nhanh.
_UI_CONTEXT = re.compile(r"\A(?:\s*\[(?:FILE ĐANG MỞ trong trình sửa của Javis:|NGỮ CẢNH GIAO DIỆN:)"
                         r"[^\]]*\]\s*)+")
# Speech can contain literal identifiers. Do not rewrite pieces of paths, URLs or email.
VERBATIM = re.compile(r"\S*(?:[/\\@:_]|\w\.\w)\S*")


def split_ui_context(text):
    """Return the exact dashboard prefix separately from the spoken words."""
    s = str(text or "")
    m = _UI_CONTEXT.match(s)
    return (s[:m.end()], s[m.end():]) if m else ("", s)

# Gộp những âm máy nghe hay lẫn. Chạy THEO THỨ TỰ: cặp chữ trước, chữ đơn sau.
_AM_DOI = (("gi", "d"), ("ph", "f"), ("th", "t"), ("tr", "c"), ("ch", "c"), ("kh", "k"),
           ("ng", "n"), ("nh", "n"), ("qu", "k"), ("gh", "g"), ("ck", "k"), ("sh", "s"),
           ("ee", "i"), ("ea", "i"), ("oo", "u"), ("ay", "e"), ("ai", "e"), ("ey", "e"))
_AM_DON = str.maketrans({"j": "d", "z": "d", "w": "v", "c": "k", "q": "k", "x": "s",
                         "y": "i", "h": ""})
_DUOI_TAC = re.compile(r"[tdskpc]+$")      # đuôi tắc/xát máy nghe hay đổi cho nhau: -s/-t/-d
_R_TRUOC_PHU_AM = re.compile(r"r(?=[^aeiou]|$)")


def bo_dau(s: str) -> str:
    """Bỏ dấu tiếng Việt, hạ chữ thường. `đ` không tách được bằng NFD nên đổi tay."""
    s = unicodedata.normalize("NFD", str(s or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d")


def khoa_am(tu: str) -> str:
    """Rút một từ (hay cụm đã ghép liền) về khoá âm để so mờ.

    Ví dụ: Javis, David, Davis, Jarvis, Gia vít, Ja vịt, Đa vít -> đều là "davit".
    """
    s = re.sub(r"[^a-z]", "", bo_dau(tu))
    if not s:
        return ""
    for a, b in _AM_DOI:
        s = s.replace(a, b)
    s = s.translate(_AM_DON)
    s = _R_TRUOC_PHU_AM.sub("", s)             # "jarvis" -> "javis": r trước phụ âm câm
    s = re.sub(r"(.)\1+", r"\1", s)            # chữ kép -> đơn
    s = _DUOI_TAC.sub("t", s) if _DUOI_TAC.search(s) else s
    return s


def do_giong(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def similar_from(a: str, b: str, floor: float) -> float:
    """`do_giong(a, b)` when it reaches `floor`, else 0.0, without paying for the full comparison.

    `sua` only ever asks "is this at least 0.8 alike", and nearly every pair it tries is nowhere near. The two cheap
    upper bounds difflib offers (lengths, then shared letters) settle those, so the costly matcher runs for the few
    pairs that can pass. Measured 2026-11-13 with 90 terms: an 80-word dictation took 3.5 s and now takes 0.01 s,
    a 400-word one took 17.8 s and now takes 0.04 s. The old loop also froze every other request meanwhile."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if 2.0 * min(la, lb) / (la + lb) < floor:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b)
    if sm.quick_ratio() < floor:
        return 0.0
    r = sm.ratio()
    return r if r >= floor else 0.0


def split_vocabulary(chuoi) -> list:
    """Chuỗi người dùng gõ ở ô cài đặt -> danh sách từ, giữ thứ tự, bỏ trùng (không phân biệt hoa thường)."""
    ra, da = [], set()
    for phan in re.split(r"[,\n;]+", str(chuoi or "")):
        t = " ".join(phan.split())
        if not t or len(t) > 40:
            continue
        k = t.lower()
        if k in da:
            continue
        da.add(k)
        ra.append(t)
    return ra


def vocabulary(cfg: dict) -> list:
    """Bộ từ vựng hiệu lực: tên trợ lý + từ người dùng khai ở `voice.hotwords`."""
    v = (cfg or {}).get("voice") or {}
    ra = list(BASE_VOCABULARY)
    da = {t.lower() for t in ra}
    for t in split_vocabulary(v.get("hotwords")):
        if t.lower() not in da:
            da.add(t.lower())
            ra.append(t)
    return ra[:MAX_VOCABULARY]


def fix_vocabulary(cfg: dict) -> list:
    """Bộ từ vựng cho LỚP SỬA LUẬT: `vocabulary` cộng thuật ngữ AI (AI_TERMS).

    Tách khỏi `vocabulary` vì danh sách đó cũng là mồi cho Whisper, mà Whisper chỉ giữ phần CUỐI prompt:
    đưa thuật ngữ AI vào đó sẽ đẩy từ người dùng khai (Pancake, Webcake) ra xa âm thanh (2026-11-06).
    """
    ra = list(vocabulary(cfg))
    da = {t.lower() for t in ra}
    for t in AI_TERMS:
        if t.lower() not in da:
            da.add(t.lower())
            ra.append(t)
    return ra[:MAX_VOCABULARY + len(AI_TERMS)]


def goi_y_whisper(tv, ky_thuat=TU_TIENG_ANH_MOI) -> str:
    """Tham số `prompt` cho Whisper: một danh sách tên, ngăn bằng phẩy, khép bằng dấu chấm.

    Whisper coi prompt là "đoạn trước" của bản ghi và bắt chước cách viết trong đó, nên chỉ cần
    tên xuất hiện là nó ưu tiên chép đúng chính tả ấy. Cố ý KHÔNG viết thành câu ("Nói chuyện
    với Javis") vì gặp im lặng Whisper hay chép lại chính câu mồi.

    `ky_thuat` (mặc định `TU_TIENG_ANH_MOI`) đứng TRƯỚC bộ từ vựng: Whisper chỉ giữ phần cuối
    prompt, nên từ người dùng khai phải ở sát audio nhất; cắt độ dài thì bỏ từ mồi chung trước.
    """
    ds = [t for t in (tv or []) if t]
    da = {t.lower() for t in ds}
    moi = [t for t in (ky_thuat or ()) if t and t.lower() not in da]
    while moi and len(", ".join(moi + ds)) + 1 > MAX_GOI_Y:
        moi.pop()
    # Still too long: drop from the FRONT, the end sits next to the audio (stt keeps the last part too).
    while len(ds) > 1 and not moi and len(", ".join(ds)) + 1 > MAX_GOI_Y:
        ds.pop(0)
    ds = moi + ds
    return (", ".join(ds) + ".") if ds else ""


def _ung_vien(toks, i, n, s):
    """Ghép n tiếng liền nhau từ vị trí i, chỉ khi giữa chúng thuần khoảng trắng."""
    if i + n > len(toks):
        return None
    for k in range(i, i + n - 1):
        if not s[toks[k].end():toks[k + 1].start()].isspace():
            return None
    return s[toks[i].start():toks[i + n - 1].end()]


def _o_vi_tri_goi_ten(toks, i, n, s) -> bool:
    truoc = toks[i - 1] if i > 0 else None
    sau = toks[i + n] if i + n < len(toks) else None
    if truoc is not None:
        khoang_truoc = s[truoc.end():toks[i].start()]
        if bo_dau(truoc.group(0)) in {bo_dau(x) for x in _MO_DAU}:
            return True
    if sau is None:
        return bool(_RANH_CAU.search(s[toks[i + n - 1].end():]))
    khoang_sau = s[toks[i + n - 1].end():sau.start()]
    if _RANH_CAU.search(khoang_sau):
        return True
    return sau.group(0).lower() in _KET_GOI


def _ngoi_thu_ba(toks, i, s) -> bool:
    if i == 0:
        return False
    truoc = toks[i - 1]
    if _RANH_CAU.search(s[truoc.end():toks[i].start()]):
        return False
    return truoc.group(0).lower() in _NGOI_THU_BA


def _ten_rieng_hai_chu(toks, i, n, s, term) -> bool:
    """"David Beckham": từ sau viết hoa, dính liền bằng khoảng trắng, mà từ vựng chỉ một tiếng."""
    if " " in term or i + n >= len(toks):
        return False
    sau = toks[i + n]
    if not s[toks[i + n - 1].end():sau.start()].isspace():
        return False
    w = sau.group(0)
    return w[:1].isupper() and w.lower() not in _KET_GOI and w != "OS"


# Known mishearings, matched by spelling: no sound key involved. The assistant's name often comes out as "Jarvis"
# (2026-11-06). The AI products below are the ones a Vietnamese ear spells out the same wrong way every time.
KNOWN_MISHEARINGS = (("Jarvis OS", "Javis OS"), ("Jarvis", "Javis"))
_KNOWN_MISHEARINGS_RE = [(re.compile(r"(?<!\w)" + re.escape(a) + r"(?!\w)", re.IGNORECASE), b)
                 for a, b in KNOWN_MISHEARINGS] + [(re.compile(r"(?<![\w/@.])(?:" + a + r")(?![\w/@])", re.IGNORECASE), b)
                 for a, b in (
    (r"(?:chắc|chát|chạt|chách|chat)[ -](?:gpt|gbt|gpd|jpt|g[ .]p[ .]t)", "ChatGPT"),
    # "đẩy lên cloud code mới": code that goes up to the cloud.
    (r"(?:(?<!lên )cloud|claud|clau|clot|claw|lót|(?:cờ|cơ|cl)[ ](?:lốt|lót|lao|lâu|lau|lát|lô|lo))[ ]code",
     "Claude Code"),
)]


def fix_known_mishearings(text) -> str:
    s = str(text or "")
    for rx, rep in _KNOWN_MISHEARINGS_RE:
        s = rx.sub(rep, s)
    return s


# The assistant's name, for the sound-alike rule. Every other term goes through `_spelled_like`.
_ASSISTANT = frozenset(t.lower() for t in BASE_VOCABULARY)
# What a half-heard "Javis" looks like once the tone marks are gone: one open "a" syllable, then v (or w, b, ph) with
# i or e. "đầu viết" and "đa nhịp" share most of the sound key and are ordinary words.
_ASSISTANT_SHAPE = re.compile(r"(?:gi|ch|tr|[bcdhjklnrstxyz])?a[hr]?(?:ph|[vwbf])[iye][a-z]{0,2}")
# Two everyday phrases with the full sound of "Javis" ("duck skin", "spices"): only fixed where a name is called.
_ORDINARY_PHRASES = frozenset(("da vịt", "gia vị"))


def _one_letter_apart(a: str, b: str) -> bool:
    """The two spellings differ by exactly one letter (changed, added or dropped)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    rest_a, rest_b = a[i:], b[i:]
    return rest_a[1:] == rest_b[1:] or rest_a[1:] == rest_b or rest_a == rest_b[1:]


# Words of the trade the English dictionary does not know, one letter away from a product name.
_TRADE_WORDS = frozenset("codec codecs webcam webcast openapi".split())


def _vietnamese_shape(word: str) -> bool:
    """The letters of a Vietnamese syllable, tone marks aside."""
    import phien_am
    return phien_am._la_am_tiet_viet(bo_dau(word))


def _is_real_word(word: str) -> bool:
    """A word somebody can have said: a Vietnamese syllable, an abbreviation, or a word of the English dictionary."""
    low = word.lower()
    if not word.isascii() or (len(word) >= 2 and word.isupper()) or low in _TRADE_WORDS or _vietnamese_shape(word):
        return True
    import phien_am
    try:
        return phien_am.tra_cmu(low) is not None
    except Exception:   # noqa: BLE001 - no dictionary: treat it as a word and leave it alone
        return True


def _plain(joined: str) -> str:
    return bo_dau(joined).replace("y", "i")


def _joined(text: str) -> str:
    return "".join(text.lower().split())


def _spelling_index(terms) -> dict:
    """The terms fixed by spelling, looked up by their letters."""
    exact, plain = {}, {}
    for t in terms:
        exact.setdefault(_joined(t), t)
        plain.setdefault(_plain(_joined(t)), t)
    return {"exact": exact, "plain": plain}


def _by_spelling(words: list, index: dict) -> str:
    """The term that `words` (one to three syllables as heard) are another spelling of, or "". Spelling only, never
    sound: a wrong fix turns a sentence that was heard right into nonsense, and the rewrite model reads what this
    leaves."""
    heard = "".join(words).lower()
    if heard in index["exact"]:
        return index["exact"][heard]                            # "open router", "pan cake"
    term = index["plain"].get(_plain(heard), "")
    if term:
        # Same letters, other tone marks. "za lô" holds a syllable no Vietnamese word has; "Cà Na" for "Cà Ná" is a
        # name when the recognizer itself wrote it as one. "bao ăn" for a customer named "Bảo An" is neither.
        if any(not _vietnamese_shape(w) for w in words):
            return term
        name = len(words) >= 2 and len(words) == len(term.split()) and all(w[:1].isupper() for w in words)
        return term if name else ""
    if not heard.isascii() or len(heard) < 4:
        return ""
    near = [t for j, t in index["exact"].items() if _one_letter_apart(heard, j)]
    # Two names equally near ("Grox": Groq or Grok) is a guess, and guessing is the model's job.
    if len(near) != 1 or all(_is_real_word(w) for w in words):
        return ""
    return near[0]


def sua(text, tv) -> str:
    """Sửa những từ nghe nhầm thành từ trong bộ từ vựng `tv`. Không có gì để sửa thì trả y nguyên."""
    s = fix_known_mishearings(text)
    prefix, speech = split_ui_context(s)
    if prefix:
        return prefix + sua(speech, tv)
    terms = [t for t in (tv or []) if t and khoa_am(t)]
    if not s or not terms:
        return s
    # The assistant's name by sound, everything else by spelling (see the module notes).
    ds = [(t, khoa_am(t), len(t.split())) for t in terms if t.split()[0].lower() in _ASSISTANT]
    index = _spelling_index(terms)
    toks = list(_TU.finditer(s))
    if not toks:
        return s
    dem = frozenset(bo_dau(x) for x in (_MO_DAU | _KET_GOI | _NGOI_THU_BA))
    verbatim = [(m.start(), m.end()) for m in VERBATIM.finditer(s)]
    # Per syllable, worked out once: its sound key, its plain form, and whether a rule holds it back.
    words = [t.group(0) for t in toks]
    lower = [w.lower() for w in words]
    is_filler = [bo_dau(w) in dem for w in words]
    is_protected = [w in PROTECTED_WORDS for w in lower]
    is_common = [unicodedata.normalize("NFC", w) in COMMON_WORDS for w in lower]
    solo = {}

    def _diem_don(j):
        """Điểm của RIÊNG tiếng thứ j so với tên trợ lý (0 khi dưới ngưỡng gọi tên: không ai cần số đó)."""
        if j not in solo:
            k = khoa_am(words[j])
            solo[j] = (max((similar_from(k, kt, NGUONG_GOI_TEN) for _, kt, _ in ds), default=0.0)
                       if len(k) >= 3 else 0.0)
        return solo[j]

    ra, pos, i, doi = [], 0, 0, False
    while i < len(toks):
        # Xét mọi cách ghép n tiếng từ vị trí i, lấy cách TRÙNG NHẤT (hoà thì cụm ngắn hơn).
        # Duyệt theo thứ tự "n dài trước" rồi lấy khớp đầu tiên là sai: "hey David" ghép hai
        # tiếng trùng 0,91 thắng "David" một tiếng trùng 1,0, và cả "hey" bị nuốt vào tên.
        # A candidate under NGUONG_GOI_TEN can never be taken, so it is not scored at all (similar_from).
        best = None      # (d, n, term)
        for n in range(1, min(MAX_GHEP, len(toks) - i) + 1):
            uv = _ung_vien(toks, i, n, s)
            if uv is None:
                break
            if any(a < toks[i + n - 1].end() and b > toks[i].start() for a, b in verbatim):
                continue
            k = khoa_am(uv)
            if len(k) < 3:
                continue
            span = range(i, i + n)
            if n >= 2:
                # Cụm ghép không được chứa tiếng đệm ("hey", "ơi", "cho"), và không tiếng nào
                # trong cụm tự nó trùng tốt hơn cả cụm: "ơn David" 0,83 thua "David" 1,0.
                if any(is_filler[j] for j in span):
                    continue
            uv_lower = uv.lower()
            uv_joined = _joined(uv)
            # A command or number word, or (in a group) an everyday word: only a group already spelled like the term.
            held = any(is_protected[j] for j in span) or (n >= 2 and any(is_common[j] for j in span))
            found = []         # (d, term), the exact spelling first
            spelled = index["exact"].get(uv_joined, "") if held else _by_spelling(words[i:i + n], index)
            if spelled:
                found.append((1.0, spelled))
            for term, kt, so_tieng in ds:
                if held or n > so_tieng + 1:
                    continue           # không ghép quá số tiếng của từ vựng (+1 cho ca bị tách)
                d = similar_from(k, kt, NGUONG_GOI_TEN)
                if d < NGUONG_GOI_TEN or (d < 1.0 and len(k) < KHOA_MIN_MO):
                    continue
                if d < NGUONG_MOI_NOI and not _ASSISTANT_SHAPE.fullmatch(bo_dau(uv_joined)):
                    continue
                if uv_lower in _ORDINARY_PHRASES:
                    d = min(d, NGUONG_GOI_TEN)
                if n >= 2 and any(_diem_don(j) >= d for j in span):
                    continue
                found.append((d, term))
            for d, term in found:
                if best is None or d > best[0] or (d == best[0] and n > best[1] and uv_joined == _joined(term)):
                    best = (d, n, term, uv)
        if best is None or best[0] < NGUONG_GOI_TEN:
            i += 1
            continue
        d, n, term, uv = best
        if uv.lower() == term.lower():
            i += n                     # đã đúng sẵn: khoá cả cụm, khỏi sửa từng tiếng bên trong
            continue
        if (_ngoi_thu_ba(toks, i, s) or _ten_rieng_hai_chu(toks, i, n, s, term)
                or (d < NGUONG_MOI_NOI and not _o_vi_tri_goi_ten(toks, i, n, s))):
            i += 1
            continue
        dau, cuoi = toks[i].start(), toks[i + n - 1].end()
        ra.append(s[pos:dau])
        ra.append(term)
        pos = cuoi
        doi = True
        i += n
    if not doi:
        return s
    ra.append(s[pos:])
    return "".join(ra)
