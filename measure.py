import asyncio, json, os, subprocess, sys, time, tempfile
from pathlib import Path
os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, "server")
import nghe_sua, stt_gate
which, shard = sys.argv[1], int(sys.argv[2])
hot = nghe_sua.goi_y_whisper(nghe_sua.vocabulary({}))
rows = [dict(r, voice=v) for v in ("vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural") for r in json.load(open("measure.json"))]
if which != "tiny": rows = [r for i, r in enumerate(rows) if i % 6 == shard]
async def make():
    for i, r in enumerate(rows):
        for _ in range(4):
            try:
                data = await stt_gate._tts(r["text"], r["voice"]); break
            except Exception as e: print("tts", e); time.sleep(3)
        r["path"] = Path(f"/tmp/c{i}.mp3"); r["path"].write_bytes(data)
asyncio.run(make())
def show(name, hear):
    t = time.time()
    for r in rows: r["hyp"] = hear(r["path"])
    took = time.time() - t
    for v in sorted({r["voice"] for r in rows}):
        q = [dict(r, ref=r["text"]) for r in rows if r["voice"] == v]
        print("SCORE", name, v, json.dumps(stt_gate.score(q)), f"{took/len(rows):.1f}s")
    for r in rows: print("ROW", json.dumps({"m": name, "v": r["voice"][6:9], "ref": r["text"], "terms": r["terms"], "hyp": r["hyp"]}, ensure_ascii=False))
if which == "tiny":
    import tiny_ear as te
    run = lambda argv: te._last_json(subprocess.run(argv, env=te._env(), cwd=str(te.ROOT), stdout=subprocess.PIPE).stdout.decode())
    print(run(te.install_command()[0]))
    show("tiny+list", lambda p: run(te.hear_command({}, "vi", 3, hot, p)).get("text"))
    show("tiny", lambda p: run(te.hear_command({}, "vi", 3, "", p)).get("text"))
else:
    from faster_whisper import WhisperModel
    m = WhisperModel(which, device="cpu", compute_type="int8", cpu_threads=4)
    show(which + "+list", lambda p: " ".join(s.text for s in m.transcribe(str(p), language="vi", initial_prompt=hot)[0]).strip())
