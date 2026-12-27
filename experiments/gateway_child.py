"""A gateway in its own process, with a stand-in for the language model. Usage: python gateway_child.py port next_hop_port channels [state]"""
from common import *
import asyncio
from lifeline.gateway import Config, Gateway
from tests.fakes import KeywordAnswers
async def main(port, hop, channels, state=None):
    gw = Gateway(Config(("127.0.0.1", int(port)), ("127.0.0.1", int(hop)), channels=int(channels), api=("127.0.0.1", int(port) + 1), state=Path(state) if state else None), KeywordAnswers())
    await gw.start(); print("ready", flush=True); await asyncio.Event().wait()
asyncio.run(main(*sys.argv[1:]))
