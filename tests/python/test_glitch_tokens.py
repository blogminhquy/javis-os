"""Junk "glitch tokens" (Chinese gambling and porn spam) never reach a customer (2026-11-30).

    python tests/run.py glitch_tokens     (no network, no model)

A Zalo group bot answered a member with "Dạ chị 彩神争霸电脑版". That string is the name of a Chinese gambling app and one
single token (150771) of the GPT-4o tokenizer, o200k_base; models of that family emit such tokens at random, mostly at the
end of a very short answer. See server/glitch_tokens.py.

Covered here:
  1. the list itself: every token holds a root, ordinary Chinese words are not in it;
  2. `glitch_tokens.strip`: the incident answer, spacing and punctuation close up, ordinary Chinese and code stay;
  3. `channel_context.strip_control_blocks`, the gate before every channel and the stored conversation, removes it;
  4. the bot's own turn (`main._bot_doc_stream`): the junk is gone from the answer and so from the bot's history, and an
     answer made only of junk is the turn's error, never an empty message.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-glitch-tokens-"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import channel_context  # noqa: E402
import glitch_tokens  # noqa: E402

_fails = []

# Exactly what the bot posted in the group.
INCIDENT = "@Nhung Rose BNI Dạ chị 彩神争霸电脑版"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        _fails.append(name)


# ============================================================
# 1. The list
# ============================================================
def _the_list():
    g = glitch_tokens
    check("the incident token is on the list", "彩神争霸电脑版" in g.TOKENS)
    no_root = [t for t in g.TOKENS if not any(r.lower() in t.lower() for r in g.ROOTS)]
    check("every token holds a root (the list was generated from the roots)", not no_root, str(no_root[:5]))
    check("no duplicate root", len(set(g.ROOTS)) == len(g.ROOTS))
    check("no duplicate token", len(set(g.TOKENS)) == len(g.TOKENS))
    # Words a real Chinese customer may write: they sit near spam in the tokenizer but are not junk.
    ordinary = ("彩票", "中文字幕", "在线观看", "国产精品", "电脑版", "娱乐平台", "一区二区", "只有精品", "青青草",
                "王中王", "北京市", "双色球", "体育彩票")
    on = [w for w in ordinary if w in g.ROOTS or w in g.TOKENS]
    check("ordinary Chinese words are not on the list", not on, str(on))
    check("no token or root is blank or holds a space", all(t and " " not in t for t in g.ROOTS + g.TOKENS))


# ============================================================
# 2. strip
# ============================================================
def _strip():
    s = glitch_tokens.strip
    check("CANARY: the incident answer loses the gambling app's name", s(INCIDENT) == "@Nhung Rose BNI Dạ chị",
          repr(s(INCIDENT)))
    check("found() names what was removed", glitch_tokens.found(INCIDENT) == ["彩神争霸电脑版"],
          str(glitch_tokens.found(INCIDENT)))
    check("before a full stop no space is left", s("Dạ chị 彩神争霸电脑版.") == "Dạ chị.", repr(s("Dạ chị 彩神争霸电脑版.")))
    check("mid-sentence the words close up with one space",
          s("Dạ em gửi chị 天天中彩票 bảng giá ạ") == "Dạ em gửi chị bảng giá ạ")
    check("several junk tokens in a row go together", s("Dạ 彩神争霸 大发快三 vâng") == "Dạ vâng", repr(s("Dạ 彩神争霸 大发快三 vâng")))
    check("a junk token glued to the text goes too", s("Dạ chị彩神争霸电脑版") == "Dạ chị")
    check("a token with a Latin part goes whatever the case", s("ok 彩神争霸APP") == "ok", repr(s("ok 彩神争霸APP")))
    check("an answer of junk only becomes empty", s(" 彩神争霸电脑版 ") == "")
    check("a spam-blog footer goes", s("Cảm ơn chị 给主人留下些什么吧") == "Cảm ơn chị")
    check("a porn token goes", s("Dạ vâng 一本道高清无码") == "Dạ vâng")
    clean = "Dạ shop còn size M ạ, chị nhắn mã đơn giúp em nhé."
    check("an ordinary answer is returned as is (same object)", s(clean) is clean)
    zh = "您好，我想买彩票，也想在线观看电视剧，国产精品质量很好。"
    check("ordinary Chinese stays word for word", s(zh) == zh, repr(s(zh)))
    code = "```python\n    x  =  1\n```\nDạ 彩神争霸\nxong"
    check("code indentation and spacing elsewhere are untouched",
          s(code) == "```python\n    x  =  1\n```\nDạ\nxong", repr(s(code)))
    check("empty and None pass through", s("") == "" and s(None) is None)


# ============================================================
# 3. The gate before every channel
# ============================================================
def _gate():
    f = channel_context.strip_control_blocks
    check("strip_control_blocks removes the junk", f(INCIDENT) == "@Nhung Rose BNI Dạ chị", repr(f(INCIDENT)))
    both = 'Dạ chị 彩神争霸电脑版\n\n<!-- JAVIS_LESSON: x -->'
    check("control blocks and junk go in one pass", f(both) == "Dạ chị", repr(f(both)))


# ============================================================
# 4. The bot's own turn
# ============================================================
def _bot_stream():
    import main

    async def stream(parts):
        yield {"type": "meta", "model": "gpt-5.5"}
        for p in parts:
            yield {"type": "text", "content": p}

    async def progress(_s):
        pass

    async def run(*parts):
        return await main._bot_doc_stream(stream(parts), progress=progress, runtime_trace=None, prov="openai-oauth",
                                          api_model="gpt-5.5")

    out, loi = asyncio.run(run("@Nhung Rose BNI Dạ chị ", "彩神争霸电脑版"))
    check("CANARY: the bot's answer (and so its history) has no junk", out == "@Nhung Rose BNI Dạ chị" and not loi,
          repr((out, loi)))
    out, loi = asyncio.run(run("彩神争霸电脑版"))
    check("an answer of junk only is no answer", out == "", repr(out))
    check("and the turn's error names the model and the junk",
          bool(loi) and "gpt-5.5" in loi[0] and "彩神争霸电脑版" in loi[0], str(loi))
    out, loi = asyncio.run(run("Dạ còn hàng ạ."))
    check("an ordinary answer stays the answer", out == "Dạ còn hàng ạ." and not loi, repr((out, loi)))

    # The history keeps what `_bot_ket` is given: the cleaned answer.
    history = [{"role": "user", "content": "@Kim Uk Duyệt"}]
    ket = main._bot_ket(asyncio.run(run("Dạ chị ", "彩神争霸电脑版"))[0], history)
    check("the bot's history keeps the cleaned answer", history[-1]["content"] == "Dạ chị", str(history[-1]))
    check("the message sent is clean", ket["text"] == "Dạ chị", str(ket))


def main_test():
    _the_list()
    _strip()
    _gate()
    _bot_stream()


def test_glitch_tokens():
    main_test()
    assert not _fails, _fails


if __name__ == "__main__":
    main_test()
    print(("\nFAILED: " + ", ".join(_fails)) if _fails else "\nAll passed")
    sys.exit(1 if _fails else 0)
