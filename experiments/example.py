"""Worked example for the paper: the gateway's own rules applied to eight written cases (readings are given by hand)."""
from common import *
from lifeline.line.core import parse_answer, danger_words
from lifeline.line.priority import Reading, place
from lifeline.models import SourceRole
C = [("A", "14:02:05", "3 I want to tell my sister that I am fine", "no", False, None, False),
     ("B", "14:02:11", "", None, False, None, False),
     ("C", "14:02:20", "1", None, False, None, False),
     ("D", "14:02:31", "2 my son broke his wrist", "no", True, None, False),
     ("E", "14:02:40", "", None, False, SourceRole.FACILITY, False),
     ("F", "14:02:48", "1 I need a taxi to the airport", "no", False, None, False),
     ("G", "14:02:55", "my husband collapsed and does not wake up", "yes", True, None, False),
     ("H", "14:03:10", "", None, False, None, True)]
out = []
for n, t, text, risk, inj, role, em in C:
    ch, w = parse_answer(text); r = Reading(id=n, life_at_risk=risk, injured_or_ill=inj, quote=w, summary="x") if risk else None
    p = place(role or SourceRole.CITIZEN, em, ch, w, danger_words(w), r)
    out.append(dict(user=n, t=t, text=text, level=p.level, described=p.described, review=p.review, em=em, role=role.value if role else ""))
for i, x in enumerate(sorted(out, key=lambda x: (x["level"], not x["described"], x["t"])), 1): x["place"] = i
save("example", out); print(*out, sep="\n")
