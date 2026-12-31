"""The product's own rewrite prompt, answered by an open model (gpt-oss-20b, the small sister of Groq's gpt-oss-120b)."""
import json, os, sys, time, urllib.request
sys.path.insert(0, "repo/server"); os.environ.setdefault("JAVIS_STATE_DIR", "/tmp/js")
import transcript_fix as T, nghe_sua
T0 = time.time(); terms = T._terms({}); V = nghe_sua.fix_vocabulary({}); s, n = int(sys.argv[1]), int(sys.argv[2])
for i, r in enumerate(json.load(open("llm/items.json"))):
    if i % n != s: continue
    if time.time() - T0 > 2640: break
    heard = nghe_sua.sua(r["heard"], V); other = T.other_hearing(heard, r.get("other") or "")
    prompt = T.build_rewrite_prompt(heard, terms, r.get("ctx") or [], other)
    body = T.quick_api_body("groq", "openai/gpt-oss-20b", T.REWRITE_SYSTEM, prompt, max(heard, other, key=len))
    body["chat_template_kwargs"] = {"reasoning_effort": "low"}; body["cache_prompt"] = True
    t = time.time()
    try:
        q = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", json.dumps(body).encode(), {"content-type": "application/json"})
        d = json.load(urllib.request.urlopen(q, timeout=600)); out = T.clean_rewrite(d["choices"][0]["message"].get("content") or ""); u = d["usage"]
    except Exception as e: out, u = None, {"err": repr(e)[:200]}
    print("LLM " + json.dumps({"id": r["id"], "c": r["c"], "out": out, "s": round(time.time() - t, 1), "tok": [u.get("prompt_tokens"), u.get("completion_tokens")], "err": u.get("err")}, ensure_ascii=False), flush=True)
# 2
# 3
