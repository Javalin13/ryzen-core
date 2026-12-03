#!/usr/bin/env python3
"""Read only incident trace metadata and unauthenticated NVIDIA DNS/TLS probe.
No raw log text, private identifiers, secrets, inference or writes."""
import os,pwd,re,stat,socket,ssl
from pathlib import Path
from collections import deque
ROOT=Path("/var/lib/violet/.hermes/profiles/violet/logs")
HOST="integrate.api.nvidia.com"
FRAME=re.compile(r'^\s*File "([^"]+)", line (\d+), in ([a-zA-Z_<>][a-zA-Z_0-9<>.]*)\s*$')
EXC=re.compile(r'\b(?:[a-zA-Z_]\w*\.)*(?:APIConnectionError|APITimeoutError|ConnectError|ConnectTimeout|ReadTimeout|RemoteProtocolError|SSLError|RuntimeError|ValueError|TypeError|AttributeError|KeyError|PermissionError|OperationalError|BadRequestError|RateLimitError|AuthenticationError|gaierror|TimeoutError|ConnectionError|HTTPStatusError|OSError|Exception)\b')
CAUSES={
"dns":r"temporary failure in name resolution|name or service not known|getaddrinfo failed|nodename nor servname",
"tls":r"certificate.verify.failed|ssl.cert|tls.handshake",
"connect_refused":r"connection refused|all connection attempts failed",
"network_unreachable":r"network is unreachable|no route to host",
"timeout":r"timed out|timeout",
"remote_disconnect":r"server disconnected|remoteprotocolerror|connection reset",
"toolset_resume":r"resume retains gateway session policy|creation overrides are unsupported on resume",
"toolset_policy":r"toolset.{0,80}(?:policy|mismatch|changed|frozen)",
"invalid_role":r"invalid role|unsupported role|role mismatch",
"session_db":r"database is locked|unable to open database|sqlite_cantopen",
"provider_response":r"api.connection.error|connection error|api returned|provider.{0,50}fail",
"missing_credentials":r"api.key.{0,40}(?:missing|required|not set)|no api key",
}
TIME=re.compile(r'\b(?:2026-12-03[ T])?(?:08|09):[0-5]\d:[0-5]\d(?:[.,]\d+)?')
def scan(name):
    p=ROOT/name
    if p.resolve()!=p:raise PermissionError()
    with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid():raise PermissionError()
        f.seek(max(0,st.st_size-512*1024))
        lines=f.read(512*1024).decode("utf-8","replace").splitlines()
    out=deque(maxlen=65)
    t="unknown"
    for line in lines:
        stamp=TIME.search(line[:40])
        if stamp:t=stamp.group()
        m=FRAME.match(line)
        if m:
            filename=Path(m[1]).name
            if re.fullmatch(r"[a-zA-Z0-9_]+\.py",filename):
                out.append(f"{t} frame {filename}:{m[2]} {m[3]}")
            continue
        kinds=sorted(set(e.group().split(".")[-1] for e in EXC.finditer(line)))
        tags=[k for k,v in CAUSES.items() if re.search(v,line,re.I)]
        if kinds or tags:out.append(f"{t} exception={','.join(kinds) or '-'} reason={','.join(tags) or '-'}")
    print("LOG",name,"safe_matches",len(out))
    for row in out:print(row)
def network():
    try:
        socket.getaddrinfo(HOST,443,type=socket.SOCK_STREAM)
        print("NVIDIA_DNS=PASS")
    except OSError as e:
        print("NVIDIA_DNS=FAIL",type(e).__name__);return
    try:
        with socket.create_connection((HOST,443),timeout=7) as s:
            with ssl.create_default_context().wrap_socket(s,server_hostname=HOST):
                print("NVIDIA_TLS=PASS")
    except OSError as e:print("NVIDIA_TLS=FAIL",type(e).__name__)
if __name__=="__main__":
    if os.geteuid()!=pwd.getpwnam("violet").pw_uid or os.geteuid()==0:raise SystemExit("BLOCKED: run as violet")
    for name in ("errors.log","gateway.log"):
        try:scan(name)
        except Exception as e:print("LOG_BLOCKED",name,type(e).__name__)
    network()
    print("No changes, no model request; network probe outside systemd sandbox.")
