"""What Lifeline understood in the four recorded scenarios, and what followed from it.

Replays the recordings and stores the final picture of each scenario (incidents and the reports
behind them), the changes of level that the picture caused, the interventions, and the waits of
every session. Nothing is scored here: the picture is reported as the models produced it.
"""

import json
import os
from pathlib import Path

from lifeline import evaluation as ev

FOLDER = Path(os.environ.get("LIFELINE_RESULTS") or Path(__file__).parent / "results")
OUT = FOLDER / "e1b_picture.json"


def main() -> None:
    out = {}
    for sc in ev.list_scenarios():
        e = ev.recorded_engine(sc)
        e.run_all()
        waits = ev.controller_waits(e)
        fcfs = next(b for b in e.baselines if b.policy == "arrival")
        redial = [b for b in e.baselines if b.policy == "uncontrolled"]
        pic = e.intel.picture
        out[sc.meta.id] = {
            "requests": len(e.comms),
            "status_reports": len(e.telemetry),
            "updates": pic.version,
            "incidents": [
                {
                    "title": i.title,
                    "reports": i.comm_ids,
                    "networks": sorted(
                        {e.comms[c].family.value for c in i.comm_ids if c in e.comms}
                    ),
                }
                for i in pic.incidents
            ],
            "chains": [[s.description for s in d.steps] for d in pic.dependencies],
            "open_questions": [g.question for g in pic.gaps],
            "changed_levels": [
                t.text
                for t in e.timeline
                if t.kind == "priority" and "re-tiered" in t.text
            ],
            "interventions": [
                {"t": t.t, "label": t.text, "effect": t.detail}
                for t in e.timeline
                if t.kind == "outcome"
            ],
            "sessions": {
                s: {
                    "level": e.tiers[s],
                    "wait": {k: round(waits[k][s], 2) for k in waits},
                    "connected": {
                        "lifeline": st.first_connected_t is not None,
                        "arrival": fcfs.states[s].first_connected_t is not None,
                        "uncontrolled": sum(
                            b.states[s].first_connected_t is not None for b in redial
                        )
                        / len(redial),
                    },
                }
                for s, st in e.gateway.states.items()
            },
        }
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
