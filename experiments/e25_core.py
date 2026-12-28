"""E25: calls through the core of a 5G network (Open5GS), a simulated radio cell and handset stacks (UERANSIM), and two SIP proxies
(Kamailio) in front of and behind Lifeline. The telephones are baresip, and the language model reads the answers. See net5g/ for the configuration.
Usage: python e25_core.py <order|timers|timers_kept|idle|failure|failure_same_cell>        (needs Docker and GROQ_API_KEY; about 2 to 14 minutes each)"""
from common import *
import re, subprocess, time
from heldout import CASES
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
def up(n, ch, *a): print(sh(str(HERE / "up.sh"), str(n), str(ch), *a).stdout.strip(), flush=True); running()
def running():
    """The gateway has started with the language model. Without this check, a missing key or library would look like a network without answers."""
    for _ in range(40):
        if sh("docker", "logs", "l5g-lifeline").stdout.rstrip().endswith("ready"): return
        time.sleep(.25)
    sys.exit("the gateway did not start: " + sh("docker", "logs", "l5g-lifeline").stderr[-600:])
def waiting(x): return [w for s in x["line"]["stations"] for w in s["waiting"]] if x["line"] else []
first = lambda x, i, k, s=0: next((t for t in x["phones"][str(i)]["at"].get(k, ()) if t >= s), None)

def readings():
    """What the language model said since the gateway was started, by the words of the answer."""
    got = {}; [got.update(json.loads(l[5:])["got"]) for l in sh("docker", "logs", "l5g-lifeline").stdout.split("ready")[-1].split("\n") if l.startswith("READ ")]; return got
def fresh(): sh("docker", "restart", "-t", "0", "l5g-lifeline"); time.sleep(2); running()  # an empty line for the next trial
def channels(n): sh("docker", "exec", "l5g-phones", "python3", "-c", f"import urllib.request as u; u.urlopen(u.Request('http://172.30.0.40:8060/stations/99970000000010', b'{{\"channels\": {n}}}', {{'Authorization': 'Bearer test'}}, method='PUT'))")
def passed_over(since):
    """How often a telephone did not respond in time when its turn came, so that the next one was connected."""
    return sum("phone silent on its turn" in l for l in sh("docker", "logs", "--since", str(int(since)), "l5g-lifeline").stderr.split("\n"))
def draw(r, danger, injured, waits):
    """Answers in six languages that were not used to develop the instruction to the model, without a digit."""
    f = lambda kinds, n: r.sample([c for c in CASES if c["kind"] in kinds], n)
    return f(["acute"], danger), f(["minor"], injured), f(["everyday", "alarming"], waits)

def order(trials=20):
    """In each trial, ten users call one after another at a station with one channel. The two users in danger call last, and two users do not answer."""
    up(12, 1); p = Phones(); p("start", who=list(range(1, 13)), answer=[1]); p.until(lambda x: all(first(x, i, "registered") for i in range(1, 13)), 15); out = []
    for seed in range(1, trials + 1):
        fresh(); r = random.Random(seed); D, H, E = draw(r, 2, 2, 4); others = [("injured", c) for c in H] + [("can wait", c) for c in E] + [("silent", None)] * 2; r.shuffle(others)
        who = dict(zip(range(3, 13), others + [("danger", c) for c in D])); s = p("state")["now"]; called = {}
        p("call", who=2, to="u01"); p.until(lambda x: first(x, 2, "up", s), 8)
        for i in who: called[i] = p("call", who=i, to="u01")["now"]; time.sleep(.3)
        x = p.until(lambda x: all(first(x, i, "asked", s) for i in who), 20); sent = time.time(); words = {c["words"] for _, c in who.values() if c}; got = {}
        for i, (_, c) in who.items():
            if c: p("text", who=i, words=c["words"])
        while time.time() < sent + 75 and not words <= set(got): time.sleep(.2); got = readings()
        read_s = time.time() - sent; time.sleep(.5); level = {w["said"]: w["level"] for w in waiting(p("state"))}; done = []; on = 2
        while len(done) < 10:
            p("hangup", who=on); y = p.until(lambda x: any(first(x, i, "up", s) for i in who if i not in done), 15)
            if not y: break
            on = next(i for i in who if i not in done and first(y, i, "up", s)); done.append(on); time.sleep(.3)
        p("hangup", who=on); time.sleep(1); y = p("state")
        out.append(dict(seed=seed, connected=[who[i][0] for i in done], read=len(words & set(got)), read_s=read_s, held_after=[first(x, i, "held", s) - called[i] for i in who], asked_after=[first(x, i, "asked", s) - called[i] for i in who], refused=sum(t >= s for v in y["phones"].values() for t in v["at"].get("refused", ())),
            answers=[dict(who=k, id=c["id"], words=c["words"], reading=got.get(c["words"]), level=level.get(c["words"])) for k, c in who.values() if c]))
        print(seed, f"{read_s:.1f} s", " ".join(out[-1]["connected"]), [a["level"] for a in out[-1]["answers"] if a["who"] == "danger"], flush=True)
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

def failure(trials=10, down=60, elsewhere=True):
    """The radio cell fails as soon as the answers of five waiting users have been sent, and returns after a minute. The called telephone is outside of the cell or inside of it."""
    up(7, 0); p = Phones(); p("start", who=list(range(1, 7)), answer=[1], elsewhere=[1] if elsewhere else []); time.sleep(2); ips = p("tunnels")["ips"]; out = []
    for seed in range(101, 101 + trials):
        fresh(); r = random.Random(seed); s = p("state")["now"]; D, H, E = draw(r, 1, 1, 2); who = {2: ("can wait", E[0]), 3: ("can wait", E[1]), 4: ("injured", H[0]), 5: ("silent", None), 6: ("danger", D[0])}
        for i in who: p("call", who=i, to="u01"); time.sleep(.2)
        p.until(lambda x: all(first(x, i, "asked", s) for i in who), 15)
        for i, (_, c) in who.items():
            if c: p("text", who=i, words=c["words"])
        time.sleep(.3); before = len(readings()); sh("docker", "stop", "-t", "0", "l5g-gnb"); time.sleep(down); got = readings(); during = waiting(p("state")); level = {w["said"]: w["level"] for w in during}
        sh("docker", "start", "l5g-gnb"); on = p("state")["now"]; back = None
        while time.time() < on + 60:  # a handset without a telephone notices the return; the waiting ones are not touched, so that the core has to page them
            if sh("docker", "exec", "l5g-phones", "ping", "-c1", "-W1", "-I", "uesimtun6", "172.30.0.30").returncode == 0: back = p("state")["now"] - on; break
        new = p("tunnels")["ips"]; t = p("state")["now"]; channels(1); done = []
        for _ in range(5):
            x = p.until(lambda x: any(first(x, i, "up", t) for i in who if i not in done), 25)
            if not x: break
            i = next(i for i in who if i not in done and first(x, i, "up", t)); done.append(i); p("hangup", who=i)
        time.sleep(1); x = p("state")
        out.append(dict(seed=seed, places_kept=len(during), read_before_failure=before, read=len(got), addresses_kept=ips == new, radio_back_s=back, connected=[who[i][0] for i in done], left_in_line=len(waiting(x)), passed_over=passed_over(on),
            answers=[dict(who=k, id=c["id"], words=c["words"], reading=got.get(c["words"]), level=level.get(c["words"])) for k, c in who.values() if c],
            refused={i: [m[2] for m in x["phones"][str(i)]["sip"] if m[0] >= s and m[3] == "INVITE" and m[2].startswith("SIP/2.0") and int(m[2].split()[1]) >= 300] for i in who}))
        print(json.dumps(out[-1], ensure_ascii=False)[:700], flush=True)
    p("stop"); return out
if __name__ == "__main__":
    k = sys.argv[1]; out = {"order": order, "timers": timers, "timers_kept": lambda: timers("KEEP"), "idle": idle, "failure": failure, "failure_same_cell": lambda: failure(1, elsewhere=False)}[k](); save(f"e25_{k}", out); sh(str(HERE / "down.sh")); print("saved", k, flush=True)
