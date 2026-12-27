"""E20: every waiting telephone calls in the same second, and many messages are lost. One gateway process, real UDP sockets on
one computer. Telephones repeat an INVITE as RFC 3261 prescribes (after 0.5, 1, 2, 4, ... seconds, up to 32 s) until any response arrives.
After that, a hundred stations return at once with 30 channels each, and the time until the calls have been forwarded is measured.
Usage: python e20_storm.py <calls> <share of messages lost>"""
from common import *
import asyncio, subprocess, time, urllib.request, socket
N, LOSS, PORT, HOP, CELLS, BACK = int(sys.argv[1]), float(sys.argv[2]), 26160 + 10 * int(float(sys.argv[2]) * 10), 26169 + 10 * int(float(sys.argv[2]) * 10), 100, 30
rnd = random.Random(5); lost = lambda: rnd.random() < LOSS
def head(m): return dict(l.split(": ", 1) for l in m.split("\r\n\r\n")[0].split("\r\n")[1:] if ": " in l)
def ok(m, h): return "\r\n".join(["SIP/2.0 200 OK"] + [f"{k}: {v}" for l in m.split("\r\n\r\n")[0].split("\r\n")[1:] if ": " in l for k, v in [l.split(": ", 1)] if k in ("Via", "From", "To", "Call-ID", "CSeq")] + ["Content-Length: 0", "", ""])
class Phones(asyncio.DatagramProtocol):
    def __init__(self): self.first, self.sent, self.copies, self.asked = {}, {}, 0, set()
    def connection_made(self, t): self.t = t; self.port = t.get_extra_info("sockname")[1]; t.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 6 << 20)
    def out(self, text):
        if not lost(): self.t.sendto(text.encode(), ("127.0.0.1", PORT))
    def datagram_received(self, d, a):
        if lost(): return
        m = d.decode(); h = head(m)
        if m.startswith("SIP"):
            if h["CSeq"].endswith("INVITE"): self.first.setdefault(int(h["Call-ID"][1:]), time.monotonic())
        else:
            self.out(ok(m, h))
            if m.startswith("MESSAGE"): self.asked.add(h["To"])
    def invite(self, i): self.out("\r\n".join([f"INVITE sip:help@home.example SIP/2.0", f"Via: SIP/2.0/UDP 127.0.0.1:{self.port};branch=z9hG4bKi{i};rport", "Max-Forwards: 70", f"From: <sip:u{i}@phones.example>;tag=t{i}", "To: <sip:help@home.example>", f"Call-ID: c{i}", "CSeq: 1 INVITE", f"Contact: <sip:u{i}@127.0.0.1:{self.port}>", f"P-Access-Network-Info: 3GPP-E-UTRAN-FDD; utran-cell-id-3gpp=cell-{i % CELLS}", "Content-Length: 0", "", ""]))
    async def dial(self):
        for i in range(N):
            self.sent[i] = time.monotonic(); self.invite(i)
            if i % 50 == 49: await asyncio.sleep(0)
        gap, at = .5, time.monotonic()
        while len(self.first) < N and gap <= 16:
            await asyncio.sleep(gap); gap *= 2
            for k, i in enumerate([i for i in range(N) if i not in self.first]):
                self.copies += 1; self.invite(i)
                if k % 50 == 49: await asyncio.sleep(0)
class Hop(asyncio.DatagramProtocol):
    def __init__(self): self.got = {}
    def connection_made(self, t): self.t = t; t.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 6 << 20)
    def datagram_received(self, d, a):
        m = d.decode()
        if m.startswith("INVITE"): self.got.setdefault(head(m)["Call-ID"], time.monotonic()); self.t.sendto(ok(m, None).replace("200 OK", "180 Ringing").encode(), a)
def http(path, body=None): return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT + 1}{path}", data=json.dumps(body).encode() if body else None, method="PUT" if body else "GET"))) 
async def main():
    gw = subprocess.Popen([sys.executable, str(HERE / "gateway_child.py"), str(PORT), str(HOP), "0"], stdout=subprocess.PIPE); gw.stdout.readline(); loop = asyncio.get_running_loop()
    try:
        _, ph = await loop.create_datagram_endpoint(Phones, local_addr=("127.0.0.1", 0)); _, hop = await loop.create_datagram_endpoint(Hop, local_addr=("127.0.0.1", HOP))
        t0 = time.monotonic(); dial = asyncio.create_task(ph.dial()); await dial; await asyncio.sleep(3); v = await asyncio.to_thread(http, "/line")
        held = sum(len(s["waiting"]) for s in v["stations"]); w = [ph.first[i] - ph.sent[i] for i in ph.first]
        await asyncio.sleep(max(0, t0 + 20 - time.monotonic())); t1 = time.monotonic()
        def back():
            for c in range(CELLS): http(f"/stations/cell-{c}", {"channels": BACK})
        await asyncio.to_thread(back); t2 = time.monotonic(); want = min(N, CELLS * BACK)
        while len(hop.got) < want and time.monotonic() - t1 < 20: await asyncio.sleep(.02)
        f = sorted(x - t1 for x in hop.got.values())
        out = dict(calls=N, loss=LOSS, dialled_in_s=max(ph.sent.values()) - t0, answered=len(ph.first), held=held, repeats=ph.copies, first_response_s=dict(median=pct(w, .5), p99=pct(w, .99), longest=max(w)), asked=len(ph.asked), returned=want, forwarded=len(f), switch_s=t2 - t1, half_s=pct(f, .5), all_s=f[-1] if f else None)
        save(f"e20_{N}_{LOSS}", out); print(json.dumps(out))
    finally: gw.kill()
asyncio.run(main())
