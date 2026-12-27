"""E6: running time of the ordering and admission code."""
from common import *
import time, platform
from heldout import CASES
from lifeline.line.core import Line
from lifeline.evaluation import _sweep_network
from lifeline.models import SessionSpec, NetworkFamily, Service
from lifeline.optimization.admission import AdmissionController
from lifeline.optimization.network import analyse
out = {"machine": platform.platform(), "python": platform.python_version(), "line": [], "admission": []}
def line_times(n):
    line = Line(default_channels=60); r = random.Random(1)
    for i in range(60): line.request(f"x{i}", f"x{i}", "S", 0.0)
    t = time.perf_counter()
    for i in range(n): line.request(f"c{i}", f"p{i}", "S", float(i))
    ins = (time.perf_counter() - t) / n; k = min(n, 2000)
    pick = r.sample(range(n), k); t = time.perf_counter()
    for i in pick: line.answer(f"p{i}", r.choice("123"), n + 1.0)
    ans = (time.perf_counter() - t) / k; texts = [c["words"] for c in CASES]; t = time.perf_counter()
    for j, i in enumerate(pick): line.answer(f"p{i}", texts[j % len(texts)], n + 2.0)
    worded = (time.perf_counter() - t) / k; busy = [f"x{i}" for i in range(60)]
    t = time.perf_counter()
    for i in range(k): busy.append(line.end(busy.pop(0), n + 3.0)[0].call)
    return (dict(waiting=n, insert_us=ins * 1e6, answer_us=ans * 1e6, worded_us=worded * 1e6, connect_us=(time.perf_counter() - t) / k * 1e6))
for n in (1000, 10000, 100000, 300000):  # the median of five runs, since other programs disturb single ones
    runs = [line_times(n) for _ in range(5)]; out["line"].append({k: st.median(r[k] for r in runs) for k in runs[0]})
a, z, dpp = _sweep_network(1.5); snap = analyse(a, z, dpp)
for n in (10, 50, 100, 500, 1000, 2000):
    specs = [SessionSpec(id=f"S{i}", t_arrival=0.0, family=NetworkFamily.CELLULAR, service=Service.VOICE, zone_id="Z", demand=1.0, duration_min=3.0) for i in range(n)]
    tiers = {s.id: 1 + i % 5 for i, s in enumerate(specs)}; ts = []
    for _ in range(5):
        g = AdmissionController("lifeline"); t = time.perf_counter(); g.tick(0.0, specs, [s.id for s in sorted(specs, key=lambda s: tiers[s.id])], tiers, a, z, snap, dpp); ts.append(time.perf_counter() - t)
    out["admission"].append(dict(sessions=n, ms=st.median(ts) * 1e3))
save("e6_scale", out); print(json.dumps(out, indent=0))
