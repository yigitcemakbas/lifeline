"""Keeps places in line across a restart: who is owed a place, since when, and what they said.

Only what is needed to restore a place is stored, in one local SQLite file, and it is deleted
when the place expires. The words are personal and sometimes medical: protect the file like
call records.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from lifeline.line.core import Caller, Line
from lifeline.line.priority import Reading
from lifeline.models import SourceRole


class Store:
    def __init__(self, path: Path) -> None:
        if not path.exists():
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS place (caller TEXT PRIMARY KEY, role TEXT, since REAL,"
            " saved REAL, choice INTEGER, words TEXT, answered REAL, reading TEXT)"
        )
        self.db.commit()

    def save(self, line: Line, caller: str, now: float) -> None:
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
        self.db.commit()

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
