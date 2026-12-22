"""Review-only independent LUX canonical Git observer for ryzen-core.

A dedicated LUX-owned *read-only* core deploy key, distinct from PRIME and
the private LUX vault key, must be provisioned and approved separately.
No key generation, installation, push, signer request or grant issuance.
GitHub's server-side read-only key scope must be verified by the Founder;
local file ownership and no push code are not proof of server-side scope.
"""
import base64
import os
from pathlib import Path
import re
import shlex
import struct
import subprocess
import tempfile

from autobridge_native_ingress import PinnedMission
from lux_native_examiner import need
from lux_receipt_examiner import MAX_BRIDGE, ReceiptObservation, git_blob, hexstr
from master_alignment_guard import Snapshot

CORE_URL="ssh://git@github.com/Javalin13/ryzen-core.git"
MAIN_REF="refs/heads/main"
FETCH_DEPTH=64
LUX_UID=995
CORE_KEY=Path("/var/lib/ryz3n-lux-authority/secret/core-read-ed25519")
CORE_PIN=Path("/var/lib/ryz3n-lux-authority/public/core-read-ed25519.pub")
BASE_ENV={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C"}


def public_identity(raw):
    """Validate an OpenSSH Ed25519 public key; discard its optional comment."""
    need(type(raw) is bytes and 0<len(raw)<=4096,"invalid public-key record")
    parts=raw.strip().split()
    need(len(parts)>=2 and parts[0]==b"ssh-ed25519","Ed25519 identity required")
    try:
        data=base64.b64decode(parts[1],validate=True)
    except ValueError:
        raise ValueError("invalid Ed25519 public key") from None
    prefix=struct.pack(">I",11)+b"ssh-ed25519"+struct.pack(">I",32)
    need(data.startswith(prefix) and len(data)==len(prefix)+32,"invalid Ed25519 key encoding")
    return b"ssh-ed25519 "+base64.b64encode(data)


def ssh_command(key,trust):
    return shlex.join(["/usr/bin/ssh","-F","/dev/null",
        "-o","StrictHostKeyChecking=yes","-o","HostKeyAlgorithms=ssh-ed25519",
        "-o","UserKnownHostsFile="+str(trust),"-o","GlobalKnownHostsFile=/dev/null",
        "-o","IdentityAgent=none","-o","IdentitiesOnly=yes","-o","BatchMode=yes",
        "-o","PasswordAuthentication=no","-o","KbdInteractiveAuthentication=no",
        "-o","ForwardAgent=no","-o","ClearAllForwardings=yes","-o","PermitLocalCommand=no",
        "-o","ProxyCommand=none","-o","ProxyJump=none","-o","RequestTTY=no",
        "-o","ConnectTimeout=15","-o","ConnectionAttempts=1","-i",str(key)])


def isolated_env(home,key,trust):
    return BASE_ENV | {"HOME":str(home),"GIT_CONFIG_NOSYSTEM":"1",
        "GIT_CONFIG_GLOBAL":"/dev/null","GIT_TERMINAL_PROMPT":"0",
        "GIT_SSH_VARIANT":"ssh","GIT_SSH_COMMAND":ssh_command(key,trust)}


def checked(args,env,timeout=60):
    """Discard raw Git/SSH diagnostics, which may contain private route data."""
    try:
        result=subprocess.run(args,env=env,stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except (OSError,subprocess.TimeoutExpired):
        raise RuntimeError("independent Git/SSH operation unavailable") from None
    need(result.returncode==0 and len(result.stdout)<=MAX_BRIDGE+1024,
         "independent Git/SSH operation refused")
    return result.stdout


def checked_head(run):
    raw=run("ls-remote","--exit-code",CORE_URL,MAIN_REF)
    match=re.fullmatch(rb"([a-f0-9]{40})\trefs/heads/main\n",raw)
    need(match is not None,"canonical remote main is not unique")
    return match[1].decode("ascii")


def ordinary_blob(run,commit,path):
    need(hexstr(commit,40) and path in ("TO_PRIME.md","FROM_PRIME.md"),
         "unreviewed Git object request")
    entry=run("ls-tree",commit,"--",path)
    m=re.fullmatch(rb"100644 blob ([a-f0-9]{40})\t"+path.encode("ascii")+rb"\n",entry)
    need(m is not None,"bridge path is not a unique ordinary blob")
    obj=m[1].decode("ascii")
    raw_size=run("cat-file","-s",obj)
    need(re.fullmatch(rb"[0-9]{1,10}\n",raw_size) is not None,"invalid bridge size")
    size=int(raw_size)
    need(0<size<=MAX_BRIDGE,"bridge object exceeds review bound")
    raw=run("cat-file","blob",obj)
    need(len(raw)==size and git_blob(raw)==obj,"Git object content differs")
    return obj,raw


def observe_with_runner(run,mission,receipt_commit):
    """Pure transport seam: caller owns a trusted isolated Git runner.

    Network window is bounded and fail-closed. A shallow ancestry miss must
    be separately reviewed, not silently widened. No fallback main/ref.
    """
    need(isinstance(mission,PinnedMission) and hexstr(mission.base,40)
         and hexstr(mission.blob,40) and hexstr(receipt_commit,40)
         and mission.base!=receipt_commit,"exact pinned mission and receipt required")
    before=checked_head(run)
    need(before==receipt_commit,"current remote head is not exact receipt")
    run("fetch","--quiet","--no-tags","--no-recurse-submodules",
        "--depth="+str(FETCH_DEPTH),CORE_URL,MAIN_REF)
    fetched=run("rev-parse","--verify","FETCH_HEAD^{commit}")
    need(fetched==(before+"\n").encode("ascii"),"fetched main differs")
    need(run("cat-file","-t",mission.base)==b"commit\n","pinned base is not a commit")
    run("merge-base","--is-ancestor",mission.base,before)
    base_blob,_=ordinary_blob(run,mission.base,"TO_PRIME.md")
    directive_blob,directive=ordinary_blob(run,before,"TO_PRIME.md")
    receipt_blob,receipt=ordinary_blob(run,before,"FROM_PRIME.md")
    need(base_blob==directive_blob==mission.blob,"pinned/current directive differs")
    after=checked_head(run)
    need(after==before,"canonical main advanced during observation")
    blobs=(("TO_PRIME.md",directive_blob),("FROM_PRIME.md",receipt_blob))
    return ReceiptObservation(Snapshot(before,blobs),Snapshot(after,blobs),
         directive,receipt,base_blob,True)


def observe_current(mission,receipt_commit):
    """Fetch exact current canonical Git evidence as the separate LUX account.

    This cannot establish the provenance of PRIME-writable admission or tool
    records. The caller must independently verify current native fences and
    evidence custody; no policy or grant is issued here.
    """
    need(os.geteuid()==LUX_UID,"isolated LUX account required")
    from lux_watcher import identity, trusted, exact, INSTALL, STATE, DEPLOY, HOST_LINE
    account,_=identity()
    need(account.pw_uid==LUX_UID,"unexpected LUX account")
    trust=INSTALL/"known_hosts"
    trusted(trust)
    need(trust.read_bytes()==(HOST_LINE+"\n").encode(),"pinned GitHub host key differs")
    exact(CORE_KEY,LUX_UID,0o600)
    trusted(CORE_PIN)
    pin_stat=exact(CORE_PIN,0,0o640)
    need(pin_stat.st_gid==account.pw_gid,"core public pin group differs")
    with tempfile.TemporaryDirectory(prefix="lux-core-read-",dir=STATE) as folder:
        env=isolated_env(folder,CORE_KEY,trust)
        actual=public_identity(checked(["/usr/bin/ssh-keygen","-y","-f",str(CORE_KEY)],env,15))
        pinned=public_identity(CORE_PIN.read_bytes())
        vault=public_identity(checked(["/usr/bin/ssh-keygen","-y","-f",str(DEPLOY)],env,15))
        need(actual==pinned and actual!=vault,"core credential not distinct and pinned")
        git=["/usr/bin/git","-C",folder,"-c","core.hooksPath=/dev/null",
             "-c","protocol.file.allow=never","-c","protocol.ext.allow=never",
             "-c","protocol.ssh.allow=always","-c","fetch.fsckObjects=true"]
        checked(git+["init","--bare","--quiet","--template="],env)
        def run(*args):
            return checked(git+list(args),env,90)
        return observe_with_runner(run,mission,receipt_commit)
