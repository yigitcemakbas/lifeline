"""Runs the telephones and obeys one JSON command per line. Started by e25_core.py inside the network of the handsets."""
import sys; sys.path.insert(0, "/r/experiments/net5g")
from handsets import *
async def main():
    ph = {}; loop = asyncio.get_running_loop()
    while l := await loop.run_in_executor(None, sys.stdin.readline):
        c = json.loads(l); k = c["do"]; out = {}
        if k == "start":
            ips = tunnels()
            for i in c["who"]: ph[i] = Phone(i, "172.30.0.21" if i in c.get("elsewhere", ()) else ips[i - 1], i in c.get("answer", ()), i in c.get("elsewhere", ()))
            await asyncio.gather(*(ph[i].start() for i in c["who"])); out = dict(ips=ips)
        elif k == "call": ph[c["who"]].call(c["to"])
        elif k == "text": ph[c["who"]].text(c["words"])
        elif k == "hangup": ph[c["who"]].do("hangup")
        elif k == "stop": [p.die() for p in ph.values()]; ph.clear()
        elif k == "tunnels": out = dict(ips=tunnels())
        elif k == "state":
            try: out = dict(line=line())
            except OSError as e: out = dict(line=None, error=str(e))
            out["phones"] = {i: dict(at=p.at, sip=p.sip, alive=p.p.returncode is None) for i, p in ph.items()}
        print(json.dumps(dict(now=time.time(), **out)), flush=True)
asyncio.run(main())
