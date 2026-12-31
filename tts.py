import asyncio, json, subprocess, sys, edge_tts
VO = {"h": "vi-VN-HoaiMyNeural", "n": "vi-VN-NamMinhNeural"}
rows = [dict(r, id=r["id"] + v, voice=v) for r in json.load(open("sentences.json")) for v in VO]
if len(sys.argv) > 1: rows = rows[:: max(1, len(rows) // int(sys.argv[1]))]
async def one(r, sem):
    async with sem:
        for k in range(5):
            try:
                await edge_tts.Communicate(r["text"], VO[r["voice"]]).save(f'/tmp/{r["id"]}.mp3'); break
            except Exception as e: print("tts", type(e).__name__, flush=True); await asyncio.sleep(2 + 2 * k)
    r["path"] = f'/tmp/{r["id"]}.wav'
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", r["path"][:-3] + "mp3", "-ac", "1", "-ar", "16000", r["path"]], check=True)
    r["sec"] = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", r["path"]]))
async def main():
    sem = asyncio.Semaphore(4); await asyncio.gather(*(one(r, sem) for r in rows))
asyncio.run(main())
open("clips.jsonl", "w").write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"); print("clips", len(rows))
