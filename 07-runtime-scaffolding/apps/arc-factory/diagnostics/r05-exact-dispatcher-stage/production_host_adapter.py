"""Bind the qualified native PRIME service/drain to production_maintenance.

No live CLI. A reviewed operator wrapper must supply real exclusive operational
writer and peer dependency gates, exact journal validation and an unprivileged
runtime import probe. These are deliberately not inferred from an empty cgroup.
"""
import hashlib


class ProductionHost:
    def __init__(self, *, service, make_drain, record, journal_check,
                 writer_gate, peer_gate, disabled, import_probe):
        for callback in (make_drain,record,journal_check,writer_gate,peer_gate,disabled,import_probe):
            if not callable(callback):
                raise TypeError('qualified host callback required')
        self.service=service
        self.make_drain=make_drain
        self.record=record
        self.journal_check=journal_check
        self.writer_gate=writer_gate
        self.peer_gate=peer_gate
        self.disabled=disabled
        self.import_probe=import_probe
        self.pid=service.original_pid
        self.ticks=service.original_ticks
        self.drain=make_drain(self.pid,self.ticks)
        self.before=None
        self.released=None
        self.journal=None

    def preflight(self,journal):
        self.journal_check(journal)
        self.journal=journal
        if not (self.disabled() is True and self.writer_gate('preflight') is True
                and self.peers_unchanged() is True):
            raise RuntimeError('maintenance boundary unqualified')
        if not self.original_running():
            raise RuntimeError('original PRIME identity changed')
        data,_=self.drain.status()
        if data['state']!='running' or not data['telegram_connected'] or data['active_work_count']!=0:
            raise RuntimeError('healthy idle PRIME required')

    def peers_unchanged(self):
        return self.peer_gate() is True

    def original_running(self):
        try:return self.service.identity(self.service.original_pid,self.service.original_ticks) is True
        except (OSError,ValueError,RuntimeError):return False

    def begin_drain(self):
        if self.drain.raw is not None:
            # Existing marker must still pass owned-byte verification in wait().
            return
        _,self.before=self.drain.status()
        self.drain.begin()
        self.record('drain_owned:'+hashlib.sha256(self.drain.raw).hexdigest())

    def drained(self):
        if self.drain.raw is None:return False
        return self.drain.wait('draining',idle=True,owned=True,after=self.before)

    def stop_prime(self):
        if self.drain.raw is None or self.drained() is not True:
            raise RuntimeError('owned idle drain not confirmed at stop boundary')
        if not (self.drain.identity() is True and self.peers_unchanged() is True
                and self.writer_gate('before_stop') is True and self.disabled() is True):
            raise RuntimeError('stop boundary moved')
        data,_=self.drain.status()
        if data['state']!='draining' or data['active_work_count']!=0:
            raise RuntimeError('work remains')
        self.service.stop()

    def exclusive_stopped(self):
        return (self.service.stopped() is True and self.peers_unchanged() is True
                and self.writer_gate('stopped') is True and self.disabled() is True)

    def imports_qualified(self,state):
        return self.exclusive_stopped() is True and self.import_probe(state) is True

    def start_prime(self):
        if not self.exclusive_stopped():
            raise RuntimeError('startup boundary not qualified')
        old=(self.pid,self.ticks)
        owned=self.drain.raw
        if owned is None:raise RuntimeError('owned drain required during start')
        self.service.start()
        self.pid,self.ticks=self.service.await_new_identity()
        if (self.pid,self.ticks)==old:
            raise RuntimeError('previous process identity reused')
        # Bind the actual new process before native status polling. Even a failed
        # poll must not leave the adapter targeting the old stopped process.
        self.drain=self.make_drain(self.pid,self.ticks)
        self.drain.raw=owned
        self.service.await_native_status(self.pid,self.ticks)

    def drained_health(self,state):
        return (self.disabled() is True and self.drain.raw is not None
                and self.drain.wait('draining',idle=True,owned=True,after=self.before))

    def end_drain(self):
        if self.drain.raw is None:return
        _,self.released=self.drain.status()
        self.drain.clear()

    def serving_health(self,state):
        return (self.disabled() is True and self.drain.raw is None
                and self.drain.wait('running',after=self.released,samples=1))
