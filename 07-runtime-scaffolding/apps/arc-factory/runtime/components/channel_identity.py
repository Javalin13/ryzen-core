"""Candidate multi-account identity registry for one ARC.

The adapter must pass transport-authenticated identities, never model text.
The trusted provisioner seeds the existing principal and supplies a private,
ARC-scoped SQLite database. No channel routing, OAuth, or deployment here.
"""
import hashlib
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager


def identity(channel, actor):
    if not isinstance(channel, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", channel):
        raise ValueError("invalid channel")
    if not isinstance(actor, str) or not actor or len(actor) > 256 or not actor.isprintable():
        raise ValueError("invalid authenticated actor")
    return channel, actor


def bind_verified_native_owner(db, actor, founder, arc_id, profile):
    """Trusted provisioner only: exact verified identities, already-open real native store.

    The caller must independently verify authorization, effective installed adapter,
    service identity, database path/ownership/mode and protected backup. Never call
    from model tools, public ingress or an unverified request. No DB creation here.
    """
    for value in (actor, founder):
        if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", value):
            raise ValueError("invalid transport identity")
    if actor == founder:
        raise PermissionError("Founder excluded from Owner admission")
    for value in (arc_id, profile):
        if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value):
            raise ValueError("invalid ARC/profile")
    expected = ["slot", "actor", "founder", "expires", "arc_id", "profile", "state"]
    if [r[1] for r in db.execute("PRAGMA table_info(enrollment)")] != expected:
        raise ValueError("native admission schema mismatch")
    query = ("SELECT 1 FROM enrollment WHERE slot=1 AND actor=? "
             "AND founder=? AND arc_id=? AND profile=? AND state='bound'")
    params = (actor, founder, arc_id, profile)
    if db.in_transaction:
        raise ValueError("unexpected existing transaction")
    db.execute("BEGIN IMMEDIATE")
    try:
        count = db.execute("SELECT COUNT(*) FROM enrollment").fetchone()[0]
        if count:
            if count != 1 or not db.execute(query, params).fetchone():
                raise PermissionError("conflicting or non-active enrollment")
            result = "already_bound"
        else:
            db.execute("INSERT INTO enrollment(slot,actor,founder,expires,arc_id,profile,state) "
                       "VALUES(1,?,?,?,?,?,'bound')",
                       (actor, founder, int(time.time()), arc_id, profile))
            result = "bound"
        if not db.execute(query, params).fetchone():
            raise RuntimeError("native binding verification failed")
        db.commit()
        return result
    except BaseException:
        db.rollback()
        raise


class ChannelIdentity:
    def __init__(self, db, clock=time.time):
        self.db, self.clock = db, clock
        db.executescript("""
        CREATE TABLE IF NOT EXISTS channel_identity (
            channel TEXT NOT NULL, actor TEXT NOT NULL,
            principal TEXT NOT NULL, role TEXT NOT NULL,
            primary_link INTEGER NOT NULL CHECK(primary_link IN (0,1)),
            active INTEGER NOT NULL CHECK(active IN (0,1)),
            PRIMARY KEY(channel, actor)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_primary_per_principal
            ON channel_identity(principal) WHERE primary_link=1;
        CREATE TABLE IF NOT EXISTS channel_invitation (
            digest TEXT PRIMARY KEY, principal TEXT NOT NULL, role TEXT NOT NULL,
            issuer_channel TEXT NOT NULL, issuer_actor TEXT NOT NULL,
            target_channel TEXT NOT NULL, target_actor TEXT NOT NULL,
            expires INTEGER NOT NULL
        );
        """)

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def seed(self, channel, actor, principal, role):
        """Provisioner-only migration/initial binding, never a model tool."""
        channel, actor = identity(channel, actor)
        if role not in ("owner", "founder", "authorized_user") or not isinstance(principal, str) or not principal:
            raise ValueError("invalid principal")
        with self.transaction():
            self.db.execute("INSERT INTO channel_identity VALUES (?,?,?,?,1,1)",
                            (channel, actor, principal, role))

    def resolve(self, channel, actor):
        row = self.db.execute(
            "SELECT principal,role FROM channel_identity WHERE channel=? AND actor=? AND active=1",
            identity(channel, actor)).fetchone()
        return tuple(row) if row else None

    def issue(self, issuer, target, ttl=300):
        """A trusted existing identity approves one exact additional identity."""
        issuer, target = identity(*issuer), identity(*target)
        if type(ttl) is not int or not 1 <= ttl <= 900 or issuer == target:
            raise ValueError("invalid invitation")
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        with self.transaction():
            grant = self.resolve(*issuer)
            if grant is None or self.db.execute(
                "SELECT 1 FROM channel_identity WHERE channel=? AND actor=?", target).fetchone():
                raise PermissionError("untrusted issuer or reserved target")
            self.db.execute("DELETE FROM channel_invitation WHERE expires<=?", (int(self.clock()),))
            pending = self.db.execute(
                "SELECT principal,role FROM channel_invitation WHERE target_channel=? AND target_actor=?",
                target).fetchone()
            if pending and tuple(pending) != grant:
                raise PermissionError("target reserved by another principal")
            self.db.execute("DELETE FROM channel_invitation WHERE target_channel=? AND target_actor=?", target)
            self.db.execute("INSERT INTO channel_invitation VALUES (?,?,?,?,?,?,?,?)",
                            (digest, *grant, *issuer, *target, int(self.clock()) + ttl))
        return token

    def claim(self, target, token):
        """Call only from the independently authenticated target transport."""
        target = identity(*target)
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return False
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        with self.transaction():
            row = self.db.execute(
                "SELECT principal,role,issuer_channel,issuer_actor FROM channel_invitation "
                "WHERE digest=? AND target_channel=? AND target_actor=? AND expires>?",
                (digest, *target, int(self.clock()))).fetchone()
            if not row or self.resolve(row[2], row[3]) != tuple(row[:2]):
                return False
            if self.db.execute("SELECT 1 FROM channel_identity WHERE channel=? AND actor=?", target).fetchone():
                return False
            self.db.execute("INSERT INTO channel_identity VALUES (?,?,?,?,0,1)", (*target, *row[:2]))
            self.db.execute("DELETE FROM channel_invitation WHERE digest=?", (digest,))
            return True

    def revoke(self, issuer, target):
        """An active identity can revoke a secondary alias of its own principal."""
        issuer, target = identity(*issuer), identity(*target)
        with self.transaction():
            grant = self.resolve(*issuer)
            if not grant or grant != self.resolve(*target):
                return False
            changed = self.db.execute(
                "UPDATE channel_identity SET active=0 WHERE channel=? AND actor=? AND primary_link=0 AND active=1",
                target).rowcount
            if changed:
                self.db.execute("DELETE FROM channel_invitation WHERE issuer_channel=? AND issuer_actor=?", target)
            return changed == 1


def self_test():
    db = sqlite3.connect(":memory:")
    now = [100]
    reg = ChannelIdentity(db, lambda: now[0])
    owner, founder, alias = ("telegram", "101"), ("telegram", "202"), ("telegram", "303")
    reg.seed(*owner, "owner-principal", "owner")
    reg.seed(*founder, "founder-principal", "founder")
    assert reg.resolve(*alias) is None
    try:
        reg.issue(alias, ("telegram", "404"))
    except PermissionError:
        pass
    else:
        raise AssertionError("unknown issuer accepted")
    token = reg.issue(owner, alias)
    assert not reg.claim(founder, token)
    assert not reg.claim(("telegram", "404"), token)
    assert reg.claim(alias, token)
    assert not reg.claim(alias, token)
    assert reg.resolve(*alias) == reg.resolve(*owner)
    assert not reg.revoke(founder, alias)
    assert not reg.revoke(alias, owner)
    extra = ("telegram", "505")
    pending = reg.issue(alias, extra)
    assert reg.revoke(owner, alias)
    assert reg.resolve(*alias) is None and reg.resolve(*owner) is not None
    assert not reg.claim(extra, pending)
    expires = reg.issue(owner, extra, ttl=1)
    now[0] += 1
    assert not reg.claim(extra, expires)
    db.close()
    print("PASS: channel identity candidate self-test")


if __name__ == "__main__":
    self_test()
