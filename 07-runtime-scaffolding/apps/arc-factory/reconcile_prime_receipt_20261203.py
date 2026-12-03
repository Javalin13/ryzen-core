#!/usr/bin/env python3
"""Operator-mediated receipt recovery, as prime. No checkout or source mutation."""
import os,pwd,re,subprocess,sys
from pathlib import Path
REPO="/home/prime/repos/ryzen-core"
BRIDGE="/opt/ryz3n-prime-control/bridge_sync.py"
CLAIM="ccd4bedfc3f036d51b2884b2f63ccbcc847e46d2"
TO="123433abc1ac5cd051df3d587690cf60622d651f"
def git(*args):
    return subprocess.check_output(["/usr/bin/git","-C",REPO,*args],stderr=subprocess.PIPE,timeout=60)
def main():
    if os.geteuid()!=pwd.getpwnam("prime").pw_uid or os.geteuid()==0:raise PermissionError()
    git("fetch","--no-tags","origin","refs/heads/main")
    base=git("rev-parse","FETCH_HEAD").decode().strip()
    if git("rev-parse",base+":TO_PRIME.md").decode().strip()!=TO:raise ValueError("reviewed directive changed")
    if git("rev-parse",CLAIM+"^{commit}").decode().strip()!=CLAIM:raise ValueError("claim unavailable")
    parents=git("show","-s","--format=%P",CLAIM).decode().split()
    if len(parents)!=1:raise ValueError("unexpected parent count")
    parent=parents[0]
    paths=git("diff","--name-only",parent,CLAIM).decode().splitlines()
    if paths!=["FROM_PRIME.md"]:raise ValueError("unexpected changed paths")
    previous=git("show",parent+":FROM_PRIME.md")
    local=git("show",CLAIM+":FROM_PRIME.md")
    append=local.startswith(previous) and len(local)>len(previous)
    print("LOCAL_PARENT="+parent,flush=True)
    print("REMOTE_BASE="+base,flush=True)
    print("LOCAL_APPEND_ONLY="+str(append),flush=True)
    # Never export unreviewed report text; publish only verified technical metadata.
    body=("Operator-mediated recovery; not autonomous PRIME publication.\n"
          "Local claimed receipt commit: "+CLAIM+"\n"
          "Local parent: "+parent+"\n"
          "Remote base at recovery: "+base+"\n"
          "Local changed path: FROM_PRIME.md only.\n"
          "Local append-only against its own parent: "+str(append)+".\n"
          "Original local commit and checkout preserved. Original report text not exported pending review.\n"
          "No VIOLET source patch or tests established by this receipt. Native VIOLET repair remains pending.\n"
          "PRIME previously reported remote publication, but LUX and Founder verified local-only commit. "
          "Automatic execution/reporting and final sync remain unqualified.")
    r=subprocess.run(["/usr/bin/python3","-I",BRIDGE,"publish","--base",base,"--blob",TO,
                      "--id","operator-recovery-ccd4bed-20261203","--status","BLOCKED"],
                     input=body.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=150)
    if r.returncode!=0:raise RuntimeError("bridge publication failed")
    out=r.stdout.decode()
    m=re.search(r"VERIFIED_REMOTE_MAIN=([0-9a-f]{40})",out)
    if not m:raise RuntimeError("bridge readback missing")
    print("REMOTE_PUBLICATION_VERIFIED="+m.group(1))
    print("No VIOLET mutation; original local receipt retained.")
if __name__=="__main__":
    try:main()
    except Exception as e:
        print("BLOCKED: "+type(e).__name__)
        sys.exit(1)
