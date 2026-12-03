"""Source-only availability operation; no transport, credentials or live activation.
Call only from an authenticated, authorized VIOLET service operation. The host
supplies the existing protected Owner-binding/consent resolver and native send.
The caller must validate the service identity and protect the private ledger.
"""
import asyncio
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

EVENT = "service-availability-v1"
MESSAGE = "I’m available again. Whenever you’re ready, we can continue our work. — VIOLET"


async def notify_once(ledger, resolve_recipient, native_send):
    """Return sanitized disposition only. No caller-supplied recipient or text.

    resolve_recipient() returns the current bound recipient only if the existing
    host authorization and applicable consent allow this notification, else None.
    native_send(recipient, text) is async and returns True only for an explicitly
    confirmed Telegram acceptance. Any other response is treated as uncertain.
    The host must enforce recipient authorization at delivery, including revocation.
    """
    with closing(sqlite3.connect(ledger, timeout=5)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS availability_delivery (event TEXT PRIMARY KEY, state TEXT NOT NULL)")
        db.commit()
        prior = db.execute("SELECT state FROM availability_delivery WHERE event=?", (EVENT,)).fetchone()
        if prior:
            return {"sending": "uncertain", "sent": "already_sent", "uncertain": "uncertain", "not_sent": "not_sent"}[prior[0]]
        recipient = resolve_recipient()
        if recipient is None:
            return "not_authorized"
        with db:
            claim = db.execute("INSERT OR IGNORE INTO availability_delivery VALUES (?, 'sending')", (EVENT,))
        if claim.rowcount != 1:
            return "already_claimed"
        state = "uncertain"
        try:
            if resolve_recipient() != recipient:
                state = "not_sent"
            elif await native_send(recipient, MESSAGE) is True:
                state = "sent"
        finally:
            with db:
                db.execute("UPDATE availability_delivery SET state=? WHERE event=? AND state='sending'", (state, EVENT))
        return state


async def selftest():
    calls = []
    async def accept(recipient, text):
        calls.append((recipient, text))
        return True
    async def ambiguous(recipient, text):
        calls.append((recipient, text))
        return None
    async def fail(recipient, text):
        calls.append((recipient, text))
        raise TimeoutError()
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        assert await notify_once(p/'denied.db', lambda: None, accept) == 'not_authorized'
        assert not calls
        assert await notify_once(p/'ok.db', lambda: 'synthetic-owner', accept) == 'sent'
        assert await notify_once(p/'ok.db', lambda: 'synthetic-owner', accept) == 'already_sent'
        assert len(calls) == 1
        assert await notify_once(p/'unknown.db', lambda: 'synthetic-owner', ambiguous) == 'uncertain'
        assert await notify_once(p/'unknown.db', lambda: 'synthetic-owner', accept) == 'uncertain'
        assert len(calls) == 2
        identities = iter(('synthetic-owner', None))
        assert await notify_once(p/'revoked.db', lambda: next(identities), accept) == 'not_sent'
        assert len(calls) == 2
        try:
            await notify_once(p/'timeout.db', lambda: 'synthetic-owner', fail)
        except TimeoutError:
            pass
        else:
            raise AssertionError('timeout should propagate')
        assert await notify_once(p/'timeout.db', lambda: 'synthetic-owner', accept) == 'uncertain'
        assert len(calls) == 3
        results = await asyncio.gather(*(notify_once(p/'race.db', lambda: 'synthetic-owner', accept) for _ in range(3)))
        assert results.count('sent') == 1 and len(calls) == 4
    print('PASS: consent denial, confirmed send, duplicate suppression, ambiguous result, revocation, timeout recovery, concurrent invocation (synthetic only)')


if __name__ == '__main__':
    asyncio.run(selftest())
