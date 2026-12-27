"""E21: how long two independent SIP telephones, baresip and PJSIP, keep a call that the gateway holds. The single station has no
channel for the given time and then one channel for each call. The gateway runs in its own process with a stand-in for the language model.
Usage: python e21_hold.py <minutes>"""
from common import *
import asyncio, contextlib, subprocess, tempfile, time, urllib.request
sys.path.insert(0, str(ROOT / "scripts"))
import check_phones as C
from tests.fakes import KeywordAnswers
from lifeline.gateway import Config, Gateway
MIN = float(sys.argv[1])
async def main():
    gw = Gateway(Config((C.IP, C.GATEWAY), (C.IP, C.CALLEE), channels=0, api=("127.0.0.1", 0)), KeywordAnswers()); await gw.start()
    seen, inner = [], gw.server.datagram_received; t0 = time.monotonic()
    def tap(data, addr): seen.append((round(time.monotonic() - t0, 2), addr[1], data[:7].decode(errors="replace").split()[0] if data.strip() else "")); inner(data, addr)
    gw.server.datagram_received = tap
    pj = lambda port, *a: subprocess.Popen(["pjsua", "--null-audio", "--no-tcp", f"--local-port={port}", f"--ip-addr={C.IP}", f"--bound-addr={C.IP}", "--no-color", *a], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    procs, bare = [], None
    try:
        with tempfile.TemporaryDirectory() as home:
            callee = pj(C.CALLEE, "--auto-answer=200", "--max-calls=4"); procs.append(callee); await asyncio.sleep(2)
            bare = C.Phone("bare", 1, Path(home)); await bare.start(); bare.call()
            procs.append(pj(6300, f"--id=sip:pj@{C.IP}:6300", f"--outbound=sip:{C.IP}:{C.GATEWAY};lr", f"sip:help@{C.IP}:{C.CALLEE}"))
            waiting = lambda: {gw.line.callers[c.caller].id.split("@")[0]: c.state for c in gw.line.calls.values()}
            for _ in range(60):
                if len(waiting()) == 2: break
                await asyncio.sleep(.25)
            print("held", waiting(), flush=True); marks = []
            while time.monotonic() - t0 < MIN * 60: await asyncio.sleep(10); marks.append((round(time.monotonic() - t0), waiting()))
            before = waiting(); station = next(iter(gw.line.calls.values())).station; gw.set_channels(station, 2); await asyncio.sleep(12)
            up = [leg.state for leg in gw.server.by_id.values()]
            left = next((t for t, s in marks if any(v != "waiting" for v in s.values())), None)
            out = dict(minutes=MIN, before=before, after=waiting(), legs=up, first_not_waiting_s=left, invites=[x for x in seen if x[2] == "INVITE" or x[2] == "INVIT"], cancels=[x for x in seen if x[2].startswith("CANCEL")])
            save("e21_hold", out); print(json.dumps(out), flush=True)
    finally:
        if bare: bare.die()
        for p in procs: p.kill()
        with contextlib.suppress(Exception): await gw.stop()
asyncio.run(main())
