import sys, json
from faster_whisper import WhisperModel
lst, s, n = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]); hot = open("hot.txt").read().strip()
m = WhisperModel("large-v3", device="cpu", compute_type="int8", cpu_threads=4)
for i, l in enumerate(open(lst)):
    if i % n != s: continue
    r = json.loads(l)
    t = " ".join(x.text.strip() for x in m.transcribe(r["path"], language="vi", initial_prompt=hot, beam_size=1)[0])
    print("ROW " + json.dumps({"e": "whisper", "id": r["id"], "hyp": t}, ensure_ascii=False), flush=True)
