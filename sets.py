"""clips.jsonl: the command sentences in two Edge voices, 120 FLEURS recordings, 120 ViMedCSS recordings (test split)."""
import json, os, subprocess, sys, urllib.request, urllib.parse
which = sys.argv[1]; rows = []
def wav(src, out): subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-ac", "1", "-ar", "16000", out], check=True)
def secs(p): return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]))
if which == "fleurs":
    want = {r["file"]: r for r in map(json.loads, open("fleurs.jsonl"))}
    os.makedirs("/tmp/f", exist_ok=True)
    open("/tmp/names", "w").write("\n".join("vi_vn/audio/test/" + f for f in want))
    subprocess.run("curl -sS https://storage.googleapis.com/xtreme_translations/FLEURS102/vi_vn.tar.gz | tar xz -C /tmp/f -T /tmp/names", shell=True, check=True)
    for f, r in want.items(): p = f"/tmp/{r['id']}.wav"; wav("/tmp/f/vi_vn/audio/test/" + f, p); rows.append(dict(r, path=p, sec=secs(p)))
if which == "med":
    get = lambda u: json.load(urllib.request.urlopen(u, timeout=60))
    for off in range(0, 1200, 100):
        q = get(f"https://datasets-server.huggingface.co/rows?dataset=tensorxt%2FViMedCSS&config=default&split=test&offset={off}&length=10")
        for x in q["rows"]:
            r = x["row"]; i = f"m{x['row_idx']}"; p = f"/tmp/{i}.wav"
            urllib.request.urlretrieve(r["audio"][0]["src"], p + ".src"); wav(p + ".src", p)
            rows.append(dict(id=i, text=r["segment_text"], terms=[t.strip() for t in r["cs_terms_list"].split(",") if t.strip()], path=p, sec=secs(p)))
            print("REF " + json.dumps({k: rows[-1][k] for k in ("id", "text", "terms", "sec")}, ensure_ascii=False))
open("clips.jsonl", "w").write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"); print("clips", len(rows))
