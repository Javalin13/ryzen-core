"""Root-granted native LUX decision handoff. Review candidate, no installer.

Grant/evidence files are root-controlled; private-vault requests only choose
an independently reviewed disposition for that exact, expiring grant.
Test-only watcher ACKs cannot be converted into native qualification decisions.
No grant issuer CLI, scheduler, policy creation, or PRIME credential access.
"""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import time

from lux_native_decision import (ClaimSnapshot, Refused, canonical, parse, sha,
                                 grant_document, sign_reviewed, verify, _grant)

REVIEW_PROTOCOL="RYZ3N-LUX-NATIVE-REVIEW/1"
EVIDENCE_PROTOCOL="RYZ3N-NATIVE-EVIDENCE/1"
BUNDLE_PROTOCOL="RYZ3N-ROOT-NATIVE-GRANT/1"
GRANTS=Path("/opt/ryz3n-prime-control/lux-native-grants")
OUTBOX=Path("/var/lib/ryz3n-lux-outbox")
LUX_ROOT=Path("/var/lib/ryz3n-lux-authority")
LUX_UID=995
KEY_ID="454ee83031187b60addd407ad5d4992a4d6024d8e2cea807aa35e55b710bd829"
MAX=16384


def need(ok,reason):
    if not ok:raise Refused(reason)


def hexstr(v,n):
    return type(v) is str and re.fullmatch(r"[a-f0-9]{%d}"%n,v) is not None


def route_hash(policy):
    """Digest only; no raw Founder route/session identifier leaves the host."""
    epoch=policy.runtime_epoch
    need(type(epoch) is str and re.fullmatch(r"0|[1-9][0-9]{0,15}",epoch) is not None,
         "invalid runtime epoch")
    need(type(policy.route) is str and type(policy.session) is str
         and type(policy.stop_epoch) is int and type(policy.native_epoch) is int,
         "invalid route binding")
    return sha(canonical({"profile":"prime-launch","route":policy.route,"session":policy.session,
        "runtime_epoch":int(epoch),"stop_epoch":policy.stop_epoch,"native_epoch":policy.native_epoch}))


def evidence_document(claim_fields,receipt_blob,native):
    """Strict minimal summary, derived ONLY from actual independent proof.

    The caller must correlate canonical Git, exact admission and tool output.
    This constructor validates the shape, not the truth of supplied facts.
    """
    need(type(claim_fields) is dict and "evidence_sha256" not in claim_fields,
         "claim fields differ")
    need(hexstr(receipt_blob,40),"invalid receipt object identity")
    fields={"tool_message_id","admission_payload_sha256","tool_call_sha256",
            "command_sha256","tool_result_sha256"}
    need(type(native) is dict and set(native)==fields
         and type(native["tool_message_id"]) is int and 0<native["tool_message_id"]<2**53
         and all(hexstr(native[k],64) for k in fields-{"tool_message_id"}),"invalid native evidence summary")
    # Validate exactly the ClaimSnapshot shape and all identifier types.
    ClaimSnapshot(**claim_fields,evidence_sha256="0"*64)
    return canonical({"protocol":EVIDENCE_PROTOCOL,"claim":claim_fields,
                      "receipt_blob":receipt_blob,"native":native})


@dataclass(frozen=True)
class Bundle:
    snapshot: ClaimSnapshot
    grant: bytes
    evidence: bytes
    public: bytes
    receipt_blob: str

    @property
    def nonce(self):
        return parse(self.grant)["nonce"]


def encode_bundle(evidence,nonce,issued_at,expires_at,key_id):
    """Root issuer primitive, not a way to prove an evidence document."""
    e=parse(evidence)
    need(set(e)=={"protocol","claim","receipt_blob","native"} and e["protocol"]==EVIDENCE_PROTOCOL
         and evidence==evidence_document(e["claim"],e["receipt_blob"],e["native"]),
         "noncanonical evidence summary")
    snapshot=ClaimSnapshot(**e["claim"],evidence_sha256=sha(evidence))
    grant=grant_document(snapshot,nonce,issued_at,expires_at,key_id)
    return canonical({"protocol":BUNDLE_PROTOCOL,"grant":parse(grant),"evidence":e})


def decode_bundle(raw,public,*,plan_id,ordinal,key_id,now):
    b=parse(raw)
    need(set(b)=={"protocol","grant","evidence"} and b["protocol"]==BUNDLE_PROTOCOL,
         "invalid grant bundle")
    e=canonical(b["evidence"])
    item=parse(e)
    need(set(item)=={"protocol","claim","receipt_blob","native"} and item["protocol"]==EVIDENCE_PROTOCOL
         and e==evidence_document(item["claim"],item["receipt_blob"],item["native"]),
         "invalid evidence summary")
    s=ClaimSnapshot(**item["claim"],evidence_sha256=sha(e))
    need(type(ordinal) is int and (s.plan_id,s.ordinal)==(plan_id,ordinal),"wrong plan or slot")
    grant=canonical(b["grant"])
    _grant(grant,s,public,key_id,now)
    need(s.reported_disposition=="GREEN","not a normal current GREEN receipt")
    return Bundle(s,grant,e,public,item["receipt_blob"])


def request(bundle,decision):
    need(decision in ("accepted","rejected"),"invalid independent decision")
    s=bundle.snapshot
    return canonical({"protocol":REVIEW_PROTOCOL,"plan_id":s.plan_id,"ordinal":s.ordinal,
                      "nonce":bundle.nonce,"grant_sha256":sha(bundle.grant),
                      "evidence_sha256":s.evidence_sha256,"decision":decision})


def validate_request(raw,bundle):
    r=parse(raw)
    need(raw==request(bundle,r.get("decision")),"vault request differs from root grant")
    return r["decision"]


def _name(plan_id,ordinal):
    need(hexstr(plan_id,64) and type(ordinal) is int and ordinal in (0,1),"invalid slot path")
    return f"{plan_id}.{ordinal}.json"


def _root_dirs(path):
    for p in (path,*path.parents):
        s=p.lstat()
        need(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,
             "untrusted root directory")


def _read(path,uid,*,optional=False,limit=MAX):
    # Parent authorization is checked separately. Do not follow symlinks or
    # block opening FIFOs/devices before determining regular-file type.
    try:fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    except FileNotFoundError:
        if optional:return None
        raise
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_uid==uid and not st.st_mode&0o022,
             "untrusted handoff file")
        raw=f.read(limit+1)
        need(0<len(raw)<=limit,"handoff file size differs")
        return raw


def _immutable_write(path,raw,mode,uid):
    """Atomic no-replacement publication; recover an identical retry only."""
    import tempfile
    fd,tmp=tempfile.mkstemp(prefix=".handoff-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            os.fchmod(stream.fileno(),mode)
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        try:os.link(tmp,path,follow_symlinks=False)
        except FileExistsError:
            need(_read(path,uid)==raw,"immutable handoff already differs")
        fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        os.unlink(tmp)


def read_root_bundle(plan_id,ordinal,key_id,now=None):
    """Only these root-controlled files provide grant and public-key provenance."""
    now=int(time.time()) if now is None else now
    _root_dirs(GRANTS)
    raw=_read(GRANTS/_name(plan_id,ordinal),0,optional=True)
    if raw is None:return None
    public=_read(GRANTS/"decision-ed25519.der",0,limit=44)
    return decode_bundle(raw,public,plan_id=plan_id,ordinal=ordinal,key_id=key_id,now=now)


def issue_reviewed(evidence,*,plan_id,ordinal,key_id,ttl=900):
    """Root-only publication after independent evidence verification.

    No CLI calls this function. One immutable grant per plan/slot; expired
    grants require an explicit reviewed recovery design, not auto-reissue.
    """
    need(os.geteuid()==0,"root issuer required")
    _root_dirs(GRANTS)
    public=_read(GRANTS/"decision-ed25519.der",0,limit=44)
    need(type(ttl) is int and 0<ttl<=7200,"invalid grant lifetime")
    path=GRANTS/_name(plan_id,ordinal)
    now=int(time.time())
    existing=_read(path,0,optional=True)
    if existing is not None:
        bundle=decode_bundle(existing,public,plan_id=plan_id,ordinal=ordinal,key_id=key_id,now=now)
        need(bundle.evidence==evidence,"existing grant has different evidence")
        return bundle
    raw=encode_bundle(evidence,secrets.token_hex(32),now,now+ttl,key_id)
    bundle=decode_bundle(raw,public,plan_id=plan_id,ordinal=ordinal,key_id=key_id,now=now)
    _immutable_write(path,raw,0o444,0)
    return bundle


def _outbox_dir(uid):
    _root_dirs(OUTBOX.parent)
    s=OUTBOX.lstat()
    need(stat.S_ISDIR(s.st_mode) and s.st_uid==uid and stat.S_IMODE(s.st_mode)==0o755,
         "untrusted signer outbox")


def check_host_boundary(key_id):
    """No signing secret needed by PRIME; pin the actual public authority."""
    _root_dirs(GRANTS)
    _outbox_dir(LUX_UID)
    public=_read(GRANTS/"decision-ed25519.der",0,limit=44)
    need(key_id==KEY_ID and len(public)==44 and sha(public)==key_id,
         "native decision public authority differs")


def read_envelope(plan_id,ordinal):
    """The outbox is not a trusted authority; native signature verification is mandatory."""
    _outbox_dir(LUX_UID)
    return _read(OUTBOX/_name(plan_id,ordinal),LUX_UID,optional=True)


def _ledger(path):
    s=path.parent.lstat()
    uid=os.geteuid()
    need(stat.S_ISDIR(s.st_mode) and s.st_uid==uid and stat.S_IMODE(s.st_mode)==0o700,
         "private signer state required")
    if os.path.lexists(path):
        st=path.lstat()
        need(stat.S_ISREG(st.st_mode) and st.st_uid==uid and stat.S_IMODE(st.st_mode)==0o600,
             "untrusted signing ledger")
    else:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);os.close(fd)
    db=sqlite3.connect(path,timeout=10)
    db.execute("PRAGMA synchronous=FULL")
    db.execute("""CREATE TABLE IF NOT EXISTS native_decisions (
        plan_id TEXT NOT NULL,ordinal INTEGER NOT NULL CHECK(ordinal IN (0,1)),
        nonce TEXT NOT NULL UNIQUE,grant_hash TEXT NOT NULL,request_hash TEXT NOT NULL,
        vault_commit TEXT NOT NULL,signed_at INTEGER NOT NULL,request BLOB NOT NULL,
        envelope BLOB NOT NULL,PRIMARY KEY(plan_id,ordinal))""")
    return db


def sign_once(path,*,bundle,fetch,refresh,private,clock=time.time):
    """LUX-side bounded signer; fetch MUST use the private vault.

    refresh MUST independently reread root bundle, not remote request bytes.
    A repeated identical already-signed grant returns its existing envelope;
    it is never signed again. Publication to the outbox is retry-safe.
    """
    s=bundle.snapshot
    with closing(_ledger(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("""SELECT nonce,grant_hash,request_hash,vault_commit,signed_at,request,envelope
                          FROM native_decisions WHERE plan_id=? AND ordinal=?""",
                       (s.plan_id,s.ordinal)).fetchone()
        if row:
            nonce,gh,rh,commit,signed_at,raw,env=row
            need((nonce,gh,rh)==(bundle.nonce,sha(bundle.grant),sha(raw)) and hexstr(commit,40),
                 "existing signer decision differs")
            decision=validate_request(raw,bundle)
            v=verify(env,trusted_grant=bundle.grant,current_snapshot=s,public=bundle.public,
                     pinned_key_id=sha(bundle.public),now=signed_at)
            need(v.decision==decision,"signed request archive differs")
            return env
        if s.ordinal==1:
            previous=db.execute("SELECT request FROM native_decisions WHERE plan_id=? AND ordinal=0",
                                (s.plan_id,)).fetchone()
            need(previous is not None and parse(previous[0]).get("decision")=="accepted",
                 "first signer slot not accepted")
        result=fetch(bundle)
        if result is None:return None
        commit,raw=result
        need(hexstr(commit,40),"invalid vault commit")
        decision=validate_request(raw,bundle)
        need(refresh()==bundle,"trusted grant changed during fetch")
        now=int(clock())
        envelope=sign_reviewed(bundle.grant,reviewed_snapshot=s,
                               independently_reviewed_evidence=bundle.evidence,
                               public=bundle.public,pinned_key_id=sha(bundle.public),
                               private_path=private,now=now,decision=decision)
        need(refresh()==bundle,"trusted grant changed before signing commit")
        db.execute("INSERT INTO native_decisions VALUES (?,?,?,?,?,?,?,?,?)",
                   (s.plan_id,s.ordinal,bundle.nonce,sha(bundle.grant),sha(raw),commit,now,raw,envelope))
        return envelope


def fetch_private_review(bundle):
    """Fixed private vault and pinned SSH host key; no PRIME Git credentials."""
    import shlex
    import subprocess
    import tempfile
    from lux_watcher import (identity, INSTALL, HOST_LINE, DEPLOY, STATE, VAULT)
    account,public=identity()
    need(os.geteuid()==LUX_UID==account.pw_uid and public==bundle.public,"LUX identity differs")
    trust=INSTALL/"known_hosts"
    _root_dirs(trust.parent)
    need(_read(trust,0)==(HOST_LINE+"\n").encode(),"pinned GitHub host key differs")
    path="native-decisions/requests/"+bundle.nonce+".json"
    ssh=shlex.join(["/usr/bin/ssh","-F","/dev/null","-o","StrictHostKeyChecking=yes",
         "-o","HostKeyAlgorithms=ssh-ed25519","-o","UserKnownHostsFile="+str(trust),
         "-o","GlobalKnownHostsFile=/dev/null","-o","IdentitiesOnly=yes","-o","BatchMode=yes",
         "-o","PasswordAuthentication=no","-o","KbdInteractiveAuthentication=no",
         "-o","ConnectTimeout=15","-o","ConnectionAttempts=1","-o","ProxyCommand=none","-i",str(DEPLOY)])
    with tempfile.TemporaryDirectory(prefix="lux-native-vault-",dir=STATE) as d:
        env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C","HOME":d,"GIT_CONFIG_NOSYSTEM":"1",
             "GIT_CONFIG_GLOBAL":"/dev/null","GIT_TERMINAL_PROMPT":"0","GIT_SSH_COMMAND":ssh}
        git=["/usr/bin/git","-C",d,"-c","core.hooksPath=/dev/null","-c","protocol.file.allow=never",
             "-c","protocol.ext.allow=never"]
        def run(*args):
            r=subprocess.run(git+list(args),env=env,stdin=subprocess.DEVNULL,
                capture_output=True,timeout=60)
            need(r.returncode==0,"private vault read refused")
            return r.stdout
        run("init","--bare","--quiet")
        run("fetch","--quiet","--no-tags","--depth=1",VAULT,"refs/heads/main")
        commit=run("rev-parse","FETCH_HEAD").decode().strip()
        need(hexstr(commit,40),"invalid vault commit")
        entry=run("ls-tree",commit,"--",path)
        if not entry:return None
        m=re.fullmatch(rb"100644 blob ([a-f0-9]{40})\t"+path.encode()+rb"\n",entry)
        need(m is not None,"vault request is not an ordinary blob")
        obj=m[1].decode()
        need(0<int(run("cat-file","-s",obj))<=MAX,"vault request size differs")
        return commit,run("cat-file","blob",obj)


def poll_exact(plan_id,ordinal):
    """One explicit LUX-side invocation, no timer installation or policy creation."""
    from lux_watcher import identity, PRIVATE, STATE
    os.umask(0o077)
    account,public=identity()
    need(os.geteuid()==LUX_UID==account.pw_uid and sha(public)==KEY_ID,"LUX identity differs")
    _outbox_dir(LUX_UID)
    def refresh():return read_root_bundle(plan_id,ordinal,KEY_ID)
    bundle=refresh()
    if bundle is None:return "WAITING_FOR_ROOT_GRANT"
    need(bundle.public==public,"root grant has wrong public key")
    env=sign_once(STATE/"native-signed-decisions.sqlite3",bundle=bundle,fetch=fetch_private_review,
                  refresh=refresh,private=PRIVATE)
    if env is None:return "WAITING_FOR_PRIVATE_REVIEW"
    need(refresh()==bundle,"grant changed before outbox publication")
    _immutable_write(OUTBOX/_name(plan_id,ordinal),env,0o444,LUX_UID)
    return "SIGNED_DECISION_AVAILABLE"
