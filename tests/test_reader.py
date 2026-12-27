"""The queue in front of the AI: it must never become the bottleneck it is meant to relieve."""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

from lifeline.line.core import Line, Read
from lifeline.line.reader import AnswerReader
from tests.fakes import KeywordAnswers


def waiting(n: int, words: str, line: Line | None = None, reader: Any = None) -> AnswerReader:
    line = line or Line(default_channels=0)
    reader = reader or AnswerReader(KeywordAnswers(), line)
    for i in range(n):
        line.request(f"c{i}", f"n{i}", "S", float(i))
        say(reader, f"n{i}", words)
    return reader


def say(reader: AnswerReader, caller: str, words: str) -> None:
    for d in reader.line.answer(caller, words, 0.0):
        if isinstance(d, Read):
            reader.submit(d)


def test_what_could_still_move_someone_up_is_read_first() -> None:
    line = Line(default_channels=0)
    reader = AnswerReader(KeywordAnswers(), line)
    said = {
        "claims": "1 please come",
        "other": "3 calling my sister",
        "hurt": "2 my leg",
        "gone": "we need somebody here",
        "unknown": "the water is up to the second floor",
    }
    for i, (who, words) in enumerate(said.items()):
        line.request(f"c{i}", who, "S", float(i))
        say(reader, who, words)
    line.leave("c3", 9.0)
    assert [d.caller for d in reader._next()] == ["unknown", "hurt", "other", "claims", "gone"]


def test_choosing_what_to_read_does_not_hold_up_the_gateway() -> None:
    reader = waiting(20_000, "my mother needs her medicine and we are at the school")
    start = time.perf_counter()
    batch = reader._next()
    assert time.perf_counter() - start < 0.25, "calls wait while this runs"
    assert [d.caller for d in batch] == [f"n{i}" for i in range(10)], "oldest first"


def test_requests_run_side_by_side_and_nothing_is_read_twice() -> None:
    class Slow(KeywordAnswers):
        def __init__(self) -> None:
            super().__init__()
            self.now = self.most = 0
            self.lock = threading.Lock()

        def read(self, answers: dict[str, str]) -> dict[str, Any]:
            with self.lock:
                self.now += 1
                self.most = max(self.most, self.now)
            time.sleep(0.1)
            with self.lock:
                self.now -= 1
            return super().read(answers)

    async def go() -> tuple[Slow, AnswerReader]:
        ai, line = Slow(), Line(default_channels=0)
        reader = waiting(120, "hello there", line, AnswerReader(ai, line, parallel=4))
        task = asyncio.create_task(reader.run())
        async with asyncio.timeout(10):
            while reader.pending:
                await asyncio.sleep(0.01)
        task.cancel()
        return ai, reader

    ai, reader = asyncio.run(go())
    assert ai.most == 4
    asked = [ref for r in ai.requests for ref in r]
    assert len(asked) == len(set(asked)) == reader.read == 120


def test_a_newer_answer_is_read_although_the_older_one_is_still_being_read() -> None:
    class Gate(KeywordAnswers):
        def __init__(self) -> None:
            super().__init__()
            self.open = threading.Event()

        def read(self, answers: dict[str, str]) -> dict[str, Any]:
            if "hello" in answers.values():
                self.open.wait(5)
            return super().read(answers)

    async def go() -> Line:
        ai, line = Gate(), Line(default_channels=0)
        reader = waiting(1, "hello", line, AnswerReader(ai, line, parallel=2))
        task = asyncio.create_task(reader.run())
        await asyncio.sleep(0.4)
        say(reader, "n0", "my son is choking")
        async with asyncio.timeout(5):
            while reader.pending:
                await asyncio.sleep(0.01)
        ai.open.set()
        await asyncio.sleep(0.2)
        task.cancel()
        return line

    line = asyncio.run(go())
    reading = line.callers["n0"].reading
    assert reading is not None and reading.life_at_risk == "yes", "the late result is ignored"
