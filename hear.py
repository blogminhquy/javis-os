import sys, json, gzip, os, urllib.request
sys.path.insert(0, "ear"); import worker as W
B = "https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models/"
for f in ("silero_vad.onnx", "vi.tzf"): open("/tmp/" + f, "wb").write(gzip.decompress(urllib.request.urlopen(B + f + ".gz").read()))
open("/tmp/t.so", "wb").write(gzip.open("ear/linux-x86_64.so.gz").read())
lib = W.bind("/tmp/t.so"); m = W.load_model(lib, "/tmp/vi.tzf", "/tmp/silero_vad.onnx", 4); hot = open("hot.txt").read().strip()
for l in open(sys.argv[1]):
    r = json.loads(l); audio, _ = W.read_audio(r["path"], "")
    print("ROW " + json.dumps({"e": "tiny", "id": r["id"], "hyp": W.hear(lib, m, audio, "vi", hot)}, ensure_ascii=False), flush=True)
