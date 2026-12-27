"""E10: the gateway's process is killed while calls wait. A supervisor starts it again with its stored places.
The script plays the operator's proxy: it asks the gateway for a sign of life every second (OPTIONS), and after three
misses sends new calls past it, straight to the server behind. Real UDP sockets, one computer."""
from common import *
import asyncio, signal, tempfile, time, urllib.request
from tests.phones import Network, Phone, head, status
from tests.test_gateway_calls import eventually
PORT = 25060
async def start(net, state):
    p = await asyncio.create_subprocess_exec(sys.executable, str(HERE / "gateway_child.py"), str(PORT), str(net.port), "20", state, stdout=asyncio.subprocess.PIPE); await p.stdout.readline(); return p
def view(): return json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT + 1}/line", timeout=5))["stations"][0]
class Probe(Phone):
    n = 0; up = True; missed = 0; down = back = None
    async def watch(self, clock):
        self.tag = "probe"
        while True:
            Probe.n += 1; self.call_id = f"probe-{Probe.n}"; k = len(self.log)
            self.send(self._request("OPTIONS", "sip:lifeline@gateway", 1, branch=f"z9hG4bKprobe{Probe.n}"), self.gateway); await asyncio.sleep(1)
            if len(self.log) > k:
                if not self.up: self.back = clock()
                self.up, self.missed = True, 0
            else:
                self.missed += 1
                if self.missed == 3 and self.up: self.up = False; self.down = clock()
async def main(delay):
    clock = time.monotonic; net = Network(); await net.open(); state = tempfile.mkdtemp() + "/places.db"; gw = await start(net, state)
    phones = []; import atexit; atexit.register(lambda: gw.returncode is None and gw.kill())
    async def new(i, says, to=("127.0.0.1", PORT)):
        p = Phone(f"p{i}", to, says=says); await p.open(); p.call(); phones.append(p); return p
    for i in range(20): await new(i, None)
    await eventually(lambda: len(net.live) == 20, 10); busy = list(net.live)
    for i in range(20, 220): await new(i, "1 not breathing" if i % 10 == 0 else "3 just calling home" if i % 2 else None); await asyncio.sleep(.005)
    await asyncio.sleep(7); before = await asyncio.to_thread(view)
    probe = Probe("probe", ("127.0.0.1", PORT)); await probe.open(); w = asyncio.create_task(probe.watch(clock)); await asyncio.sleep(2.5)
    t0 = clock(); gw.send_signal(signal.SIGKILL); await gw.wait()
    through = lost = 0; restart = asyncio.create_task(asyncio.sleep(delay)); late = []
    while not restart.done() or not probe.up or clock() - t0 < 4:
        if restart.done() and gw.returncode is not None: gw = await start(net, state); t_up = clock()
        p = await new(1000 + len(late), None, ("127.0.0.1", PORT) if probe.up else (net.host, net.port)); late.append((clock() - t0, probe.up, p)); await asyncio.sleep(.25)
    await asyncio.sleep(1); direct = sum(net.invites.count(p.call_id) for _, up, p in late if not up)
    waiting = phones[20:220]
    for p in waiting: p.call(); await asyncio.sleep(.005)
    await asyncio.sleep(3); after = await asyncio.to_thread(view); extra = len(net.live) - direct
    first = [x["level"] for x in before["waiting"]]; second = [x["level"] for x in after["waiting"]]
    said = lambda v: sum(bool(x["chose"]) for x in v["waiting"])
    out = dict(restart_after=delay, detected=probe.down and probe.down - t0, process_up=t_up - t0, in_service=probe.back and probe.back - t0, calls_during=len(late), sent_past=sum(not up for _, up, _ in late), reached_past=direct,
        waiting_before=len(first), levels_before={l: first.count(l) for l in set(first)}, waiting_after=len(second), levels_after={l: second.count(l) for l in set(second)}, answered_before=said(before), answered_after=said(after),
        in_progress=len([c for c in busy if c in net.live]), channels_counted_after=after["in_use"], calls_running_after=extra)
    w.cancel(); gw.send_signal(signal.SIGKILL); await gw.wait(); [x.close() for x in [*phones, net, probe]]; print(json.dumps(out), flush=True); return out
if __name__ == "__main__": save("e10_failover", [asyncio.run(main(d)) for d in (0.0, 5.0, 15.0)])
