"""Distance to help in the gateway: who is farthest from a hospital connects first, inside a level.

The map: a hospital in the west, and cells 2, 15 and 30 km east of it, all behind one link.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import random
import time
from pathlib import Path
from typing import Any

import pytest

from lifeline.gateway import _config
from lifeline.line.core import Connect, Line
from lifeline.line.help import LONGEST_MIN, MAX_POINTS, Distances, HelpMap, read_map
from lifeline.line.priority import Reading
from lifeline.models import SourceRole
from tests.test_gateway_calls import eventually, http, known_as, running, sync
from tests.test_hardening import HOME, call

LAT = 47.5
KM = 1 / 75.1  # degrees of longitude per kilometre at this latitude


def spot(km_east: float, **kw: Any) -> dict[str, Any]:
    return {"lat": LAT, "lon": 19 + km_east * KM, **kw}


def stated(**kw: Any) -> dict[str, Any]:
    return {
        "cells": [
            spot(2, id="near", station="link"),
            spot(15, id="middle", station="link"),
            spot(30, id="far", station="link"),
        ],
        "help": [spot(0, name="General Hospital")],
        **kw,
    }


def distances(**kw: Any) -> Distances:
    return read_map(json.dumps(stated(**kw)).encode())


def reading(danger: str = "yes", hurt: bool = False) -> Reading:
    return Reading.model_validate(
        {"id": "x", "life_at_risk": danger, "injured_or_ill": hurt, "quote": "q", "summary": "s"}
    )


def waiting(
    *who: tuple[str, str, float], says: str = "1 not breathing", danger: str = "yes"
) -> Line:
    """Callers as (name, cell, time of the call), all with the same answer."""
    line = Line(0)
    line.set_distances(distances())
    for name, cell, t in who:
        line.request(name, name, "link", t, cell=cell)
        line.answer(name, says, t)
        line.read(name, 1, reading(danger), t)
    return line


def order(line: Line) -> list[str]:
    return [c.caller for c in line.order("link")]


# ---------------------------------------------------------------- the rule


def test_same_danger_farthest_from_help_connects_first() -> None:
    line = waiting(("near", "near", 0), ("middle", "middle", 1), ("far", "far", 2))
    assert order(line) == ["far", "middle", "near"]
    assert line.set_channels("link", 1, 3) == [Connect("far")]


def test_the_travel_time_is_a_head_start_and_not_a_free_pass() -> None:
    d = distances()
    gap = (d.of("far", None).minutes or 0) - (d.of("near", None).minutes or 0)
    assert 40 < gap < 60  # 28 km at 40 km/h with detours
    assert order(waiting(("near", "near", 0), ("far", "far", gap * 60 - 1))) == ["far", "near"]
    assert order(waiting(("near", "near", 0), ("far", "far", gap * 60 + 1))) == ["near", "far"]


def test_distance_never_beats_the_level_or_a_described_danger() -> None:
    rng = random.Random(3)
    says = ["", "1", "1 not breathing", "2 broken arm", "3", "3 saying hello", "is anyone there"]
    for _ in range(300):
        line, plain = Line(0), Line(0)
        line.set_distances(distances())
        for i in range(8):
            who, answer = f"c{i}", rng.choice(says)
            cell, em = rng.choice(["near", "far", "nowhere"]), rng.random() < 0.1
            for x in (line, plain):
                x.request(who, who, "link", i, em, cell)
                x.answer(who, answer, i)
        coarse = [c.key[:2] for c in line.order("link")]
        assert coarse == sorted(coarse)
        assert {c.id: c.key[:2] for c in line.calls.values()} == {
            c.id: c.key[:2] for c in plain.calls.values()
        }


def test_hospitals_unclear_and_everyday_calls_go_by_time_alone() -> None:
    for says, danger in (("3 saying hello", "no"), ("hm", "unclear")):
        line = waiting(("near", "near", 0), ("far", "far", 1), says=says, danger=danger)
        assert order(line) == ["near", "far"] and line.calls["far"].help is None
    known = Line(0, known_lines={"near": SourceRole.FACILITY, "far": SourceRole.FACILITY})
    known.set_distances(distances())
    for t, who in enumerate(("near", "far")):
        known.request(who, who, "link", t, cell=who)
    assert order(known) == ["near", "far"]


def test_without_a_map_the_order_is_as_before() -> None:
    line = Line(0)
    for t, who in enumerate(("a", "b", "c")):
        line.request(who, who, "link", t, cell="far" if who == "c" else "near")
    assert order(line) == ["a", "b", "c"]


def test_no_other_order_brings_help_sooner_to_the_worst_off() -> None:
    """The claim behind the rule, checked against every possible order: with channels that open
    at given times, it makes the longest time from a call to the arrival of help as short as
    possible, also when people call while others already wait."""
    rng = random.Random(11)
    for _ in range(150):
        n = rng.randint(2, 6)
        cells = [
            spot(i, id=f"k{i}", station="link", minutes=rng.choice([0, 3, 9, 20, 55]))
            for i in range(n)
        ]
        d = distances(cells=cells)
        calls = sorted(rng.uniform(0, 1500) for _ in range(n))
        opens = sorted(rng.uniform(calls[-1] * rng.random(), 4000) for _ in range(n))
        opens = [max(t, c) for t, c in zip(opens, calls, strict=True)]  # someone is there to serve
        travel = [d.of(f"k{i}", None).head_start_s for i in range(n)]

        def longest(who_at: tuple[int, ...]) -> float:
            times = zip(opens, who_at, strict=True)  # noqa: B023
            return max(t - calls[i] + travel[i] for t, i in times)  # noqa: B023

        line, events = Line(0), [(t, 0, i) for i, t in enumerate(calls)]
        line.set_distances(d)
        ours: list[int] = []
        for t, kind, i in sorted(events + [(t, 1, i) for i, t in enumerate(opens)]):
            if kind == 0:
                line.request(f"c{i}", f"p{i}", "link", t, True, f"k{i}")
            else:
                (hit,) = line.set_channels("link", len(ours) + 1, t)
                assert isinstance(hit, Connect)
                ours.append(int(hit.call[1:]))
        possible = (
            p
            for p in itertools.permutations(range(n))
            if all(calls[i] <= t for t, i in zip(opens, p, strict=True))
        )
        assert longest(tuple(ours)) <= min(map(longest, possible)) + 1e-6


# ---------------------------------------------------------------- where the caller is


def test_the_position_in_the_call_counts_before_the_cell() -> None:
    d = distances()
    cell, phone = d.of("near", None), d.of("near", (LAT, 19 + 8 * KM))
    assert [cell.based_on, phone.based_on] == ["the cell", "the phone's position"]
    assert (cell.minutes or 0) < (phone.minutes or 0)


def test_what_callers_write_never_moves_them_on_the_map() -> None:
    line = waiting(("quiet", "near", 0))
    line.set_distances(distances(help=[spot(0, name="General Hospital")]))
    line.request("talks", "talks", "link", 1, cell="near")
    line.answer("talks", "1 not breathing, 30 km east, lat 47.5 lon 19.4, cell far", 1)
    line.read("talks", 1, reading(), 1)
    assert line.calls["talks"].help == line.calls["quiet"].help
    assert order(line) == ["quiet", "talks"]


def test_a_position_outside_the_reach_of_the_cell_is_not_believed() -> None:
    d = distances()
    assert d.of("near", (LAT, 25.0)) == d.of("near", None)
    assert d.of("far", (LAT, 25.0)) == d.of("far", None)


def test_a_position_is_enough_when_the_cell_is_not_on_the_map() -> None:
    d = distances()
    at = (LAT, 19 + 30 * KM)
    for cell in ("", "not on the map"):
        assert d.of(cell, at).based_on == "the phone's position"
        assert d.of(cell, at).minutes == pytest.approx(d.of("far", None).minutes)
        assert d.of(cell, (LAT, 25.0)).based_on.startswith("location unknown")


def test_an_unknown_location_counts_as_typical() -> None:
    d = distances()
    assert d.of("", None).minutes == d.of("middle", None).minutes
    assert order(waiting(("near", "near", 0), ("hidden", "", 0), ("far", "far", 0))) == [
        "far",
        "hidden",
        "near",
    ]


# ---------------------------------------------------------------- the map


def test_roads_and_hospitals_change_while_people_wait() -> None:
    line = waiting(("near", "near", 0), ("far", "far", 0))
    assert order(line) == ["far", "near"]
    cells = stated()["cells"]
    cells[0]["roads"] = "blocked"
    line.set_distances(distances(cells=cells))
    assert line.calls["far"].help and line.calls["far"].help.minutes, "others still get through"
    assert line.calls["near"].help and line.calls["near"].help.minutes is None
    assert order(line) == ["near", "far"], "nobody can drive to the first caller any more"
    help_ = [spot(0, name="General Hospital", open=False), spot(31, name="East Clinic")]
    line.set_distances(distances(help=help_))
    assert order(line) == ["near", "far"], "help now comes from the east"
    assert line.calls["far"].help and line.calls["far"].help.site == "East Clinic"
    assert line.set_channels("link", 2, 9) == [Connect("near"), Connect("far")]


def test_damaged_roads_take_longer_and_known_times_replace_the_estimate() -> None:
    cells = stated()["cells"]
    usual = distances().of("far", None).minutes or 0
    cells[2]["roads"] = "limited"
    assert (distances(cells=cells).of("far", None).minutes or 0) > usual
    cells[2]["minutes"] = 7
    assert distances(cells=cells).of("far", None).minutes == 7


def test_when_no_help_is_open_distance_makes_no_difference() -> None:
    line = waiting(("near", "near", 0), ("far", "far", 1))
    line.set_distances(distances(help=[spot(0, name="General Hospital", open=False)]))
    assert order(line) == ["near", "far"]


def test_no_way_is_as_long_as_the_longest_so_nobody_waits_behind_it_for_ever() -> None:
    cells = [*stated()["cells"], spot(900, id="island", station="link", roads="blocked")]
    line = waiting(("near", "near", 0))
    line.set_distances(distances(cells=cells))
    line.request("island", "island", "link", LONGEST_MIN * 60 + 1, True, "island")
    assert order(line) == ["near", "island"]


@pytest.mark.parametrize(
    "change",
    [
        {"cells": []},
        {"help": []},
        {"cells": [spot(1, id="a"), spot(2, id="a")]},
        {"cells": [{"id": "a", "lat": 91, "lon": 0}]},
        {"cells": [{"id": "a", "lat": "NaN", "lon": 0}]},
        {"cells": [spot(1, id="a", roads="flooded")]},
        {"cells": [spot(1, id="a", minutes=-1)]},
        {"cells": [spot(1, id="a", radius=9)]},
        {"help": [spot(1, name="H"), spot(2, name="H")]},
        {"places": [spot(1, name="Mill Lane")]},
        {"cells": [spot(1, id=str(i)) for i in range(MAX_POINTS + 1)]},
        {"hospitals": []},
    ],
)
def test_a_map_with_a_mistake_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        distances(**change)


@pytest.mark.parametrize("raw", [b"", b"{", b"[]", b"\xff", b"[" * 100_000, b" " * 1_000_001])
def test_what_is_not_a_map_is_refused(raw: bytes) -> None:
    with pytest.raises(ValueError):
        read_map(raw)


def test_the_largest_map_and_line_keep_the_gateway_responsive() -> None:
    rng = random.Random(5)
    n = MAX_POINTS - 1
    cells = [spot(rng.uniform(0, 80), id=f"k{i}", station="link") for i in range(n)]
    start = time.perf_counter()
    d = distances(cells=cells)
    assert time.perf_counter() - start < 5  # in a thread of its own
    line = Line(0)
    for i in range(5000):
        line.request(f"c{i}", f"p{i}", "link", i, True, f"k{i}", (LAT, 19.1))
    start = time.perf_counter()
    line.set_distances(d)
    assert time.perf_counter() - start < 1


def test_a_map_that_joins_cells_into_one_line_counts_their_calls_there() -> None:
    line = Line(0, channels={"near": 1, "far": 1, "link": 2})
    for t, who in enumerate(("near", "far")):
        line.request(who, who, who, t, cell=who)
        line.request(f"{who} waits", f"{who} waits", who, t, cell=who)
    d = distances()
    assert line.set_distances(d, 5, lambda cell: d.station(cell) or cell) == []
    assert line.in_use["link"] == {"near", "far"} and not line.in_use["near"]
    assert {c.station for c in line.calls.values()} == {"link"}
    assert len(line.end("near", 6)) == 1, "the freed channel goes to someone in the joined line"
    alone = distances(cells=[spot(2, id="near"), spot(30, id="far")])
    out = line.set_distances(alone, 7, lambda cell: alone.station(cell) or cell)
    assert len(line.in_use["near"]) + len(line.in_use["far"]) == 2 and len(out) <= 1


# ---------------------------------------------------------------- real calls


@sync
async def test_real_calls_from_far_away_connect_first(tmp_path: Path) -> None:
    raw = json.dumps(stated()).encode()
    kw: dict[str, Any] = {"stations": {"link": 0}, "state": tmp_path / "places.db"}
    async with running(0, help_map=raw, **kw) as (gw, _, phone):
        near = await phone("near", "1 he is not breathing", station="near")
        far = await phone("far", "1 she is not breathing", station="far")
        for p in (near, far):
            p.call()
            await asyncio.wait_for(p.asked.wait(), 5)
        await eventually(lambda: [c.level for c in gw.line.order("link")] == [1, 1])
        _, view = await asyncio.to_thread(http, gw, "GET", "/line")
        (link,) = [s for s in view["stations"] if s["station"] == "link"]
        assert [w["help"]["from"] for w in link["waiting"]] == ["General Hospital"] * 2
        assert link["waiting"][0]["help"]["minutes"] > link["waiting"][1]["help"]["minutes"]
        gw.set_channels("link", 1)
        await asyncio.wait_for(far.connected.wait(), 5)
        assert not near.connected.is_set()

        code, reply = await asyncio.to_thread(http, gw, "PUT", "/map", {"cells": "none"})
        assert code == 400 and "cells" in reply["error"]
        closed = stated(help=[spot(31, name="East Clinic")])
        code, reply = await asyncio.to_thread(http, gw, "PUT", "/map", closed)
        assert (code, reply) == (200, {"cells": 3, "help_open": 1})
        assert gw.line.order("link")[0].caller == known_as(near)
        assert (gw.line.order("link")[0].help or pytest.fail()).site == "East Clinic"
    async with running(0, help_map=raw, **kw) as (gw, _, _p):
        assert gw.line.distances and gw.line.distances.stated.help[0].name == "East Clinic"
    other = json.dumps(
        stated(help=[spot(0, name="General Hospital"), spot(1, name="Base")])
    ).encode()
    async with running(0, help_map=other, **kw) as (gw, _, _p):
        assert gw.line.distances and gw.line.distances.stated.help[0].name == "General Hospital"


PIDF = (
    "--b\r\nContent-Type: application/sdp\r\n\r\nv=0\r\n--b\r\nContent-Type: "
    'application/pidf+xml\r\n\r\n<gml:Point srsName="urn:ogc:def:crs:EPSG::4326"><gml:pos>'
    "{}</gml:pos></gml:Point>\r\n--b--"
)


def with_position(data: bytes, pos: str) -> bytes:
    head = data.split(b"\r\n\r\n")[0].decode().replace("text/plain", "multipart/mixed;boundary=b")
    lines = [x for x in head.split("\r\n") if not x.startswith("Content-Length")]
    body = PIDF.format(pos)
    lines += ["Geolocation: <cid:here@phone>", f"Content-Length: {len(body.encode())}"]
    return ("\r\n".join(lines) + "\r\n\r\n" + body).encode()


@sync
async def test_the_position_in_a_call_is_used_and_junk_in_its_place_is_not() -> None:
    raw = json.dumps(stated()).encode()
    async with running(0, stations={"link": 0}, help_map=raw) as (gw, _, _p):
        good = f"{LAT} {19 + 9 * KM}"
        junk = ["", "x y", "47.5", "1e9 1e9", "-999 0", "NaN NaN", "47.5 19.0" * 900, "² ²"]
        for n, pos in enumerate([good, *junk]):
            data = with_position(call(f"sip:p{n}@x", n, "sip:112@home", "near"), pos)
            gw.server.datagram_received(data, HOME)
        based = [c.help.based_on for c in gw.line.calls.values() if c.help]
        assert based[0] == "the phone's position"
        assert len(based) == 1 + len(junk) and gw.server.errors == 0
        assert set(based[1:7]) == {"the cell"}


def test_the_command_line_checks_the_map(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "map.json"
    file.write_text(json.dumps(stated()))
    argv = ["--next-hop", "127.0.0.1:5070", "--help-map", str(file)]
    assert HelpMap.model_validate_json(_config(argv).help_map).cells[0].station == "link"
    file.write_text('{"cells": []}')
    with pytest.raises(SystemExit):
        _config(argv)
    assert "the map cannot be used: cells" in capsys.readouterr().err
