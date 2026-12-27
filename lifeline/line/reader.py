"""Feeds callers' answers to the AI and gives the result to the line.

The line never waits for the AI: an answer is placed at once by the option chosen and by danger
words, and moves again when it has been read. If the service fails, the words stay queued and are
tried again. If the model gives no result for one answer, that answer is tried alone a few times
and then left to the operator. Either way the caller keeps the place the rules gave them.

After an outage many answers may be unread at once. Several requests can then be under way
together, and the answers whose reading could still move someone up are read first.
"""

from __future__ import annotations

import asyncio
import heapq
import itertools
import logging
import time
from collections.abc import Callable

from lifeline.ai.groq import BadOutput
from lifeline.line.core import Line, Read
from lifeline.line.priority import Reading
from lifeline.line.reading import MAX_BATCH, AnswerAI

log = logging.getLogger("lifeline.reader")

GATHER_S = 0.2  # answers arriving together go to the model together
MAX_BACKOFF_S = 30.0
MAX_TRIES = 3  # per answer, the later ones by itself


class AnswerReader:
    def __init__(
        self,
        ai: AnswerAI,
        line: Line,
        clock: Callable[[], float] = time.time,
        on_change: Callable[[str], None] | None = None,
        parallel: int = 1,
    ) -> None:
        self.ai = ai
        self.line = line
        self.clock = clock
        self.on_change = on_change
        self.parallel = max(1, parallel)  # requests to the AI at the same time
        self.pending: dict[str, Read] = {}  # by caller: only their latest words matter
        self.reading: set[Read] = set()  # in a request that is under way
        self.tried: dict[str, int] = {}  # requests that gave no result for this answer
        self.read = 0
        self.unreadable = 0
        self.last_error = ""
        self._more = asyncio.Event()

    def submit(self, d: Read) -> None:
        if self.pending.get(d.caller) == d:
            return  # the same words, still to be read
        self.pending[d.caller] = d
        self.tried.pop(d.caller, None)
        self._more.set()

    async def run(self) -> None:
        await asyncio.gather(*(self._work() for _ in range(self.parallel)))

    async def _work(self) -> None:
        failures = 0
        while True:
            await self._more.wait()
            if len(self.pending) - len(self.reading) < MAX_BATCH:
                await asyncio.sleep(GATHER_S)
            batch = self._next()
            if not batch:
                self._more.clear()  # until something arrives or a request comes back
                continue
            self.reading.update(batch)
            try:
                worked = await self._batch(batch)
            finally:
                self.reading.difference_update(batch)
                if self.pending:
                    self._more.set()
            failures = 0 if worked else failures + 1
            if failures:
                await asyncio.sleep(min(MAX_BACKOFF_S, 2.0**failures))

    def _next(self) -> list[Read]:
        """The answers that matter most to the order, then oldest first. An answer that spoiled a
        request is tried again by itself, after everything new, so it cannot hold up or spoil the
        others."""
        free = [d for d in self.pending.values() if d not in self.reading]
        new = [d for d in free if d.caller not in self.tried]
        if new:
            return heapq.nsmallest(
                MAX_BATCH, new, key=lambda d: self.line.reading_matters(d.caller)
            )
        return list(itertools.islice(free, 1))

    async def _batch(self, batch: list[Read]) -> bool:
        """False if the service failed, which is worth waiting for. An answer that the model
        cannot handle is a different matter: waiting would only delay everyone else."""
        got: dict[str, Reading] = {}
        try:
            got = await asyncio.to_thread(self.ai.read, {d.ref: d.words for d in batch})
            self.last_error = ""
        except BadOutput as e:
            self.last_error = str(e)[:300]
        except Exception as e:  # noqa: BLE001 - any provider failure: keep the words, try again
            self.last_error = str(e)[:300]
            log.warning("could not read %d answer(s), will retry: %s", len(batch), self.last_error)
            return False
        for d in batch:
            current = self.pending.get(d.caller) is d
            if d.ref in got:
                self.line.read(d.caller, d.revision, got[d.ref], self.clock())
                self.read += 1
            elif not current:
                continue  # they have written again since
            else:
                self.tried[d.caller] = self.tried.get(d.caller, 0) + 1
                if self.tried[d.caller] < MAX_TRIES:
                    self.pending[d.caller] = self.pending.pop(d.caller)  # to the back
                    continue
                log.warning("no usable result for %s after %d tries", d.ref, MAX_TRIES)
                self.line.unreadable(d.caller, d.revision)
                self.unreadable += 1
            if current:
                del self.pending[d.caller]
                self.tried.pop(d.caller, None)
            if self.on_change:
                self.on_change(d.caller)
        return True
