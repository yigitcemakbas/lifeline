"""E11: thousands of calls held at once by one gateway process, over real UDP sockets on one computer.
One socket plays every telephone; 40% answer the question. Usage: python e11_signalling_scale.py <calls>"""
from common import *
import asyncio, subprocess, time, urllib.request, socket
from collections import Counter
PORT = 26060; N = int(sys.argv[1])
class Phones(asyncio.DatagramProtocol):
    def connection_made(self, t): self.t = t; self.port = t.get_extra_info("sockname")[1]; self.got, self.sent = [], []; t.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
    def out(self, kind, text): d = text.encode(); self.sent.append((time.monotonic(), kind, len(d))); self.t.sendto(d, ("127.0.0.1", PORT))
    def datagram_received(self, d, a):
        m = d.decode(); kind = m.split()[1] if m.startswith("SIP") else m.split()[0]; h = dict(l.split(": ", 1) for l in m.split("\r\n\r\n")[0].split("\r\n")[1:] if ": " in l)
        self.got.append((time.monotonic(), kind + (" " + h["CSeq"].split()[1] if m.startswith("SIP") else ""), len(d)))
        if not m.startswith("SIP"):
            self.out(f"200 {kind}", "\r\n".join(["SIP/2.0 200 OK"] + [f"{k}: {h[k]}" for k in ("Via", "From", "To", "Call-ID", "CSeq")] + ["Content-Length: 0", "", ""]))
            i = int(h["To"].split("sip:u")[1].split("@")[0])
            if kind == "MESSAGE" and i % 5 < 2 and i not in self.told: self.told.add(i); self.message(i, "3 calling home")
    told = set()
    def base(self, method, i, uri, cid, body=""):
        return "\r\n".join([f"{method} {uri} SIP/2.0", f"Via: SIP/2.0/UDP 127.0.0.1:{self.port};branch=z9hG4bK{method}{i};rport", "Max-Forwards: 70", f"From: <sip:u{i}@phones.example>;tag=t{i}", f"To: <{uri}>", f"Call-ID: {cid}", f"CSeq: 1 {method}", f"Contact: <sip:u{i}@127.0.0.1:{self.port}>", f"P-Access-Network-Info: 3GPP-E-UTRAN-FDD; utran-cell-id-3gpp=cell-{i % 100}", *(["Content-Type: text/plain"] if body else []), f"Content-Length: {len(body)}", "", body])
    def invite(self, i): self.out("INVITE", self.base("INVITE", i, "sip:help@home.example", f"c{i}"))
    def message(self, i, words): self.out("MESSAGE", self.base("MESSAGE", i, "sip:lifeline@gateway", f"m{i}", words))
async def main():
    gw = subprocess.Popen([sys.executable, str(HERE / "gateway_child.py"), str(PORT), "26099", "0"], stdout=subprocess.PIPE); gw.stdout.readline()
    def cpu(): p = subprocess.run(["ps", "-o", "cputime=,rss=", "-p", str(gw.pid)], capture_output=True, text=True).stdout.split(); m = p[0].split(":"); return int(m[-2]) * 60 + float(m[-1]), int(p[1]) / 1024
    _, ph = await asyncio.get_running_loop().create_datagram_endpoint(Phones, local_addr=("127.0.0.1", 0))
    c0 = cpu()[0]; t0 = time.monotonic(); rate = 500
    for i in range(N):
        ph.invite(i)
        if i % 10 == 9: await asyncio.sleep(max(0, t0 + (i + 1) / rate - time.monotonic()))
    t1 = time.monotonic(); c1 = cpu()[0]; await asyncio.sleep(max(0, 45 - 0)); t2 = time.monotonic(); c2 = cpu()[0]; lat = []
    for _ in range(40): s = time.monotonic(); await asyncio.to_thread(lambda: urllib.request.urlopen(f"http://127.0.0.1:{PORT + 1}/health").read()); lat.append(time.monotonic() - s); await asyncio.sleep(1)
    s = time.monotonic(); v = await asyncio.to_thread(lambda: json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT + 1}/line"))); view = time.monotonic() - s
    await asyncio.sleep(max(0, t2 + 60 - time.monotonic())); t3 = time.monotonic(); c3, mem = cpu(); gw.kill()
    per = Counter(int(t - t0) for t, *_ in ph.got); steady = [x for x in ph.got + ph.sent if t2 <= x[0] < t3]
    out = dict(calls=N, held=sum(len(x["waiting"]) for x in v["stations"]), ramp_s=t1 - t0, cpu_ramp=(c1 - c0) / (t1 - t0), cpu_steady=(c3 - c2) / (t3 - t2), memory_mb=mem, peak_out_per_s=max(per.values()), steady_per_s=len(steady) / (t3 - t2), steady_bytes_per_s=sum(x[2] for x in steady) / (t3 - t2),
        received=dict(Counter(k for _, k, _ in ph.got)), sent=dict(Counter(k for _, k, _ in ph.sent)), total_bytes=sum(x[2] for x in ph.got + ph.sent), seconds=t3 - t0, view_s=view)
    save(f"e11_{N}", out); print(json.dumps(out), flush=True)
asyncio.run(main())
