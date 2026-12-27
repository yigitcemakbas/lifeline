"""baresip telephones on the simulated handsets, driven through their control ports. Runs in the network of the handset stack."""
import asyncio, json, re, subprocess, time, urllib.request
from pathlib import Path
EDGE = "172.30.0.30"
SIP = re.compile(r"UDP (\S+) -> (\S+)\r?\n(\S[^\r\n]*)(?:(?!\nUDP )[\s\S])*?\r?\nCSeq: \d+ (\w+)")
def meaning(first, method):
    """What an incoming message tells about the call."""
    if first.startswith("MESSAGE"): return "asked"
    if not first.startswith("SIP/2.0"): return "called" if method == "INVITE" else None
    code = int(first.split()[1])
    if method == "REGISTER": return "registered" if code == 200 else None
    if method == "INVITE": return {182: "held", 180: "ringing", 200: "up"}.get(code, "refused" if code >= 300 else None)
def tunnels():
    out = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True, text=True).stdout
    return [m[1] for m in sorted(re.finditer(r"uesimtun\d+\s+inet ([\d.]+)", out), key=lambda m: int(re.search(r"tun(\d+)", m[0])[1]))]
def line():
    r = urllib.request.Request("http://172.30.0.40:8060/line", headers={"Authorization": "Bearer test"}); return json.load(urllib.request.urlopen(r, timeout=5))
class Phone:
    def __init__(self, n, ip, answers=False, elsewhere=False): self.way = f"{EDGE}:6060" if elsewhere else f"{EDGE}:5060"; self.n, self.ip, self.name, self.log, self.events, self.auto = n, ip, f"u{n:02}", "", [], answers; self.at, self.sip = {}, []
    async def start(self):
        h = Path(f"/tmp/ph/{self.name}"); h.mkdir(parents=True, exist_ok=True); m = ["g711", "aubridge"]; a = ["account", "contact", "menu", "ctrl_tcp"]
        (h / "config").write_text(f"sip_listen {self.ip}:5060\nmodule_path /usr/lib/baresip/modules\naudio_player aubridge,x\naudio_source aubridge,x\naudio_alert aubridge,y\nctrl_tcp_listen 127.0.0.1:{7100 + self.n}\ncall_max_calls 4\n" + "".join(f"module {x}.so\n" for x in m) + "".join(f"module_app {x}.so\n" for x in a))
        (h / "accounts").write_text(f'<sip:{self.name}@ims.test>;regint=60;outbound="sip:{self.way};lr";audio_codecs=PCMU' + (";answermode=auto" if self.auto else "") + "\n"); (h / "contacts").write_text('"Lifeline" <sip:lifeline@172.30.0.40:5060>\n')
        self.p = await asyncio.create_subprocess_exec("baresip", "-4", "-s", "-f", str(h), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        self.t = [asyncio.create_task(self._log())]
        for _ in range(100):
            try: self.r, self.w = await asyncio.open_connection("127.0.0.1", 7100 + self.n); break
            except OSError: await asyncio.sleep(.1)
        self.t.append(asyncio.create_task(self._ev())); self.do("contact_next")
    async def _log(self):
        seen = 0
        while b := await self.p.stdout.read(4096):
            self.log += b.decode(errors="replace")
            for m in SIP.finditer(self.log, seen):
                seen = m.end(); now = time.time(); self.sip.append((now, m[1], m[3], m[4]))
                if m[2].startswith(self.ip + ":") and (k := meaning(m[3], m[4])): self.at.setdefault(k, []).append(now)
    async def _ev(self):
        try:
            while True:
                n = int((await self.r.readuntil(b":"))[:-1]); e = json.loads((await self.r.readexactly(n + 1))[:-1])
                if "type" in e: self.events.append((time.time(), e["type"], str(e.get("param", ""))))
        except (asyncio.IncompleteReadError, ConnectionError, ValueError): pass
    def do(self, c, p=""): b = json.dumps(dict(command=c, params=p)).encode(); self.w.write(b"%d:%s," % (len(b), b))
    def call(self, to): self.do("dial", f"sip:{to}@ims.test")
    def text(self, w): self.do("message", w)
    def when(self, name, since=0): return next((t for t in self.at.get(name, ()) if t >= since), None)
    @property
    def asked(self): return self.when("asked") is not None
    def die(self):
        if self.p.returncode is None: self.p.kill()
async def until(f, s):
    t = time.time()
    while time.time() - t < s:
        if f(): return time.time() - t
        await asyncio.sleep(.05)
    return None
