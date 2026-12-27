"""E1 for the papers: the four scenarios with every compared method. Also records which zones were cut off, and until when,
with and without the changes that Lifeline proposes. Every change takes effect after the setup time that the planner estimates."""
import multiprocessing as mp
from common import *
import types
from lifeline import evaluation as ev

# e1_scenarios.py runs and saves when it is imported, so only its definitions are loaded
SOURCE = (HERE / "e1_scenarios.py").read_text().split("\nsc = [s for s in list_scenarios()")
assert len(SOURCE) == 2
e1 = types.ModuleType("e1"); e1.__file__ = str(HERE / "e1_scenarios.py"); exec(SOURCE[0], vars(e1))

def watch(sc, changes):
    e = ev.recorded_engine(sc); e.auto_approve = changes; cut = {}
    while e.t < e.end_t:
        e.step()
        for z in e.zones:
            if e.snapshot.zones[z.id].state.value == "isolated": cut.setdefault(z.name, [e.t, e.t])[1] = e.t
    return e, cut

def one(k):
    sc = ev.list_scenarios()[k]; d = e1.run(sc); e, cut = watch(sc, True); idle, alone = watch(sc, False)
    d.update(cut_off=cut, cut_off_without_changes=alone, connected_without_changes=[s for s, x in idle.gateway.states.items() if x.first_connected_t is not None],
        changes=[dict(t=t.t, label=t.text, effect=t.detail) for t in e.timeline if t.kind == "outcome"])
    return sc.meta.id, d

if __name__ == "__main__":
    with mp.Pool(4) as pool: out = dict(pool.map(one, range(4), 1))
    save("e1c_setup_time", out)
