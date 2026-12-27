"""Keeps places in line across a restart: who is owed a place, since when, and what they said;
and the calls in progress, whose channels are still taken.

Only what is needed to restore a place is stored, in one local SQLite file, and it is deleted
when the place expires. The words are personal and sometimes medical: protect the file like
call records.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from lifeline.line.core import Caller, Line
from lifeline.line.priority import Reading
from lifeline.models import SourceRole

log = logging.getLogger("lifeline.store")


class Talk(NamedTuple):
    id: str
    caller: str
    station: str
    connected: float
    invite: bytes
    host: str
    port: int
    branch: str
    responds: bool


class Store:
    def __init__(self, path: Path) -> None:
        try:
            self._open(path)
        except sqlite3.OperationalError:
            raise  # locked, or not writable: a mistake in the set-up, and the file is fine
        except sqlite3.DatabaseError:
            # Calls matter more than saved places: set the damaged file aside and start.
            aside = path.with_name(f"{path.name}.damaged-{int(time.time())}")
            self.db.close()
            path.rename(aside)
            log.error("%s is damaged; kept as %s, starting without saved places", path, aside)
            self._open(path)

    def _open(self, path: Path) -> None:
        if not path.exists():
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS place (caller TEXT PRIMARY KEY, role TEXT, since REAL,"
            " saved REAL, choice INTEGER, words TEXT, answered REAL, reading TEXT)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS talk (id TEXT PRIMARY KEY, caller TEXT, station TEXT,"
            " connected REAL, invite BLOB, host TEXT, port INTEGER, branch TEXT, responds INTEGER)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS station"
            " (station TEXT PRIMARY KEY, channels INTEGER, stated INTEGER)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS map (one INTEGER PRIMARY KEY, stated TEXT, body BLOB)"
        )
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS switch"
            " (one INTEGER PRIMARY KEY, active INTEGER, stated INTEGER)"
        )
        self.db.execute("CREATE TABLE IF NOT EXISTS alive (one INTEGER PRIMARY KEY, t REAL)")
        self.db.commit()

    def alive(self, now: float) -> None:
        self.db.execute("INSERT OR REPLACE INTO alive VALUES (1, ?)", (now,))
        self.db.commit()

    def save_station(self, station: str, channels: int, stated: int | None) -> None:
        """What the operator set while running, and the start option that it replaced."""
        self.db.execute(
            "INSERT OR REPLACE INTO station VALUES (?,?,?)", (station, channels, stated)
        )
        self.db.commit()

    def stations(self) -> list[tuple[str, int, int | None]]:
        return list(self.db.execute("SELECT * FROM station"))

    def save_active(self, active: bool, stated: bool) -> None:
        """Whether the operator switched the line on or off, and the start option it replaced."""
        self.db.execute("INSERT OR REPLACE INTO switch VALUES (1,?,?)", (active, stated))
        self.db.commit()

    def active(self) -> tuple[bool, bool] | None:
        row = self.db.execute("SELECT active, stated FROM switch").fetchone()
        return (bool(row[0]), bool(row[1])) if row else None

    def save_map(self, body: bytes, stated: str) -> None:
        """The map the operator sent while running, and the start option that it replaced."""
        self.db.execute("INSERT OR REPLACE INTO map VALUES (1,?,?)", (stated, body))
        self.db.commit()

    def map(self) -> tuple[str, bytes] | None:
        row: tuple[str, bytes] | None = self.db.execute("SELECT stated, body FROM map").fetchone()
        return row

    def save_talk(self, talk: Talk) -> None:
        self.db.execute("INSERT OR REPLACE INTO talk VALUES (?,?,?,?,?,?,?,?,?)", talk)
        self.db.commit()

    def drop_talk(self, call: str) -> None:
        self.db.execute("DELETE FROM talk WHERE id = ?", (call,))
        self.db.commit()

    def talks(self, now: float, within: float) -> list[Talk]:
        """Calls in progress when the gateway stopped. After a longer stop nobody can say which
        of them have ended meanwhile, so none is taken to be running."""
        row = self.db.execute("SELECT t FROM alive").fetchone()
        if row is None or now - row[0] > within:
            self.db.execute("DELETE FROM talk")
            self.db.commit()
        return [Talk(*r) for r in self.db.execute("SELECT * FROM talk")]

    def save(self, line: Line, callers: Iterable[str], now: float) -> None:
        """All in one transaction: thousands of separate ones would hold up the calls."""
        with self.db:
            for caller in callers:
                self._save(line, caller, now)

    def _save(self, line: Line, caller: str, now: float) -> None:
        p = line.callers.get(caller)
        if p is None or (p.left is not None and now - p.left > line.place):
            self.db.execute("DELETE FROM place WHERE caller = ?", (caller,))
        else:
            self.db.execute(
                "INSERT OR REPLACE INTO place VALUES (?,?,?,?,?,?,?,?)",
                (
                    caller,
                    p.role.value,
                    p.since,
                    now,
                    p.choice,
                    p.words,
                    p.answered_t,
                    p.reading.model_dump_json() if p.reading else None,
                ),
            )

    def restore(self, line: Line, now: float) -> int:
        """Bring back places that have not expired. Their calls are gone, so each caller counts
        as having just left: calling again returns them to their place."""
        self.db.execute("DELETE FROM place WHERE saved < ?", (now - line.place,))
        self.db.commit()
        n = 0
        for row in self.db.execute("SELECT * FROM place"):
            caller, role, since, saved, choice, words, answered, reading = row
            n += 1
            line.callers[caller] = Caller(
                id=caller,
                ref=line.new_ref(),
                role=SourceRole(role),
                since=since,
                left=saved,
                choice=choice,
                words=words,
                answered_t=answered,
                reading=Reading.model_validate_json(reading) if reading else None,
            )
        return n

    def expire(self, line: Line, now: float) -> None:
        self.db.execute("DELETE FROM place WHERE saved < ?", (now - line.place,))
        self.db.commit()
