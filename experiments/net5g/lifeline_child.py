"""Lifeline behind the proxies, with a stand-in for the language model. Usage: python lifeline_child.py <channels>"""
import asyncio, logging, sys
sys.path.insert(0, "/r")
from lifeline.gateway import Config, Gateway
from tests.fakes import KeywordAnswers
async def main(channels):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    gw = Gateway(Config(("172.30.0.40", 5060), ("172.30.0.30", 6060), channels=channels, trust_identity=True, popup_wait=3, api=("0.0.0.0", 8060), api_token="test"), KeywordAnswers())
    await gw.start(); print("ready", flush=True); await asyncio.Event().wait()
asyncio.run(main(int(sys.argv[1])))
