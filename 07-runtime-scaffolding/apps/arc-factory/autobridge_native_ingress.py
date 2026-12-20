"""AutoWake handoff for the existing master bridge; review candidate, not an installer.

Call only from a reviewed host-owned ingress shared by manual and automatic
Consume. Host supplies real authorization, verified Git observations, a pinned
mission staging function and the existing native admission function. Never turn
a Git notification into a synthetic Founder message. No model or network loop.
"""
from contextlib import closing
from dataclasses import dataclass
import json
import hashlib
import re
import subprocess
import time

from master_alignment_guard import capture, _git, _head
from mission_publication_gate import approved_origin

from autobridge_wake import ConsumeWake, DirectiveRevision, WakeClaims, validate_consume_wake


@dataclass(frozen=True)
class PinnedMission:
    digest: str
    base: str
    blob: str
    cycle: str


@dataclass(frozen=True)
class VerifiedRemoteReceipt:
    mission: PinnedMission
    observed_main: str
    reported_disposition: str
    current_instruction: bool



@dataclass(frozen=True)
class QualificationPlan:
    """Immutable, ordered, exactly-two-distinct-directive authorization."""
    cycles: tuple
    predecessor: tuple | None = None
    amended_b: tuple | None = None

    def __post_init__(self):
        if (type(self.cycles) is not tuple or len(self.cycles) != 2
                or any(type(c) is not tuple or len(c) != 2
                       or not isinstance(c[0], str) or not re.fullmatch(r'[a-f0-9]{40}', c[0])
                       or not isinstance(c[1], str) or not re.fullmatch(r'[a-f0-9]{64}', c[1])
                       for c in self.cycles)
                or self.cycles[0][0] == self.cycles[1][0]
                or self.cycles[0][1] == self.cycles[1][1]):
            raise ValueError('exactly two distinct reviewed directive blobs and active digests required')
        if self.predecessor is not None and (
                type(self.predecessor) is not tuple or len(self.predecessor) != 2
                or not isinstance(self.predecessor[0], str)
                or not re.fullmatch(r'[a-f0-9]{64}', self.predecessor[0])
                or not isinstance(self.predecessor[1], str)
                or not re.fullmatch(r'[a-f0-9]{40}', self.predecessor[1])):
            raise ValueError('exact failed predecessor plan and receipt required')
        if self.amended_b is not None and (
                self.predecessor is None or type(self.amended_b) is not tuple
                or len(self.amended_b)!=2 or not isinstance(self.amended_b[0],str)
                or not re.fullmatch(r'[a-f0-9]{40}',self.amended_b[0])
                or not isinstance(self.amended_b[1],str)
                or not re.fullmatch(r'[a-f0-9]{64}',self.amended_b[1])
                or any(self.amended_b[0]==b or self.amended_b[1]==d for b,d in self.cycles)):
            raise ValueError('distinct amended remaining B directive required')

    def at(self,ordinal):
        return self.amended_b if ordinal==1 and self.amended_b is not None else self.cycles[ordinal]


    @property
    def identity(self):
        payload = ('R05-two-cycle-v1', self.cycles) if self.predecessor is None else (
            'R05-two-cycle-recovery-v2', self.predecessor, self.cycles)
        return hashlib.sha256(json.dumps(payload,
                            separators=(',', ':')).encode()).hexdigest()


@dataclass(frozen=True)
class SignedQualificationPlan(QualificationPlan):
    """One additional bounded namespace, only after the completed R2 program.

    No legacy acceptance may satisfy this program. The key fingerprint is
    part of the immutable plan identity, not supplied by an envelope.
    """
    key_id: str = ""

    def __post_init__(self):
        super().__post_init__()
        if (self.predecessor is not None or self.amended_b is not None
                or not isinstance(self.key_id, str)
                or re.fullmatch(r"[a-f0-9]{64}",self.key_id) is None):
            raise ValueError("signed program requires a pinned LUX key and fresh cycles")

    @property
    def identity(self):
        payload=("R05-lux-native-two-cycle-v1",R2_PLAN,self.key_id,self.cycles)
        return hashlib.sha256(json.dumps(payload,separators=(",",":")).encode()).hexdigest()


@dataclass(frozen=True)
class QualificationAcceptance:
    """Host-authenticated independent decision; never inferred from a receipt."""
    cycle: str
    base: str
    blob: str
    digest: str
    receipt: str
    decision: str

    def __post_init__(self):
        fields = ((self.cycle, r'mission-[a-f0-9]{32}'), (self.base, r'[a-f0-9]{40}'),
                  (self.blob, r'[a-f0-9]{40}'), (self.digest, r'[a-f0-9]{64}'),
                  (self.receipt, r'[a-f0-9]{40}'))
        if (any(not isinstance(v, str) or not re.fullmatch(p, v) for v,p in fields)
                or self.decision not in ('accepted','rejected')):
            raise ValueError('invalid independent qualification decision')

# This remediation is deliberately scoped to the one actual R2-A mission.
R2_PLAN = '9481290042f86a354d0096a4d0d8b0bfb89ee0c1478714038e400a73870da7de'
R2_A = ('mission-8e256d00f92f4b039e1126d168b2b47c',
        '2d28935ff7ee1eac35a331b8099559d0620c9ba0',
        '739caeacc6ff0b3abcacc5a680a0c7bd470ce088',
        '0951d61a7c08ee9c47b5ea730f19d1fa48913536884fa77dd9ed11d21c16b272',
        'e1d31e0902dc215aa83da6f4e373786154c9a7d3')


# Existing canonical historical B receipt; no new authority arises from it.
R2_B = ('mission-942479fad45b4ff2a6bc195bf8d1a5ec',
        '846ccd09cafe3f9ccca49b6643c4100ca40c2960',
        'eba7ee8b0ae0bc0ffe1624d7d7d587c38035f71d',
        '671952d1fb9433d6b2d528ce5914fc818ca4cba4ef82be0e0d5e5658d326909b',
        'd92dbb45f734168e867728135f2f95932423adbe')
R2_A_EVIDENCE = '7c6618429a95b45f7c1dd40cb246a7cad33719b220c7408e08accace017ffd30'


@dataclass(frozen=True)
class EvidenceAdjudication(QualificationAcceptance):
    evidence_sha256: str

    def __post_init__(self):
        super().__post_init__()
        if not isinstance(self.evidence_sha256,str) or not re.fullmatch(r'[a-f0-9]{64}',self.evidence_sha256):
            raise ValueError('independent evidence digest required')

    def identity_tuple(self):
        return self.cycle,self.base,self.blob,self.digest,self.receipt


def _active_at(repo, commit, blob, extract_active):
    """Read actual Git bytes, with the installed host's active-task parser."""
    if not re.fullmatch(r"[a-f0-9]{40}", commit) or not re.fullmatch(r"[a-f0-9]{40}", blob):
        raise ValueError("invalid pinned Git identity")
    actual = _git(repo, "rev-parse", commit + ":TO_PRIME.md").decode("ascii").strip()
    if actual != blob:
        raise ValueError("directive blob does not match commit")
    raw = _git(repo, "cat-file", "blob", blob)
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if digest != blob:
        raise ValueError("directive bytes do not match object")
    active = extract_active(raw)
    if not isinstance(active, str) or not active.strip() or len(active) > 16000:
        raise ValueError("invalid active directive")
    return hashlib.sha256(active.encode("utf-8")).hexdigest()


def observe_master_wake(repo, wake, *, authenticated, approved_blob, extract_active):
    """Trusted host only: turn a wake hint into independently observed Git facts.

    approved_blob must come from an existing, currently valid host authorization
    for the exact bounded operation, never from the wake, model or publication
    mode. The installed host supplies its actual active-task parser. No scope or
    authority is granted here. Manual ingress uses wake=None after authentication;
    automatic ingress supplies the authenticated envelope. No write to GitHub.
    """
    if authenticated is not True:
        raise PermissionError("unauthenticated master ingress")
    if not isinstance(approved_blob, str) or not re.fullmatch(r"[a-f0-9]{40}", approved_blob):
        raise PermissionError("exact reviewed directive authorization required")
    if wake is not None and (
            not isinstance(wake, ConsumeWake)
            or (wake.repository, wake.lane) != ("Javalin13/ryzen-core", "master")
            or not re.fullmatch(r"[a-f0-9]{40}", wake.commit)
            or not re.fullmatch(r"[a-f0-9]{40}", wake.blob)):
        raise ValueError("invalid wake envelope")
    if not approved_origin(repo):
        raise PermissionError("unexpected master origin")
    snap = capture(repo)
    blob = dict(snap.blobs)["TO_PRIME.md"]
    if blob != approved_blob:
        raise PermissionError("current directive not within reviewed authorization")
    digest = _active_at(repo, snap.head, blob, extract_active)
    current = DirectiveRevision(snap.head, blob, digest)
    if wake is None:
        wake = ConsumeWake("Javalin13/ryzen-core", "master", snap.head, blob)
    _git(repo, "merge-base", "--is-ancestor", wake.commit, current.commit)
    observed = _active_at(repo, wake.commit, wake.blob, extract_active)
    if observed != digest:
        raise ValueError("wake directive has been superseded")
    if _head(repo) != snap.head:
        raise RuntimeError("remote moved during wake observation")
    return wake, current, observed


class NativeWakeClaims(WakeClaims):
    """One active mission across different digests in this master lane.

    Use a dedicated protected SQLite database; both native entry paths must
    share it. No retry after dispatch begins without verified reconciliation.
    """
    def __init__(self, path):
        super().__init__(path)
        with closing(self._connect()) as db, db:
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS wake_one_active
                ON wake_claims((1)) WHERE state != 'receipted'""")
            db.execute("""CREATE TABLE IF NOT EXISTS wake_missions (
                digest TEXT PRIMARY KEY, cycle TEXT NOT NULL UNIQUE)""")
            # Same durable SQLite database and transaction as native claims.
            # One immutable program; no auto-reset or second program after stop.
            db.execute("""CREATE TABLE IF NOT EXISTS wake_qualification (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                plan_id TEXT NOT NULL, state TEXT NOT NULL
                    CHECK(state IN ('running','failed','complete')),
                reason TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS wake_qualification_slots (
                ordinal INTEGER PRIMARY KEY CHECK(ordinal IN (0,1)),
                digest TEXT NOT NULL UNIQUE,
                disposition TEXT, current_instruction INTEGER,
                decision TEXT CHECK(decision IN ('accepted','rejected')))""")
            db.execute("""CREATE TABLE IF NOT EXISTS wake_qualification_r2 (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                plan_id TEXT NOT NULL, state TEXT NOT NULL
                    CHECK(state IN ('running','failed','complete')),
                reason TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS wake_qualification_slots_r2 (
                ordinal INTEGER PRIMARY KEY CHECK(ordinal IN (0,1)),
                digest TEXT NOT NULL UNIQUE,
                disposition TEXT, current_instruction INTEGER,
                decision TEXT CHECK(decision IN ('accepted','rejected')))""")
            # Append a separate adjudication ledger; fail-stopped R2 and both
            # historical dispositions are never rewritten. No new program.
            db.execute("""CREATE TABLE IF NOT EXISTS wake_r2_resolution (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                plan_id TEXT NOT NULL, b_blob TEXT NOT NULL, b_digest TEXT NOT NULL,
                a_evidence TEXT NOT NULL, state TEXT NOT NULL
                    CHECK(state IN ('running','awaiting_b','complete','failed')),
                reason TEXT, b_evidence TEXT, b_decision TEXT
                    CHECK(b_decision IN ('accepted','rejected')))""")
            # One additional immutable program; all legacy tables remain intact.
            db.execute("""CREATE TABLE IF NOT EXISTS wake_qualification_lux (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                plan_id TEXT NOT NULL, state TEXT NOT NULL
                    CHECK(state IN ('running','failed','complete')), reason TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS wake_qualification_slots_lux (
                ordinal INTEGER PRIMARY KEY CHECK(ordinal IN (0,1)),
                digest TEXT NOT NULL UNIQUE,
                disposition TEXT,current_instruction INTEGER,
                decision TEXT CHECK(decision IN ('accepted','rejected')))""")
            db.execute("""CREATE TABLE IF NOT EXISTS wake_lux_signed_decisions (
                ordinal INTEGER PRIMARY KEY CHECK(ordinal IN (0,1)),
                plan_id TEXT NOT NULL, digest TEXT NOT NULL UNIQUE,
                nonce TEXT NOT NULL UNIQUE, envelope_sha256 TEXT NOT NULL UNIQUE,
                grant_sha256 TEXT NOT NULL, evidence_sha256 TEXT NOT NULL,
                decision TEXT NOT NULL CHECK(decision IN ('accepted','rejected')),
                accepted_at INTEGER NOT NULL, grant_bytes BLOB NOT NULL,
                envelope_bytes BLOB NOT NULL, public_der BLOB NOT NULL)""")



    # Fixed SQL identifiers only, never interpolated from policy.
    _PRIMARY = ('wake_qualification', 'wake_qualification_slots')
    _RECOVERY = ('wake_qualification_r2', 'wake_qualification_slots_r2')
    _SIGNED = ('wake_qualification_lux', 'wake_qualification_slots_lux')

    @classmethod
    def _tables(cls, plan):
        if isinstance(plan,SignedQualificationPlan): return cls._SIGNED
        return cls._PRIMARY if plan.predecessor is None else cls._RECOVERY

    def _slot(self, db, digest):
        matches = []
        for program, slots in (self._PRIMARY, self._RECOVERY, self._SIGNED):
            row = db.execute(f"SELECT ordinal FROM {slots} WHERE digest=?", (digest,)).fetchone()
            if row:
                if db.execute(f"SELECT 1 FROM {program} WHERE singleton=1").fetchone() is None:
                    raise RuntimeError('orphan qualification slot')
                matches.append((program, slots, row[0]))
        if len(matches) > 1:
            raise RuntimeError('claim crosses qualification programs')
        return matches[0] if matches else None

    def _predecessor_gate(self, db, plan):
        # Recovery is deliberately one additional program, not a reset/retry mechanism.
        # The old program and all of its slots remain untouched forever.
        program = db.execute("SELECT plan_id,state,reason FROM wake_qualification WHERE singleton=1").fetchone()
        if program != (plan.predecessor[0], 'failed', 'non_green_or_historical_receipt'):
            raise PermissionError('exact failed predecessor required')
        rows = db.execute("""SELECT s.ordinal,s.disposition,s.current_instruction,s.decision,
            c.state,c.receipt,c.admitted_blob,c.digest
            FROM wake_qualification_slots s JOIN wake_claims c USING(digest)
            JOIN wake_missions m USING(digest) ORDER BY s.ordinal""").fetchall()
        if (len(rows)!=1 or rows[0][:6] != (0,'AMBER',1,None,'receipted',plan.predecessor[1])
                or db.execute("SELECT COUNT(*) FROM wake_qualification_slots").fetchone()[0]!=1):
            raise PermissionError('recovery requires exactly one current closed AMBER predecessor')
        if any(blob == rows[0][6] or digest == rows[0][7] for blob,digest in plan.cycles):
            raise PermissionError('predecessor replay denied')

    def _resolution(self, db):
        return db.execute("""SELECT plan_id,b_blob,b_digest,a_evidence,state,reason,b_evidence,b_decision
                             FROM wake_r2_resolution WHERE singleton=1""").fetchone()

    def _r2_a_gate(self,db,plan):
        if plan.identity!=R2_PLAN or plan.amended_b is None:
            raise PermissionError('only the exact founder-approved R2 remaining slot')
        self._predecessor_gate(db,plan)
        p=db.execute("SELECT plan_id,state,reason FROM wake_qualification_r2 WHERE singleton=1").fetchone()
        if p!=(R2_PLAN,'failed','non_green_or_historical_receipt'):
            raise PermissionError('original R2 fail-stop must remain preserved')
        a=db.execute("""SELECT m.cycle,c.admitted_commit,c.admitted_blob,c.digest,c.receipt,
            c.state,s.disposition,s.current_instruction,s.decision
            FROM wake_qualification_slots_r2 s JOIN wake_claims c USING(digest)
            JOIN wake_missions m USING(digest) WHERE s.ordinal=0""").fetchone()
        if a!=(*R2_A,'receipted','AMBER',1,None):
            raise PermissionError('exact closed current AMBER R2-A required')

    def adjudicate(self,plan,decision):
        """Trusted host conveys independent proof, not a model disposition.
        Exactly the already spent R2-A slot and one successor B may be adjudicated.
        The root-controlled policy is the authority boundary.
        """
        if not isinstance(decision,EvidenceAdjudication):
            raise PermissionError('independent evidence adjudication required')
        with closing(self._connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            self._r2_a_gate(db,plan)
            r=self._resolution(db)
            if decision.identity_tuple()==R2_A:
                if decision.decision!='accepted':
                    raise PermissionError('no continuation authorized')
                if r:
                    if r[:4]!=(R2_PLAN,*plan.amended_b,decision.evidence_sha256):
                        raise PermissionError('adjudication cannot be rewritten')
                    return True
                if db.execute("SELECT COUNT(*) FROM wake_qualification_slots_r2").fetchone()!=(1,):
                    raise PermissionError('remaining slot is not fresh')
                if db.execute("SELECT 1 FROM wake_claims WHERE state!='receipted' OR digest=? OR admitted_blob=?",
                              (plan.amended_b[1],plan.amended_b[0])).fetchone():
                    raise PermissionError('active claim or amended B replay')
                db.execute("INSERT INTO wake_r2_resolution VALUES (1,?,?,?,?,'running',NULL,NULL,NULL)",
                           (R2_PLAN,*plan.amended_b,decision.evidence_sha256))
                return True
            if r is None or r[:3]!=(R2_PLAN,*plan.amended_b):
                raise PermissionError('A adjudication absent or differs')
            b=db.execute("""SELECT m.cycle,c.admitted_commit,c.admitted_blob,c.digest,c.receipt,
                c.state,s.disposition,s.current_instruction,s.decision
                FROM wake_qualification_slots_r2 s JOIN wake_claims c USING(digest)
                JOIN wake_missions m USING(digest) WHERE s.ordinal=1""").fetchone()
            if b is None or b[:5]!=decision.identity_tuple() or b[2:4]!=plan.amended_b or b[5]!='receipted':
                raise PermissionError('B evidence is not correlated to remaining claim')
            if r[7] is not None:
                if r[6:]!=(decision.evidence_sha256,decision.decision):
                    raise PermissionError('B adjudication cannot be rewritten')
                return r[7]=='accepted'
            if r[4]!='awaiting_b' or b[6] not in ('GREEN','AMBER') or b[7:]!=(1,None):
                raise PermissionError('B is not eligible for independent adjudication')
            accepted=decision.decision=='accepted'
            db.execute("""UPDATE wake_r2_resolution SET state=?,reason=?,b_evidence=?,b_decision=?
                WHERE singleton=1 AND state='awaiting_b'""",
                ('complete' if accepted else 'failed',None if accepted else 'independent_rejection',
                 decision.evidence_sha256,decision.decision))
            return accepted

    def _resolution_position(self,db,plan,r,rows):
        self._r2_a_gate(db,plan)
        if r is None or r[:3]!=(R2_PLAN,*plan.amended_b):
            raise PermissionError('reviewed amended B requires durable A adjudication')
        if not rows or rows[0]!=(0,R2_A[3],None) or len(rows)>2:
            raise RuntimeError('historical A slot changed')
        if len(rows)==2 and rows[1]!=(1,plan.amended_b[1],None):
            raise RuntimeError('remaining slot differs')
        if r[4]=='failed':return 'failed',None
        if r[4]=='complete':
            if len(rows)!=2 or r[7]!='accepted' or not r[6]:
                raise RuntimeError('completed adjudication differs')
            return 'complete',None
        if r[4]=='awaiting_b':
            if len(rows)!=2:raise RuntimeError('missing B slot')
            return 'waiting',None
        if r[4]!='running':raise RuntimeError('invalid continuation state')
        return ('ready',1) if len(rows)==1 else ('waiting',None)

    def _signed_predecessor_gate(self,db):
        """Refuse absent/drifted history; never alter the previous program."""
        prior=db.execute("SELECT state,reason FROM wake_qualification WHERE singleton=1").fetchone()
        r2=db.execute("SELECT plan_id,state,reason FROM wake_qualification_r2 WHERE singleton=1").fetchone()
        r=self._resolution(db)
        if (prior!=('failed','non_green_or_historical_receipt')
                or r2!=(R2_PLAN,'failed','non_green_or_historical_receipt')
                or r is None or r[:6]!=(R2_PLAN,R2_B[2],R2_B[3],R2_A_EVIDENCE,'complete',None)
                or not isinstance(r[6],str) or not re.fullmatch(r'[a-f0-9]{64}',r[6])
                or r[7]!='accepted'):
            raise PermissionError('completed independent R2 prerequisite differs')
        rows=db.execute("""SELECT s.ordinal,m.cycle,c.admitted_commit,c.admitted_blob,c.digest,
            c.receipt,c.state,s.disposition,s.current_instruction,s.decision
            FROM wake_qualification_slots_r2 s JOIN wake_claims c USING(digest)
            JOIN wake_missions m USING(digest) ORDER BY s.ordinal""").fetchall()
        if rows!=[(0,*R2_A,'receipted','AMBER',1,None),(1,*R2_B,'receipted','AMBER',1,None)]:
            raise PermissionError('exact historical R2 receipt identities required')

    def _signed_integrity(self,db,plan,rows):
        # Re-authenticate archived decisions on restart, not just stored hashes.
        # Database integrity is not an OS privilege boundary: trusted host
        # custody and independent root grant issuance remain separate requirements.
        audit=db.execute("""SELECT ordinal,plan_id,digest,decision,grant_sha256,
            envelope_sha256,grant_bytes,envelope_bytes,nonce,evidence_sha256,
            accepted_at,public_der FROM wake_lux_signed_decisions
            ORDER BY ordinal""").fetchall()
        expected=[(ordinal,plan.identity,digest,decision) for ordinal,digest,decision in rows
                  if decision is not None]
        if [x[:4] for x in audit]!=expected:
            raise RuntimeError('signed decision audit does not match slot state')
        if not audit:return
        from lux_native_decision import verify,parse,ClaimSnapshot
        for ordinal,pid,digest,decision,grant_hash,envelope_hash,grant,envelope,nonce,evidence,spent,public in audit:
            snapshot=ClaimSnapshot(**parse(grant)['claim'])
            recorded=verify(envelope,trusted_grant=grant,current_snapshot=snapshot,
                            public=public,pinned_key_id=plan.key_id,now=spent)
            native=recorded.native_acceptance(plan)
            row=db.execute("""SELECT m.cycle,c.admitted_commit,c.admitted_blob,c.digest,
                c.receipt,c.state,s.disposition,s.current_instruction,s.decision
                FROM wake_qualification_slots_lux s JOIN wake_claims c USING(digest)
                JOIN wake_missions m USING(digest) WHERE s.ordinal=?""",(ordinal,)).fetchone()
            if (recorded.grant_sha256,recorded.envelope_sha256,recorded.nonce,
                snapshot.evidence_sha256,snapshot.ordinal,snapshot.plan_id,native.decision)!=(
                grant_hash,envelope_hash,nonce,evidence,ordinal,pid,decision) or row!=(
                native.cycle,native.base,native.blob,native.digest,native.receipt,
                'receipted','GREEN',1,decision):
                raise RuntimeError('signed decision archive or native receipt differs')

    def _qualification_position(self, db, plan):
        if not isinstance(plan, QualificationPlan):
            raise PermissionError('reviewed two-cycle plan required')
        signed=isinstance(plan,SignedQualificationPlan)
        if signed:
            self._signed_predecessor_gate(db)
        elif plan.predecessor is not None:
            self._predecessor_gate(db, plan)
        program_table, slots_table = self._tables(plan)
        program = db.execute(f"SELECT plan_id,state FROM {program_table} WHERE singleton=1").fetchone()
        rows = db.execute(f"SELECT ordinal,digest,decision FROM {slots_table} ORDER BY ordinal").fetchall()
        if signed:
            if program is not None and program[0]!=plan.identity:
                raise PermissionError('durable signed plan identity differs; no reset')
            self._signed_integrity(db,plan,rows)
        if plan.predecessor is not None:
            r=self._resolution(db)
            if plan.amended_b is not None:
                return self._resolution_position(db,plan,r,rows)
            if r is not None:
                raise PermissionError('original B directive permanently superseded by adjudication')
        if program is None:
            if rows: raise RuntimeError('orphan qualification slots')
            if plan.predecessor is not None or signed:
                for blob, digest in plan.cycles:
                    if db.execute("SELECT 1 FROM wake_claims WHERE digest=? OR admitted_blob=?",
                                  (digest,blob)).fetchone():
                        raise PermissionError('recovery directives must be fresh')
            return 'ready', 0
        if program[0] != plan.identity:
            raise PermissionError('durable qualification identity differs; no reset')
        for index, (ordinal,digest,decision) in enumerate(rows):
            if (ordinal != index or digest != plan.cycles[index][1]
                    or (index < len(rows)-1 and decision != 'accepted')):
                raise RuntimeError('qualification slot integrity differs')
        if program[1] == 'failed': return 'failed', None
        if program[1] == 'complete':
            if len(rows) != 2 or any(r[2] != 'accepted' for r in rows):
                raise RuntimeError('invalid completed qualification')
            return 'complete', None
        if rows and rows[-1][2] is None: return 'waiting', None
        if rows and rows[-1][2] != 'accepted': raise RuntimeError('invalid running qualification')
        if len(rows) >= 2: raise RuntimeError('qualification budget exhausted without completion')
        return 'ready', len(rows)

    def qualification_status(self, plan):
        with closing(self._connect()) as db, db:
            db.execute('BEGIN')
            return self._qualification_position(db, plan)

    def owns_qualification(self, plan, mission):
        with closing(self._connect()) as db, db:
            db.execute('BEGIN')
            self._qualification_position(db, plan)
            _, slots = self._tables(plan)
            row = db.execute(f"""SELECT c.admitted_commit,c.admitted_blob,m.cycle
                FROM {slots} s JOIN wake_claims c USING(digest)
                JOIN wake_missions m USING(digest) WHERE s.digest=?""", (mission.digest,)).fetchone()
            return row == (mission.base, mission.blob, mission.cycle)

    def halt_qualification(self, mission, reason):
        """Persist a fail-stop only for the exact qualification claim, not manual work."""
        if reason not in ('staging_denied','uncertain_stage_or_dispatch','admission_unconfirmed','admission_record_failed'):
            raise ValueError('invalid qualification failure reason')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            slot = self._slot(db, mission.digest)
            if slot is None: return False
            program, slots, _ = slot
            row = db.execute(f"""SELECT c.admitted_commit,c.admitted_blob,m.cycle
                FROM {slots} s JOIN wake_claims c USING(digest)
                JOIN wake_missions m USING(digest) WHERE s.digest=?""", (mission.digest,)).fetchone()
            if row != (mission.base, mission.blob, mission.cycle): return False
            if (program==self._RECOVERY[0] and slot[2]==1
                    and self._resolution(db) is not None):
                db.execute("UPDATE wake_r2_resolution SET state='failed',reason=? WHERE singleton=1 AND b_digest=? AND state='running'",
                           (reason,mission.digest))
            else:
                db.execute(f"UPDATE {program} SET state='failed', reason=? WHERE singleton=1 AND state='running'", (reason,))
            return True

    def accept_qualification(self, plan, decision):
        """Only a trusted host's independently authenticated decision may call this.

        The host must authenticate LUX/Founder provenance before calling. The
        ledger checks exact immutable correlation and requires GREEN/current;
        receipt transport success alone never counts as independent acceptance.
        """
        if (isinstance(plan,SignedQualificationPlan) or plan.amended_b is not None
                or not isinstance(decision, QualificationAcceptance)):
            raise PermissionError('independent host decision required')
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            phase, _ = self._qualification_position(db, plan)
            program, slots = self._tables(plan)
            row = db.execute(f"""SELECT s.ordinal,s.decision,s.disposition,s.current_instruction,
                c.admitted_commit,c.admitted_blob,m.cycle,c.state,c.receipt
                FROM {slots} s JOIN wake_claims c USING(digest)
                JOIN wake_missions m USING(digest) WHERE s.digest=?""", (decision.digest,)).fetchone()
            if row is None or row[4:] != (decision.base,decision.blob,decision.cycle,'receipted',decision.receipt):
                raise PermissionError('independent decision not correlated to durable receipt')
            ordinal, existing, reported, current = row[:4]
            if existing is not None:
                if existing != decision.decision: raise PermissionError('independent decision cannot be rewritten')
                return existing == 'accepted'
            if phase == 'failed': return False
            if phase != 'waiting': raise PermissionError('qualification decision not expected')
            if decision.decision == 'rejected' or reported != 'GREEN' or current != 1:
                db.execute(f"UPDATE {slots} SET decision='rejected' WHERE ordinal=?", (ordinal,))
                db.execute(f"UPDATE {program} SET state='failed',reason='independent_rejection' WHERE singleton=1")
                return False
            db.execute(f"UPDATE {slots} SET decision='accepted' WHERE ordinal=?", (ordinal,))
            if ordinal == 1:
                db.execute(f"UPDATE {program} SET state='complete' WHERE singleton=1")
            return True


    def pending_signed_slot(self,plan):
        """Read exact waiting closed slot; write transaction rechecks it."""
        if not isinstance(plan,SignedQualificationPlan):
            raise PermissionError('signed qualification required')
        with closing(self._connect()) as db,db:
            db.execute('BEGIN')
            phase,_=self._qualification_position(db,plan)
            if phase!='waiting':return None
            rows=db.execute("""SELECT s.ordinal,c.digest,c.admitted_commit,c.admitted_blob,m.cycle,
                c.receipt,c.state,s.disposition,s.current_instruction
                FROM wake_qualification_slots_lux s JOIN wake_claims c USING(digest)
                JOIN wake_missions m USING(digest) WHERE s.decision IS NULL""").fetchall()
            if len(rows)!=1:raise RuntimeError('signed waiting slot is not unique')
            r=rows[0]
            if r[6:]!=('receipted','GREEN',1):return None
            return r[0],PinnedMission(*r[1:5]),r[5]

    def accept_signed_qualification(self,plan,raw_envelope,*,review_current):
        """One native transaction for signature, exact slot, archive and nonce.

        review_current(ordinal, mission, receipt) is a TRUSTED host callback.
        It returns (fresh ClaimSnapshot, root-authorized grant bytes, pinned
        public DER); it must do bounded local reads and independently evaluate
        route/evidence/fences. Never derive it from a transport envelope.
        The native host must serialize this operation with route/stop changes;
        this method only owns the SQLite transaction.
        """
        from lux_native_decision import verify, ClaimSnapshot
        if not isinstance(plan,SignedQualificationPlan) or not callable(review_current):
            raise PermissionError('signed plan and trusted review required')
        with closing(self._connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            phase,_=self._qualification_position(db,plan)
            if phase!='waiting':
                raise PermissionError('signed qualification not awaiting decision')
            row=db.execute("""SELECT s.ordinal,m.cycle,c.admitted_commit,c.admitted_blob,
                c.digest,c.receipt,c.state,s.disposition,s.current_instruction,s.decision
                FROM wake_qualification_slots_lux s JOIN wake_claims c USING(digest)
                JOIN wake_missions m USING(digest) WHERE s.decision IS NULL""").fetchall()
            if len(row)!=1 or row[0][6:]!=('receipted','GREEN',1,None):
                raise PermissionError('exact current GREEN closed slot required')
            ordinal,cycle,base,blob,digest,receipt,*_=row[0]
            mission=PinnedMission(digest,base,blob,cycle)
            snapshot,grant,public=review_current(ordinal,mission,receipt)
            if (not isinstance(snapshot,ClaimSnapshot) or
                (snapshot.plan_id,snapshot.ordinal,snapshot.cycle,snapshot.base,snapshot.blob,
                 snapshot.digest,snapshot.receipt,snapshot.reported_disposition,snapshot.current_instruction)
                !=(plan.identity,ordinal,cycle,base,blob,digest,receipt,'GREEN',True)):
                raise PermissionError('review differs from durable claim')
            verified=verify(raw_envelope,trusted_grant=grant,current_snapshot=snapshot,
                            public=public,pinned_key_id=plan.key_id,now=int(time.time()))
            decision=verified.native_acceptance(plan)
            # Refuse a changed grant, evidence, key or live fence before commit.
            if review_current(ordinal,mission,receipt)!=(snapshot,grant,public):
                raise PermissionError('review changed during verification')
            now=int(time.time())
            from lux_native_decision import parse
            if not parse(grant)['issued_at']<=now<verified.expires_at:
                raise PermissionError('grant expired before consumption')
            # Unique nonce and ordinal; both insert and slot mutation commit or roll back.
            db.execute("""INSERT INTO wake_lux_signed_decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (ordinal,plan.identity,digest,verified.nonce,verified.envelope_sha256,
                        verified.grant_sha256,snapshot.evidence_sha256,decision.decision,
                        now,grant,raw_envelope,public))
            if db.execute("""UPDATE wake_qualification_slots_lux SET decision=?
                    WHERE ordinal=? AND digest=? AND decision IS NULL""",
                    (decision.decision,ordinal,digest)).rowcount!=1:
                raise RuntimeError('signed decision slot changed')
            accepted=decision.decision=='accepted'
            if not accepted or ordinal==1:
                if db.execute("""UPDATE wake_qualification_lux SET state=?,reason=?
                    WHERE singleton=1 AND plan_id=? AND state='running'""",
                    ('complete' if accepted else 'failed',None if accepted else 'independent_rejection',
                     plan.identity)).rowcount!=1:
                    raise RuntimeError('signed plan state changed')
            return accepted


    def reserve(self, wake, current, previous_active_digest, *, authenticated,
                actionable, is_ancestor, observed_wake_blob,
                observed_wake_active_digest, qualification=None):
        if authenticated is not True or actionable is not True:
            raise PermissionError("wake not authorized/actionable")
        digest = validate_consume_wake(
            wake, current, previous_active_digest, is_ancestor=is_ancestor,
            observed_wake_blob=observed_wake_blob,
            observed_wake_active_digest=observed_wake_active_digest)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            qualification_state = self._qualification_position(db, qualification) if qualification is not None else None
            row = db.execute("""SELECT digest, admitted_commit, admitted_blob,
                state FROM wake_claims WHERE state != 'receipted'""").fetchone()
            if row:
                if row[0] != digest or row[3] != 'claimed':
                    return None  # busy or uncertain; reconcile, never replay
                slot = self._slot(db, digest)
                if qualification is None and slot is not None: return None
                if qualification is not None:
                    if (qualification_state[0] != 'waiting' or slot is None
                            or slot[:2] != self._tables(qualification)
                            or qualification.at(slot[2]) != (current.blob, digest)):
                        return None
                binding = db.execute("SELECT cycle FROM wake_missions WHERE digest=?",
                                     (digest,)).fetchone()
                if binding is None:
                    raise RuntimeError("legacy active claim; reconcile first")
                return PinnedMission(digest, row[1], row[2], binding[0])
            if db.execute("SELECT 1 FROM wake_claims WHERE digest=?", (digest,)).fetchone():
                return None
            ordinal = None
            if qualification is not None:
                phase, ordinal = qualification_state
                if phase != 'ready' or qualification.at(ordinal) != (current.blob, digest):
                    return None
                program, slots = self._tables(qualification)
                if isinstance(qualification,SignedQualificationPlan) and db.execute(
                    "SELECT 1 FROM wake_claims WHERE admitted_blob=? OR digest=?",(current.blob,digest)).fetchone():
                    raise PermissionError('signed directive was already consumed')
                db.execute(f"INSERT OR IGNORE INTO {program} VALUES (1,?,'running',NULL)", (qualification.identity,))
            import uuid
            cycle = "mission-" + uuid.uuid4().hex
            db.execute("INSERT INTO wake_claims VALUES (?, ?, ?, 'claimed', NULL)",
                       (digest, current.commit, current.blob))
            db.execute("INSERT INTO wake_missions VALUES (?, ?)", (digest, cycle))
            if ordinal is not None:
                db.execute(f"INSERT INTO {slots} VALUES (?,?,NULL,NULL,NULL)", (ordinal,digest))
            return PinnedMission(digest, current.commit, current.blob, cycle)

    def reserve_canonical(self, repo, wake, previous_active_digest, *,
                          authenticated, approved_blob, extract_active, qualification=None):
        """Shared manual/automatic source observation and durable reservation.

        Both entrypoints must use this same database and the same installed
        parser. The trusted host must independently establish authorization
        and current actionability, including for manual Consume. This method
        never establishes standing permission or runs a native turn.
        """
        wake, current, observed = observe_master_wake(
            repo, wake, authenticated=authenticated, approved_blob=approved_blob,
            extract_active=extract_active)
        return self.reserve(
            wake, current, previous_active_digest, authenticated=True,
            actionable=True, is_ancestor=True, observed_wake_blob=wake.blob,
            observed_wake_active_digest=observed, qualification=qualification)

    def _pinned_transition(self, mission, before, after):
        with closing(self._connect()) as db, db:
            return db.execute("""UPDATE wake_claims SET state=?
                WHERE digest=? AND admitted_commit=? AND admitted_blob=?
                AND state=? AND NOT EXISTS (SELECT 1 FROM wake_qualification_slots s
                    JOIN wake_qualification p ON p.singleton=1 WHERE s.digest=wake_claims.digest
                    AND p.state!='running') AND NOT EXISTS (SELECT 1 FROM wake_qualification_slots_r2 s
                    JOIN wake_qualification_r2 p ON p.singleton=1 WHERE s.digest=wake_claims.digest
                    AND p.state!='running' AND NOT (s.ordinal=1 AND EXISTS (
                        SELECT 1 FROM wake_r2_resolution r WHERE r.singleton=1
                        AND r.plan_id=p.plan_id AND r.b_digest=s.digest
                        AND r.b_blob=wake_claims.admitted_blob AND r.state='running')))
                    AND NOT EXISTS (SELECT 1 FROM wake_qualification_slots_lux s
                    JOIN wake_qualification_lux p ON p.singleton=1 WHERE s.digest=wake_claims.digest
                    AND p.state!='running')
                    AND EXISTS (SELECT 1 FROM wake_missions
                WHERE digest=? AND cycle=?)""",
                (after, mission.digest, mission.base, mission.blob, before,
                 mission.digest, mission.cycle)).rowcount == 1

    def begin_staging(self, mission):
        return self._pinned_transition(mission, "claimed", "staging")

    def release_denied_stage(self, mission):
        return self._pinned_transition(mission, "staging", "claimed")

    def begin_pinned(self, mission):
        return self._pinned_transition(mission, "staging", "dispatch_started")

    def begin_dispatch(self, *args, **kwargs):
        raise RuntimeError("use pinned native admission")

    def admit(self, *args, **kwargs):
        raise RuntimeError("use shared native reserve/dispatch path")

    def finish(self, mission, *, receipt_commit, verified_receipt,
               reported_disposition=None, current_instruction=None):
        """Only a trusted verifier's exact binding can close the active claim."""
        if (not re.fullmatch(r"[0-9a-f]{40}", receipt_commit)
                or verified_receipt != (mission.cycle, mission.base, mission.blob)):
            raise ValueError("receipt not correlated")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT c.admitted_commit, c.admitted_blob, m.cycle
                FROM wake_claims c JOIN wake_missions m USING(digest)
                WHERE c.digest=?""", (mission.digest,)).fetchone()
            if row != (mission.base, mission.blob, mission.cycle):
                raise ValueError("not the admitted mission")
            slot = self._slot(db, mission.digest)
            if slot is not None and (reported_disposition not in ('GREEN','AMBER','RED','BLOCKED')
                    or type(current_instruction) is not bool):
                raise ValueError('qualification receipt must carry verified disposition and freshness')
            closed = db.execute("""UPDATE wake_claims SET state='receipted', receipt=?
                WHERE digest=? AND state='dispatched'""", (receipt_commit, mission.digest)).rowcount == 1
            if closed and slot is not None:
                program, slots, ordinal = slot
                db.execute(f'UPDATE {slots} SET disposition=?,current_instruction=? WHERE ordinal=?',
                           (reported_disposition,int(current_instruction),ordinal))
                if program==self._RECOVERY[0] and ordinal==1 and self._resolution(db) is not None:
                    eligible=reported_disposition in ('GREEN','AMBER') and current_instruction
                    count=db.execute("UPDATE wake_r2_resolution SET state=?,reason=? WHERE singleton=1 AND b_digest=? AND state='running'",
                        ('awaiting_b' if eligible else 'failed',None if eligible else 'noneligible_b_receipt',mission.digest)).rowcount
                    if count!=1:raise RuntimeError('remaining slot resolution drift')
                elif reported_disposition != 'GREEN' or not current_instruction:
                    db.execute(f"UPDATE {program} SET state='failed',reason='non_green_or_historical_receipt' WHERE singleton=1 AND state='running'")
            return closed

    def active_mission(self):
        """Read the exact durable outstanding claim; never retry or mutate it."""
        with closing(self._connect()) as db, db:
            row = db.execute("""SELECT c.digest, c.admitted_commit, c.admitted_blob,
                m.cycle, c.state FROM wake_claims c LEFT JOIN wake_missions m USING(digest)
                WHERE c.state != 'receipted'""").fetchone()
        if row is None:
            return None
        if row[3] is None:
            raise RuntimeError("legacy active claim; reconcile first")
        return PinnedMission(*row[:4]), row[4]

    def reconcile_remote_receipt(self, mission, repo):
        """Close a dispatched claim only on the existing installed verifier.

        repo is the trusted host's master checkout, not a notification field.
        Return the verified canonical observation or None; no model text,
        receipt publication, redispatch, or objective-success inference.
        If Git moves during verification, leave the claim active.
        """
        with closing(self._connect()) as db:
            row = db.execute("""SELECT c.admitted_commit, c.admitted_blob, m.cycle,
                c.state, c.receipt FROM wake_claims c JOIN wake_missions m USING(digest)
                WHERE c.digest=?""", (mission.digest,)).fetchone()
        if row != (mission.base, mission.blob, mission.cycle, "dispatched", None):
            return None
        if not approved_origin(repo):
            raise PermissionError("unexpected master origin")
        before = capture(repo)
        _git(repo, "merge-base", "--is-ancestor", mission.base, before.head)
        actual_blob = _git(repo, "rev-parse", mission.base + ":TO_PRIME.md").decode().strip()
        if actual_blob != mission.blob:
            raise ValueError("pinned directive mismatch")
        result = subprocess.run(
            ["/usr/bin/python3", "-I", "/opt/ryz3n-prime-control/dispatch_freshness.py",
             "--verify", mission.cycle, mission.base],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=220, check=False)
        if result.returncode:
            return None
        match = re.fullmatch(
            r"(AMBER|BLOCKED): reported (GREEN|AMBER|RED|BLOCKED); receipt verified on remote main ([a-f0-9]{12})\. (Current instruction\.|Historical receipt; instruction superseded\.) LUX review required\. Sync",
            result.stdout.strip())
        if not match or match[3] != before.head[:12]:
            return None
        if match[1] != ("BLOCKED" if match[2] == "BLOCKED" else "AMBER"):
            return None
        after = capture(repo)
        if after != before or _head(repo) != before.head:
            return None
        if not self.finish(mission, receipt_commit=before.head,
                           verified_receipt=(mission.cycle, mission.base, mission.blob),
                           reported_disposition=match[2],
                           current_instruction=match[4] == "Current instruction."):
            return None
        return VerifiedRemoteReceipt(mission, before.head, match[2],
                                     match[4] == "Current instruction.")

    def mark_receipted(self, *args, **kwargs):
        raise RuntimeError("use correlated finish")


async def deliver_once(claims, mission, *, stage_and_authorize, native_admit):
    """Host integration seam, not a stand-alone runner.

    stage_and_authorize must stage the exact pinned MissionContext and verify
    actual current authority and freshness. It returns True only for approval.
    native_admit must call the actual native ingress with that pinned context;
    it returns True only on concrete admission (not completion). On any error
    or uncertain result leave dispatch_started durable, requiring reconciliation.
    """
    if mission is None:
        return "no_new_admission"
    # Take the durable staging slot before any staging side effect.
    # An exception or cancellation leaves staging uncertain; never replay it.
    if not claims.begin_staging(mission):
        return "already_started"
    try:
        if await stage_and_authorize(mission) is not True:
            if not claims.halt_qualification(mission, 'staging_denied') and not claims.release_denied_stage(mission):
                raise RuntimeError('stage disposition uncertain; reconcile')
            return "not_authorized_or_stale"
        if not claims.begin_pinned(mission):
            return "already_started"
        if await native_admit(mission) is not True:
            claims.halt_qualification(mission, 'admission_unconfirmed')
            return "admission_unconfirmed"
        if not claims.mark_dispatched(mission.digest):
            claims.halt_qualification(mission, 'admission_record_failed')
            raise RuntimeError("admission recorded by host; reconcile durable claim")
        return "admitted_not_completed"
    except BaseException:
        claims.halt_qualification(mission, 'uncertain_stage_or_dispatch')
        raise

