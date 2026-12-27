"""E5b: the scenarios' recordings again, with other voices talking behind them, at three signal-to-noise ratios.
The speech and the babble are both synthetic. Needs ffmpeg and the live transcription service."""
from common import *
import subprocess, tempfile, time
import numpy as np
from dotenv import load_dotenv
from e5_speech import edits, norm
from lifeline.ai.groq import GroqSpeech, groq_client
from lifeline.line.core import danger_words
load_dotenv(ROOT / ".env"); RATE = 8000
def pcm(f): return np.frombuffer(subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(f), "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"], capture_output=True, check=True).stdout, np.int16).astype(float)
clips = []
for f in sorted((ROOT / "scenarios").glob("*.json")):
    sc = json.loads(f.read_text())
    clips += [(e["payload"]["id"], sc["meta"]["id"], e["payload"]["script"], pcm(ROOT / "scenarios" / e["payload"]["audio"])) for e in sc["events"] if e["payload"].get("script")]
done = OUT / "e5b_noise.json"; rows = json.loads(done.read_text()) if done.exists() else []  # goes on where it stopped
have = {(x["snr"], x["scenario"], x["id"]) for x in rows}; ai = GroqSpeech(groq_client())
for snr in (10, 5, 0):
    for k, (i, s, script, x) in enumerate(clips):
        if (snr, s, i) in have: continue
        r = np.random.default_rng(k); others = r.choice([j for j in range(len(clips)) if j != k], 6, replace=False)
        noise = sum(np.roll(np.resize(clips[j][3], len(x)), int(r.integers(len(x)))) for j in others)
        rms = lambda a: np.sqrt(np.mean(a[np.abs(a) > 1] ** 2)); y = x + noise * rms(x) / rms(noise) / 10 ** (snr / 20)
        y = (y / max(1, np.abs(y).max() / 32000)).astype(np.int16)
        out = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-c:a", "libopus", "-b:a", "16k", "-f", "ogg", "-"], input=y.tobytes(), capture_output=True, check=True).stdout
        t = ai.transcribe(f"{i}.ogg", out); e = edits(norm(script), norm(t.text))
        rows.append(dict(snr=snr, scenario=s, id=i, n=len(norm(script)), err=e[0], sub=e[1], dele=e[2], ins=e[3], script=script, text=t.text, danger_script=danger_words(script), danger_text=danger_words(t.text)))
        save("e5b_noise", rows); time.sleep(3)
    q = [z for z in rows if z["snr"] == snr]; print(snr, len(q), "WER", round(sum(z["err"] for z in q) / sum(z["n"] for z in q), 3), "danger words kept", sum(bool(z["danger_script"]) and bool(z["danger_text"]) for z in q), "of", sum(bool(z["danger_script"]) for z in q), flush=True)
