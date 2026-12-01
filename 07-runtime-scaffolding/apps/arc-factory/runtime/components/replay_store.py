"""Offline replay reservation, not a complete authenticated result protocol."""
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path


class ReplayStore:
    """Persist only ARC/profile/request identifiers; no prompts or replies.

    Require an explicit private state directory outside versioned source.
    A reservation is committed before dispatch; an uncertain attempt is not
    automatically retried. The ledger is not evidence of successful effects.
    """
    def __init__(self, state_path):
        path = Path(state_path)
        if not path.is_absolute():
            raise ValueError("state_path must be absolute")
        parent = path.parent
        if parent.resolve() != parent or not parent.is_dir():
            raise ValueError("state directory must exist and not be a symlink")
        info = parent.stat()
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError("private state directory (0700) required")
        # The caller must allocate this directory outside the checkout.
        if any((p / ".git").exists() for p in (parent, *parent.parents)):
            raise ValueError("state directory must be outside Git checkout")
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
            raise PermissionError("private regular state file (0600) required")
        self.path = str(path)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS replay_reservations (
                arc TEXT NOT NULL, profile TEXT NOT NULL, request_id TEXT NOT NULL,
                PRIMARY KEY (arc, profile, request_id)
            )""")

    def reserve(self, arc, profile, request_id):
        if not isinstance(request_id, str) or not request_id or len(request_id) > 256:
            raise ValueError("invalid request ID")
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            result = db.execute(
                "INSERT OR IGNORE INTO replay_reservations VALUES (?, ?, ?)",
                (arc, profile, request_id),
            )
            return result.rowcount == 1
