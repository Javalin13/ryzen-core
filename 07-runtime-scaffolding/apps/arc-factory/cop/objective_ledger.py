"""Durable objective progress ledger; advisory only, no authority grants.
Only trusted execution adapters may submit observed evidence. No private inputs.
"""
import sqlite3
import time
import re

class Ledger:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=15)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS attempts (
            event TEXT PRIMARY KEY, objective TEXT NOT NULL, strategy TEXT NOT NULL,
            evidence TEXT NOT NULL, outcome TEXT NOT NULL, observed REAL NOT NULL)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS objective_idx ON attempts(objective, observed)")
        self.db.commit()

    def record(self, event, objective, strategy, evidence, outcome):
        # Caller must derive evidence digest and outcome from observed execution,
        # not model assertions. This API is not itself an attestation boundary.
        for value in (event, objective, strategy):
            if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", value):
                raise ValueError("invalid identifier")
        if not re.fullmatch(r"[a-f0-9]{64}", evidence):
            raise ValueError("invalid evidence digest")
        if outcome not in ("progress", "no_progress", "blocked"):
            raise ValueError("invalid outcome")
        row = (objective, strategy, evidence, outcome)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO attempts VALUES (?,?,?,?,?,?)",
                            (event, *row, time.time()))
            stored = self.db.execute("SELECT objective,strategy,evidence,outcome FROM attempts WHERE event=?", (event,)).fetchone()
            if stored != row:
                raise ValueError("conflicting event identity")

    def advise(self, objective, strategy):
        rows = self.db.execute("SELECT strategy,evidence,outcome FROM attempts WHERE objective=? ORDER BY observed DESC,rowid DESC", (objective,)).fetchall()
        failures = set()
        for prior, digest, outcome in rows:
            if outcome == "progress":
                break
            if prior == strategy:
                failures.add(digest)
        return {"change_strategy": len(failures)>=2,
                "distinct_nonprogress_evidence": len(failures),
                "advisory_only": True}

    def close(self):
        self.db.close()
