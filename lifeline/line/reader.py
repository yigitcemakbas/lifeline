"""Feeds callers' answers to the AI and gives the result to the line.

The line never waits for the AI: an answer is placed at once by the option chosen and by danger
words, and moves again when it has been read. If a request fails, the words stay queued and are
tried again; the caller keeps the place the rules gave them.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from lifeline.line.core import Line, Read, danger_words
from lifeline.line.reading import MAX_BATCH, AnswerAI

log = logging.getLogger("lifeline.reader")

GATHER_S = 0.2  # answers arriving together go to the model together
MAX_BACKOFF_S = 30.0


class AnswerReader:
    def __init__(
        self,
        ai: AnswerAI,
        line: Line,
        clock: Callable[[], float] = time.time,
        on_change: Callable[[str], None] | None = None,
    ) -> None:
        self.ai = ai
        self.line = line
        self.clock = clock
        self.on_change = on_change
        self.pending: dict[str, Read] = {}  # by caller: only their latest words matter
        self.read = 0
        self.last_error = ""
        self._more = asyncio.Event()

    def submit(self, d: Read) -> None:
        self.pending[d.caller] = d
        self._more.set()

    async def run(self) -> None:
        failures = 0
        while True:
            await self._more.wait()
            if len(self.pending) < MAX_BATCH:
                await asyncio.sleep(GATHER_S)
            if await self._batch():
                failures = 0
            else:
                failures += 1
                await asyncio.sleep(min(MAX_BACKOFF_S, 2.0**failures))
            if not self.pending:
                self._more.clear()

    async def _batch(self) -> bool:
        # possible danger first, then oldest first
        batch = sorted(self.pending.values(), key=lambda d: not danger_words(d.words))[:MAX_BATCH]
        if not batch:
            return True
        try:
            got = await asyncio.to_thread(self.ai.read, {d.ref: d.words for d in batch})
        except Exception as e:  # noqa: BLE001 - any provider failure: keep the words, try again
            self.last_error = str(e)[:300]
            log.warning("could not read %d answer(s), will retry: %s", len(batch), self.last_error)
            return False
        for d in batch:
            if d.ref not in got:
                continue
            self.line.read(d.caller, d.revision, got[d.ref], self.clock())
            self.read += 1
            if self.pending.get(d.caller) is d:
                del self.pending[d.caller]
            if self.on_change:
                self.on_change(d.caller)
        missing = sum(d.ref not in got for d in batch)
        self.last_error = f"no result for {missing} of {len(batch)} answers" if missing else ""
        return not missing
