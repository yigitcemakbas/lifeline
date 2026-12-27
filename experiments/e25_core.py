"""E25: calls through the core of a 5G network (Open5GS), a simulated radio cell and handset stacks (UERANSIM), and two SIP proxies
(Kamailio) in front of and behind Lifeline. The telephones are baresip. See net5g/ for the configuration.
Usage: python e25_core.py <order|timers|timers_kept|idle|failure|failure_same_cell>        (needs Docker; about 2 to 7 minutes each)"""
from common import *
import re, subprocess, time
HERE = Path(__file__).parent / "net5g"
sh = lambda *a: subprocess.run(a, capture_output=True, text=True)
class Phones:
    def __init__(self): self.p = subprocess.Popen(["docker", "exec", "-i", "l5g-phones", "python3", "/r/experiments/net5g/agent.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    def __call__(self, do, **k):
        self.p.stdin.write(json.dumps(dict(do=do, **k)) + "\n"); self.p.stdin.flush(); return json.loads(self.p.stdout.readline())
    def at(self, who, name, since=0): return next((t for t in self("state")["phones"][str(who)]["at"].get(name, ()) if t >= since), None)
    def until(self, f, s):
        end = time.time() + s
        while time.time() < end:
            x = self("state")
            if f(x): return x
            time.sleep(.1)
        return None
def up(n, ch, *a): print(sh(str(HERE / "up.sh"), str(n), str(ch), *a).stdout.strip(), flush=True)
def waiting(x): return [w for s in x["line"]["stations"] for w in s["waiting"]] if x["line"] else []
first = lambda x, i, k, s=0: next((t for t in x["phones"][str(i)]["at"].get(k, ()) if t >= s), None)

def order():
    """Ten users call one after another at a station with one channel. The last two are in danger."""
    up(12, 1); p = Phones(); p("start", who=list(range(1, 13)), answer=[1]); p.until(lambda x: all(first(x, i, "registered") for i in range(1, 13)), 15)
    t0 = p("call", who=2, to="u01")["now"]; p.until(lambda x: first(x, 2, "up"), 8); called = {2: t0}
    for i in range(3, 13): called[i] = p("call", who=i, to="u01")["now"]; time.sleep(.3)
    x = p.until(lambda x: all(first(x, i, "asked") for i in range(3, 13)), 20)
    says = {3: "3 my wifi is down", 4: "3 calling my sister", 5: "2 i cut my hand", 6: "3 i need a taxi", 8: "2 broken wrist", 9: "3 just checking in", 11: "my father is not breathing", 12: "1 there is a fire in my flat"}
    for i, w in says.items(): p("text", who=i, words=w)
    time.sleep(3); got = []; on = 2
    while len(got) < 10:
        p("hangup", who=on); x = p.until(lambda x: any(first(x, i, "up") for i in range(3, 13) if i not in got), 15)
        if not x: break
        on = next(i for i in range(3, 13) if i not in got and first(x, i, "up")); got.append(on); time.sleep(.3)
    x = p("state"); out = dict(called=list(range(3, 13)), says=says, connected=got, held_after=[first(x, i, "held") - called[i] for i in range(3, 13)], asked_after=[first(x, i, "asked") - called[i] for i in range(3, 13)], refused=sum(len(v["at"].get("refused", ())) for v in x["phones"].values()))
    p("stop"); return out

def timers(*a, minutes=5):
    """One user is held for longer than the proxies' own limit for a call that nobody has answered, and dials again if it is ended."""
    up(3, 0, *a); p = Phones(); p("start", who=[1, 2, 3], answer=[1]); time.sleep(2)
    t = {i: p("call", who=i, to="u01")["now"] for i in (2, 3)}; p.until(lambda x: first(x, 2, "asked") and first(x, 3, "asked"), 15)
    p("text", who=2, words="3 calling my sister"); p("text", who=3, words="my father is not breathing"); time.sleep(3); before = [(w["level"], w["said"]) for w in waiting(p("state"))]
    x = p.until(lambda x: first(x, 3, "refused"), minutes * 60); end = first(x, 3, "refused") - t[3] if x else None; code = None; after = None; own = None
    if x:
        code = next(s[2] for s in reversed(x["phones"]["3"]["sip"]) if s[2].startswith("SIP/2.0") and s[3] == "INVITE" and int(s[2].split()[1]) >= 300); time.sleep(3); left = [(w["level"], w["said"]) for w in waiting(p("state"))]
        r = p("call", who=3, to="u01")["now"]; time.sleep(3); x = p("state"); after = [(w["level"], w["said"]) for w in waiting(x)]; own = dict(left_in_line=left, asked_again=first(x, 3, "asked", r) is not None)
    sh("docker", "exec", "l5g-phones", "python3", "-c", "import urllib.request as u; u.urlopen(u.Request('http://172.30.0.40:8060/stations/99970000000010', b'{\"channels\": 1}', {'Authorization': 'Bearer test'}, method='PUT'))")
    y = p.until(lambda x: first(x, 3, "up"), 15); out = dict(ended_after=end, code=code, before=before, after_redial=after, detail=own, danger_connected=bool(y), waited_s=(first(y, 3, "up") - t[3]) if y else None, provisional=sum(s[2].startswith("SIP/2.0 182") for s in p("state")["phones"]["3"]["sip"])); p("stop"); return out

def nodes(): return re.findall(r"imsi-\d+", sh("docker", "exec", "l5g-ue", "nr-cli", "-d").stdout)
def idle(n=10):
    """The radio connection of a waiting telephone is released, so that the core has to page it when its turn comes."""
    up(4, 0); p = Phones(); p("start", who=[1, 2, 3], answer=[1]); time.sleep(2); out = []
    gnb = sh("docker", "exec", "l5g-gnb", "nr-cli", "-d").stdout.split()[0]
    ip = p("tunnels")["ips"][1]; who = next(m[1] for m in re.finditer(r"\[(\d+)\|app\].*TUN interface\[uesimtun\d+, ([\d.]+)", sh("docker", "logs", "l5g-ue").stdout) if m[2] == ip)  # the tunnels are not numbered like the subscribers
    cm = lambda: re.search(r"cm-state: (\S+)", sh("docker", "exec", "l5g-ue", "nr-cli", f"imsi-{who}", "-e", "status").stdout)[1]
    asked_by_core = lambda: len(re.findall(rf"\[{who}\|nas\].*Sending Service Request due to \[(?:IDLE-)?PAGING", sh("docker", "logs", "l5g-ue").stdout))
    def release():
        for u in re.findall(r"ue-id: (\d+)", sh("docker", "exec", "l5g-gnb", "nr-cli", gnb, "-e", "ue-list").stdout): sh("docker", "exec", "l5g-gnb", "nr-cli", gnb, "-e", f"ue-release {u}")
    chan = lambda c: sh("docker", "exec", "l5g-phones", "python3", "-c", f"import urllib.request as u; u.urlopen(u.Request('http://172.30.0.40:8060/stations/99970000000010', b'{{\"channels\": {c}}}', {{'Authorization': 'Bearer test'}}, method='PUT'))")
    for k in range(n):
        chan(0); r = p("call", who=2, to="u01")["now"]; x = p.until(lambda x: first(x, 2, "asked", r), 15); asked = first(x, 2, "asked", r) - r if x else None
        release(); time.sleep(.8); state = cm(); pages = asked_by_core(); now = p("state")["now"]; chan(1); y = p.until(lambda x: first(x, 2, "up", now), 20)
        out.append(dict(asked_s=asked, state_before_turn=state, connected_s=first(y, 2, "up", now) - now if y else None, state_after=cm(), answers_to_paging=asked_by_core() - pages)); print(out[-1], flush=True)
        p("hangup", who=2); time.sleep(1.5)
    p("stop"); return out

def failure(down=60, elsewhere=True):
    """The radio cell fails while calls wait and returns after a minute. The called telephone is outside of the cell or inside of it."""
    up(7, 0); p = Phones(); p("start", who=list(range(1, 7)), answer=[1], elsewhere=[1] if elsewhere else []); time.sleep(2); ips = p("tunnels")["ips"]
    for i in range(2, 7): p("call", who=i, to="u01"); time.sleep(.2)
    p.until(lambda x: all(first(x, i, "asked") for i in range(2, 7)), 15); says = {2: "3 calling my sister", 3: "3 i need a taxi", 4: "2 broken wrist", 6: "my father is not breathing"}
    for i, w in says.items(): p("text", who=i, words=w)
    time.sleep(3); a = [(w["level"], w["said"]) for w in waiting(p("state"))]; off = p("state")["now"]; sh("docker", "stop", "-t", "0", "l5g-gnb"); time.sleep(down); during = [(w["level"], w["said"], w["phone_silent"]) for w in waiting(p("state"))]
    sh("docker", "start", "l5g-gnb"); on = p("state")["now"]; back = None
    while time.time() < on + 60:  # a handset without a telephone notices the return; the waiting ones are not touched, so that the core has to page them
        if sh("docker", "exec", "l5g-phones", "ping", "-c1", "-W1", "-I", "uesimtun6", "172.30.0.30").returncode == 0: back = p("state")["now"] - on; break
    new = p("tunnels")["ips"]; r = p("state")["now"]; sh("docker", "exec", "l5g-phones", "python3", "-c", "import urllib.request as u; u.urlopen(u.Request('http://172.30.0.40:8060/stations/99970000000010', b'{\"channels\": 1}', {'Authorization': 'Bearer test'}, method='PUT'))"); got = []
    for _ in range(5):
        x = p.until(lambda x: any(first(x, i, "up", r) for i in range(2, 7) if i not in got), 25)
        if not x: break
        i = next(i for i in range(2, 7) if i not in got and first(x, i, "up", r)); got.append(i); p("hangup", who=i)
    x = p("state"); out = dict(before=a, during=during, addresses_kept=[u == v for u, v in zip(ips, new)], radio_back_s=back, connected=got, line_after=[(w["level"], w["said"], w["phone_silent"]) for w in waiting(x)], refused={i: [m[2] for m in x["phones"][str(i)]["sip"] if m[3] == "INVITE" and m[2].startswith("SIP/2.0") and int(m[2].split()[1]) >= 300] for i in range(2, 7)}); p("stop"); return out
if __name__ == "__main__":
    k = sys.argv[1]; out = {"order": order, "timers": timers, "timers_kept": lambda: timers("KEEP"), "idle": idle, "failure": failure, "failure_same_cell": lambda: failure(elsewhere=False)}[k](); save(f"e25_{k}", out); print(json.dumps(out, ensure_ascii=False), flush=True)
