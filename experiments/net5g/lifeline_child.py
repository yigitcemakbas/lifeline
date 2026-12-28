"""Lifeline behind the proxies, with its language model (GROQ_API_KEY from .env). Usage: python lifeline_child.py <channels>"""
import asyncio, json, logging, sys, time
sys.path.insert(0, "/r"); sys.path.append("/deps")  # /deps: the client library of the model, from the virtual environment
from lifeline.gateway import Config, Gateway
from lifeline.line.reading import GroqAnswers
class Recorded(GroqAnswers):
    """Writes what the model said to the log of the container, for the results of the experiment."""
    def read(self, answers):
        t = time.time(); got = super().read(answers)
        print("READ " + json.dumps(dict(seconds=round(time.time() - t, 2), got={answers[i]: [r.life_at_risk, r.injured_or_ill, r.understood] for i, r in got.items()}), ensure_ascii=False), flush=True); return got
async def main(channels):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    gw = Gateway(Config(("172.30.0.40", 5060), ("172.30.0.30", 6060), channels=channels, trust_identity=True, popup_wait=3, api=("0.0.0.0", 8060), api_token="test"), Recorded())
    await gw.start(); print("ready", flush=True); await asyncio.Event().wait()
asyncio.run(main(int(sys.argv[1])))
