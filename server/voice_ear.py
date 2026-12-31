"""Tai nghe lại (ear): một model đa ngôn ngữ nghe lại ÂM THANH rồi mới chốt chữ vào bong bóng.

Vì sao có (0.65.15, docs/dev/2026-10-voice-call-spec.md mục 2 và phụ lục A4): Chrome Web Speech chỉ nghe được một
ngôn ngữ (vi-VN), nên câu Việt pha tiếng Anh hỏng nặng. Đo trên 20 câu pha (tools/stt_bench),
Chrome sai 41% số từ, "Mở dashboard Facebook ads" thành "Mở double Facebook add". Sửa chữ sau
khi Chrome nghe không cứu được câu đã mất hẳn thông tin ("John Smith về deadline" thành "Dung
biết về nick liên quân"), nên phải để một model nghe chính âm thanh.

Module này lo hai việc:
  - CHỌN tai cho lượt nói (`select_ear`, `order`), từ khoá `voice.ear` = auto | chatgpt | groq | openai | off
    (auto also reaches the Gemini ear, 2026-11-22).
  - Chạy tai dạng TẢI LÊN (`transcribe_upload`): trình duyệt ghi âm, hết câu gửi file lên /stt.

Ba lớp rào cho chữ của tai, giống nhau với mọi tai:
  - `stt.loc_ao_giac`: Whisper bịa câu outro YouTube khi gặp im lặng hay tiếng ồn.
  - `stt.khop_ban_nhap`: chữ tai lệch hẳn bản nháp của trình duyệt thì giữ bản nháp. Rào này
    bắt kiểu lỗi model nghe âm thanh trả về nguyên một câu không liên quan.
  - `nghe_sua.sua`: sửa tên trợ lý nghe nhầm ("David" thành "Javis").
"""
from __future__ import annotations

import sys
import time

import nghe_sua
import stt

# Giá trị hợp lệ của `voice.ear`. "auto" là mặc định: chủ dự án chốt 01/10/2026 "tự chọn, bật
# sẵn", vì máy suy ra được tai nào dùng được thì không bắt người dùng phải chọn.
CHOICES = ("auto", "chatgpt", "groq", "openai", "off")
DEFAULT = "auto"

# Các tai Javis biết chạy. `kind`:
#   upload - trình duyệt ghi âm cả câu, hết câu mới gửi lên /stt.
# `key_field`: the API key on the Models page this ear needs. `plan`: the signed-in plan it runs on instead.
# `on_device`: runs on this machine once the owner installed it (tiny_ear), with neither.
EARS = {
    # 2026-12-31: the offline ear. Fast enough to go first (about 15 times faster than speech on one core), no key, no
    # quota, and no network between the browser and the words.
    "tinyasr": {"label": "tinyasr", "kind": "upload", "on_device": True},
    # 2026-11-08: the ChatGPT plan's own dictation ear (stt.chatgpt_nghe), on the login Javis already holds. No key.
    "chatgpt": {"label": "ChatGPT plan", "kind": "upload", "plan": "openai-oauth"},
    "groq": {"label": "Groq Whisper", "kind": "upload", "key_field": "groq_api_key"},
    # 0.231.0: a machine with an OpenAI key but no Groq key used to have no ear at all, so a Vietnamese sentence with
    # English words in it stayed as Chrome heard it ("Claude Code" -> "lót code"). gpt-4o-transcribe keeps both.
    # The model is OpenAI's newest transcribe model (stt_models), so the label names no version.
    "openai": {"label": "OpenAI transcribe", "kind": "upload", "key_field": "openai_api_key"},
    # 2026-11-22: a Gemini key hears the dashboard mic too (voice messages already used it, stt.listen_any), so a
    # Gemini brain dictates with its own model and a phone with only that key records instead of relying on the
    # browser's recognizer. Not one of CHOICES: auto picks it, the settings list stays as it was.
    "gemini": {"label": "Gemini", "kind": "upload", "key_field": "gemini_api_key"},
}

# Thứ tự khi `auto` mà bộ não chính không có tai cùng hãng. Xếp theo bộ đo tools/stt_bench:
# có số mới thì sửa ở đây.
# Groq stays first: it is the ear tools/stt_bench measured. The ChatGPT plan comes next (2026-11-08): it costs the
# owner nothing beyond the plan they pay for, so it goes before the OpenAI key, which bills every minute.
# Gemini last: an LLM asked to write down the audio, slower than a transcription endpoint (2026-11-22).
RANKING = ("groq", "chatgpt", "openai", "gemini")

# Provider của bộ não chính (main._effective_main) -> tai cùng hãng. Owner, 2026-11-08: "no setting, the ear follows
# the main model in use: on ChatGPT use the ChatGPT plan's ear, and the same for the others". Claude, Antigravity and
# Grok have no ear Javis can reach on their plans (Claude's voice needs the login token Javis never reads, `agy` keeps
# its session in the OS keyring, xAI bills speech-to-text as an API apart from SuperGrok), so those brains get the
# best ear the machine has and stay the brain.
BRAIN_EAR = {
    "openai-oauth": "chatgpt",
    "groq": "groq",
    "openai": "openai",
    "gemini": "gemini",
}

# Installing the on-device ear is the choice to use it (its card says so), and the newest one: no page sets `voice.ear` any
# more. So once installed it goes before every other ear, a saved `voice.ear` and the main brain's own vendor included; only
# "off" is stronger. Removing it on the same card brings the order below back.
ON_DEVICE = "tinyasr"
# Seconds the on-device ear may take, both tries together: (with a plan or key behind it, alone). The page stops waiting for
# a dictation after 45 s (STT_WAIT_MS in dictate.js) and for a sentence of a voice call after 8 s (_taiNghe in voice.js), so
# a slow machine still leaves the next ear time to hear it.
DICTATION_LIMIT = (25.0, 40.0)
CALL_LIMIT = (4.0, 7.0)

# Mã lý do, trang Cài đặt dịch qua khoá i18n `settings.ear_reason_<mã>`.
REASON_OFF = "off"
REASON_CHOSEN = "chosen"
REASON_CHOSEN_UNAVAILABLE = "chosen_unavailable"
REASON_SAME_VENDOR = "same_vendor"
REASON_BEST = "best"
REASON_ON_DEVICE = "on_device"
REASON_NONE = "none"


def setting(cfg: dict) -> str:
    """Lựa chọn hiệu lực của người dùng: auto | chatgpt | groq | openai | off.

    Khoá cũ `voice.stt_provider` (trước 0.65.15): "groq" là người dùng đã CHỌN thật nên vẫn tôn
    trọng; "browser" bị bỏ qua vì nút Lưu của trang Cài đặt luôn gửi kèm mặc định đó, nó không
    phải một lựa chọn.
    """
    v = (cfg or {}).get("voice") or {}
    ear = v.get("ear")
    if ear in CHOICES:
        return ear
    if v.get("stt_provider") == "groq":
        return "groq"
    return DEFAULT


def _plan_paused(provider: str) -> bool:
    try:
        import plan_ban
        return plan_ban.paused(provider)
    except Exception:   # noqa: BLE001 - an unreadable mark only means the ear is tried and refused
        return False


def _on_device_ready(cfg: dict) -> bool:
    try:
        import tiny_ear
        return tiny_ear.installed(cfg)
    except Exception:   # noqa: BLE001 - an unreadable install is one ear less, never a dead mic
        return False


def availability(cfg: dict) -> dict:
    """{tên tai: True/False}: tai nào chạy được NGAY bây giờ với cấu hình này."""
    m = (cfg or {}).get("model") or {}
    out = {}
    for name, ear in EARS.items():
        key_field = ear.get("key_field")
        if ear.get("on_device"):
            out[name] = _on_device_ready(cfg)
        elif ear.get("plan") == "openai-oauth":
            o = m.get("openai_oauth") or {}
            # Paused after a lock (plan_ban): every upload would be refused here, so the mic must not count on it.
            out[name] = bool(o.get("access_token") or o.get("refresh_token")) and not _plan_paused(ear["plan"])
        else:
            out[name] = bool(m.get(key_field)) if key_field else True
    return out


def order(cfg: dict, brain_provider: str = "", choice: str = "") -> list:
    """Every ear that can run now, best first: what one sentence tries, one after another, until an ear hears it.

    The on-device ear when installed. Then, on auto, the main brain's own vendor (BRAIN_EAR) and RANKING; a chosen ear
    goes before those, which stay behind it, so a vendor that is down still does not cost the sentence. off: none. `choice`
    overrides the setting (voice messages pass "auto": `voice.ear` = off silences the dashboard mic's re-listen, not
    Telegram or Zalo)."""
    choice = choice if choice in CHOICES else setting(cfg)
    if choice == "off":
        return []
    avail = availability(cfg)
    first = [ON_DEVICE, choice if choice != "auto" else BRAIN_EAR.get(brain_provider or "", "")]
    out = []
    for name in first + list(RANKING):
        if name and avail.get(name) and name not in out:
            out.append(name)
    return out


def select_ear(cfg: dict, brain_provider: str = "") -> dict:
    """Chọn tai cho lượt nói. Trả:

        {"provider": "tinyasr" | "chatgpt" | "groq" | "openai" | "", "kind": "upload" | "", "label": "...",
         "setting": "auto|...|off", "reason": "<mã lý do>", "fallbacks": [tai dự phòng]}

    provider rỗng nghĩa là không có tai: dùng chữ của trình duyệt như trước.
    """
    choice = setting(cfg)
    ears = order(cfg, brain_provider)

    def none(reason):
        return {"provider": "", "kind": "", "label": "", "setting": choice, "reason": reason, "fallbacks": []}

    if choice == "off":
        return none(REASON_OFF)
    if choice != "auto" and (not ears or ears[0] not in (choice, ON_DEVICE)):
        return none(REASON_CHOSEN_UNAVAILABLE)
    if not ears:
        return none(REASON_NONE)
    name = ears[0]
    if name == ON_DEVICE:
        reason = REASON_ON_DEVICE
    elif choice != "auto":
        reason = REASON_CHOSEN
    elif name == BRAIN_EAR.get(brain_provider or ""):
        reason = REASON_SAME_VENDOR
    else:
        reason = REASON_BEST
    ear = EARS.get(name) or {}
    return {"provider": name, "kind": ear.get("kind", ""), "label": ear.get("label", ""),
            "setting": choice, "reason": reason, "fallbacks": ears[1:]}


async def chatgpt_creds() -> dict:
    """{"access_token", "account_id"} of the ChatGPT plan, refreshed when it has expired; {} when not connected.

    `openai_oauth.valid_creds` may refresh over the network with a blocking call, so it runs in a thread."""
    import asyncio
    try:
        import ai_accounts   # 2026-12-22: a person's call hears with that person's own ChatGPT account, or none
        return (await asyncio.to_thread(ai_accounts.chatgpt_creds)) or {}
    except Exception:   # noqa: BLE001 - a broken login is one ear less, never a lost sentence
        return {}


def _mcp_labels() -> list:
    """Tên các kết nối MCP đang có ("Pancake POS", "Gmail"...): người dùng hay gọi tên chúng. Not those made for one
    brain (mcp_store.brains_of): nothing here says which brain is being spoken to, and the other brains do not know them."""
    try:
        import mcp_store
        return [str(c.get("label") or "").strip() for c in mcp_store.list_connections()
                if str(c.get("label") or "").strip() and "brains" not in c]
    except Exception:
        return []


def vocab(cfg: dict) -> list:
    """Bộ từ mồi cho tai: tên trợ lý + từ người dùng khai (`nghe_sua.vocabulary`) + tên các kết nối
    MCP. Chỉ dùng làm MỒI cho model nghe, KHÔNG đưa vào lớp sửa mờ `nghe_sua.sua` (sửa mờ với
    nhiều tên dễ đổi nhầm một từ tiếng Việt)."""
    # The assistant's name and the owner's words go LAST: Whisper keeps only the end of its prompt, and a machine with
    # thirty connections used to push "Javis" out of it (2026-11-06).
    own = list(nghe_sua.vocabulary(cfg))
    seen = {t.lower() for t in own}
    labels = []
    for label in _mcp_labels():
        if label.lower() not in seen:
            seen.add(label.lower())
            labels.append(label)
    room = max(0, nghe_sua.MAX_VOCABULARY - len(own))
    return labels[:room] + own[:nghe_sua.MAX_VOCABULARY]


def whisper_lang(lang: str):
    """Mã ngôn ngữ của trình duyệt -> gợi ý cho Whisper (xem ba giá trị trong stt.groq_nghe).

    "auto" (ô Ngôn ngữ nghe = Đa ngôn ngữ) -> "" để Whisper tự dò; "vi-VN" -> "vi"; rỗng -> None.
    """
    lang = (lang or "").strip()
    if lang.lower() == "auto":
        return ""
    return lang.split("-")[0].strip() or None


# A sentence the ear heard much shorter than the browser did is a sign the ear dropped part of it (#2195: the ChatGPT
# plan wrote 2 words where the browser had 9). It is asked once more before the next ear or the draft takes over.
SHORT_MIN_DRAFT_WORDS = 6
# 2026-12-27: half the words is a coarse test, a long sentence can lose its whole middle and pass it. So a hole counts
# too: this many words of the draft in a row with nothing like as many in their place.
HOLE_WORDS = 5
# On a phone with an ear there is no draft to compare with. Vietnamese is spoken at three to four syllables a second,
# so well under one a second over a recording of some length is a hole, or somebody thinking: one more try either way.
NO_DRAFT_MIN_SECONDS = 8.0
NO_DRAFT_WORDS_PER_SECOND = 0.6


def seconds_of(value) -> float:
    """The length of a recording as the page reported it. 0 (not known) for anything odd."""
    try:
        seconds = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return seconds if 0 < seconds < 3600 else 0.0


def _has_hole(draft: str, text: str) -> bool:
    """A run of the draft's words is missing from what the ear wrote."""
    import difflib
    a, b = stt.compare_words(draft), stt.compare_words(text)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("delete", "replace") and (i2 - i1) - (j2 - j1) >= HOLE_WORDS and (j2 - j1) * 2 < i2 - i1:
            return True
    return False


def _missed(draft: str, res: dict, text: str, seconds: float = 0.0) -> bool:
    """The ear lost speech the browser heard: a draft of at least SHORT_MIN_DRAFT_WORDS words, and the ear heard
    nothing, under half as many words, or left a hole. With no draft: far too few words for `seconds` of recording."""
    n = len(str(draft or "").split())
    heard = len(str(text or "").split())
    if not n:
        return ((res.get("ok") or res.get("ly_do") == "khong_nghe_ro") and seconds >= NO_DRAFT_MIN_SECONDS
                and heard < seconds * NO_DRAFT_WORDS_PER_SECOND)
    if n < SHORT_MIN_DRAFT_WORDS:
        return False
    if not res.get("ok"):
        return res.get("ly_do") == "khong_nghe_ro"
    return heard * 2 < n or _has_hole(draft, text)


def _wrong_language(draft: str, text: str) -> bool:
    """The browser heard Vietnamese and the ear wrote something with no Vietnamese in it: it guessed the language of a
    mixed sentence from its English words, or translated it. The browser writes Vietnamese or English only, so accents on
    a good part of the draft mean Vietnamese, also in a sentence with no letter that only Vietnamese has."""
    import transcript_fix
    return (len(str(draft or "").split()) >= 4 and transcript_fix.not_vietnamese(text)
            and transcript_fix._share(draft, transcript_fix._VI_ANY) >= 0.4)


def offline_ear(cfg: dict, hotwords: str = ""):
    """The last ear of a voice message or a customer's video, as `stt.listen_any(local=)` wants it: the light on-device ear,
    then the offline Whisper, whichever the owner installed. None when neither is there."""
    import local_stt
    import tiny_ear
    light, whisper = _on_device_ready(cfg), local_stt.installed()
    if not light:
        return local_stt.transcribe if whisper else None

    async def hear(data, file_name, lang=None):
        # No language is passed on: `lang` here is the interface language, not what the customer speaks.
        res = await tiny_ear.transcribe(data, file_name, "", hotwords, cfg)
        return res if res.get("ok") or not whisper else await local_stt.transcribe(data, file_name, lang)
    return hear


def _local_ear():
    """The offline Whisper as the last ear of the chain when the owner installed it (voice messages do the same)."""
    try:
        import local_stt
        return ["local"] if local_stt.installed() else []
    except Exception:   # noqa: BLE001 - no offline ear is the usual case
        return []


async def transcribe_upload(cfg: dict, data: bytes, filename: str = "voice.webm", lang: str = "",
                            draft: str = "", provider: str = "groq", fallbacks=(), seconds: float = 0.0) -> dict:
    """Chạy tai dạng tải lên cho một câu đã ghi âm. Trả cùng khuôn với route /stt:

        {"ok": True, "text": "...", "model": "..."}
        {"ok": False, "text": "", "ly_do": "...", "model": "..."}

    ok=False thì trình duyệt giữ chữ của Web Speech, không mất lượt. Khi lý do là `lech_ban_nhap` thì có thêm `other`:
    chữ tai nghe được, để bước viết lại câu đọc cả hai bản (transcript_fix.rewrite_transcript, 2026-12-27).
    `seconds`: độ dài bản ghi, để nhận ra câu bị nghe hụt khi không có bản nháp.

    `fallbacks` (select_ear): the ears tried next, in order, then the offline Whisper when installed and there is no
    draft. An ear goes to the
    next one when it fails in a way another ear may fix (no login, the vendor down, a refused file), and since #2195
    also when its text disagrees with the browser's draft, or it heard nothing while the draft has words. An ear whose
    text is much shorter than the draft is asked once more first. Silence with no draft stays silence, except from the
    on-device ear, whose "nothing heard" a plan or key checks once more.
    """
    tv = nghe_sua.fix_vocabulary(cfg)
    hotwords = nghe_sua.goi_y_whisper(vocab(cfg))
    draft = str(draft or "").strip()
    fname, wlang = filename or "voice.webm", whisper_lang(lang)
    names = [provider] + [f for f in (fallbacks or ()) if f != provider]
    if not draft:
        # The offline Whisper can run for minutes under one global lock, long after the browser stops waiting (45 s)
        # and would have kept its draft anyway. So it only steps in when there is no draft to fall back on: the
        # browser's recognizer died (#2195) and only the recording holds the sentence.
        names += [f for f in _local_ear() if f not in names]
    # The ears that listen somewhere else: fast whatever this machine is, so they are worth leaving time for.
    vendors = [n for n in names if n not in (ON_DEVICE, "local")]
    res, retried, rejected = {}, False, []

    began = time.monotonic()

    async def hear(name, blob, blob_name, wanted_lang):
        # One budget for both tries of the on-device ear, which is always the first of `names`. Only a dictation says how
        # long it is (`seconds`), a sentence of a voice call does not.
        left = (DICTATION_LIMIT if seconds else CALL_LIMIT)[0 if vendors else 1] - (time.monotonic() - began)
        return await _hear(cfg, name, blob, blob_name, wanted_lang, hotwords, max(1.0, left))

    async def again(name, wanted_lang, why, got):
        """The one second try of a sentence, on a cleaned-up copy of the recording."""
        copy = await stt._as_mp3(data, fname, clean=True)
        r = await hear(name, copy or data, "voice.mp3" if copy else fname, wanted_lang)
        t = nghe_sua.sua(r.get("text", ""), tv) if r.get("ok") else ""
        print(f"[stt] tai {name} {why} ({len(got.split())}/{len(draft.split())}tu, {seconds:.0f}s), nghe lai: "
              f"{len(t.split())}tu", file=sys.stderr)
        return r, t

    for name in names:
        res = await hear(name, data, fname, wlang)
        text = nghe_sua.sua(res.get("text", ""), tv) if res.get("ok") else ""
        if not retried and _missed(draft, res, text, seconds):
            retried = name != ON_DEVICE or not vendors      # quick and free, so the vendor behind it keeps its own try
            res2, text2 = await again(name, wlang, "hut cau", text)
            # Nothing heard and no draft: the louder copy of a silence makes an ear write a closing line of its own.
            invented = not draft and not text and stt.like_an_outro(text2)
            if res2.get("ok") and len(text2.split()) > len(text.split()) and not invented:
                res, text = res2, text2
        if not res.get("ok"):
            # The on-device ear is a small model behind its own speech detector: with a plan or key behind it, its "nothing
            # heard" is not the last word. The offline Whisper is not asked, it would write something for a silence.
            if res.get("ly_do") in stt._TRY_NEXT or (name == ON_DEVICE and vendors) or _missed(draft, res, text):
                print(f"[stt] tai {name} hỏng ({res.get('ly_do')}), thử tai kế tiếp", file=sys.stderr)
                continue
            break
        # Log chỉ ghi SỐ ĐO (độ dài, độ giống), không ghi lời người dùng.
        if draft:
            ok, word_sim, sound_sim = stt.khop_ban_nhap(draft, text)
            if not ok and not retried and not wlang and _wrong_language(draft, text):
                retried = name != ON_DEVICE or not vendors
                res2, text2 = await again(name, "vi", "sai tieng", text)
                if res2.get("ok") and stt.khop_ban_nhap(draft, text2)[0]:
                    res, text, ok = res2, text2, True
            # Two ears that wrote the same sentence outvote the browser, which heard it in one language only.
            if not ok and len(text.split()) >= 4 and stt.loc_ao_giac(text) == text and not stt.like_an_outro(text):
                ok = any(stt.khop_ban_nhap(r, text)[1] >= 0.7 for r in rejected)
            print(f"[stt] tai={name} audio={len(data) // 1024}KB nhap={len(draft.split())}tu tai={len(text.split())}tu "
                  f"giong_tu={word_sim} giong_am={sound_sim} -> {'tai' if ok else 'GIU NHAP'}", file=sys.stderr)
            if not ok:
                rejected.append(text)
                continue
        return {"ok": True, "text": text, "ly_do": "", "model": res.get("model", "")}
    if rejected:
        return {"ok": False, "text": "", "ly_do": "lech_ban_nhap", "model": res.get("model", ""), "other": rejected[0]}
    return {"ok": False, "text": res.get("text", ""), "ly_do": res.get("ly_do", ""), "model": res.get("model", "")}


async def _hear(cfg: dict, name: str, data: bytes, filename: str, lang, hotwords: str, limit: float = 0.0) -> dict:
    """One ear, one try. Same contract as `stt.groq_nghe`. `limit`: seconds the on-device ear may take."""
    if name == "local":
        import local_stt
        return await local_stt.transcribe(data, filename, lang)
    if name == ON_DEVICE:
        import tiny_ear
        return await tiny_ear.transcribe(data, filename, lang, hotwords, cfg, limit=limit)
    m = (cfg or {}).get("model") or {}
    v = (cfg or {}).get("voice") or {}
    if name == "chatgpt":
        creds = await chatgpt_creds()
        return await stt.chatgpt_nghe(data, filename, creds.get("access_token") or "", creds.get("account_id") or "",
                                      lang, hotwords=hotwords)
    if name == "openai":
        return await stt.openai_nghe(data, filename, m.get("openai_api_key", ""), "", lang, hotwords=hotwords)
    if name == "gemini":
        return await stt.gemini_nghe(data, filename, m.get("gemini_api_key", ""), "", lang, hotwords=hotwords)
    return await stt.groq_nghe(data, filename, m.get("groq_api_key", ""), v.get("stt_model") or "", lang,
                               hotwords=hotwords)
