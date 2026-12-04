#!/usr/bin/env python3
"""Install/run VIOLET's existing authenticated supervisory protocol over local Unix sockets.
Scoped health/status exchange only. No Owner messages, arbitrary commands, account access or model calls.
Install from a reviewed immutable Git blob as root; endpoints run as their own Unix users.
"""
import hashlib
import json
import os
import pwd
import secrets
import shutil
import socket
import sqlite3
import socketserver
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path("/opt/ryz3n-violet-bridge")
ETC = Path("/etc/ryz3n-violet-bridge")
REPO = "/home/prime/repos/VIOLET-ARC"
SOURCE = "cf5e115ddac4dbb84d7778bada8a916a7c8e4157"
FILES = {
    "arc/bridge/core/supervisory_protocol.py": "5df2fecc10e3f1a783383523f5a96045e0450918",
    "arc/bridge/core/replay_store.py": "9825e26bbf538d5346303efee45e93c89c79e422",
}
USERS = {"prime": "prime", "arc": "violet"}
GATEWAY = "hermes-violet-gateway.service"
LIMIT = 16384
WORK_OPS = frozenset({"capacity", "recovery", "canon_reference"})

def run(*args, **kw):
    return subprocess.run(args, check=True, **kw)

def peer(role):
    return "arc" if role == "prime" else "prime"

def uid(role):
    return pwd.getpwnam(USERS[role]).pw_uid

def name(role):
    return "ryz3n-violet-bridge-" + role

def address(role):
    return "/run/" + name(role) + "/peer.sock"

def own_role():
    roles = [role for role in USERS if uid(role) == os.geteuid()]
    if len(roles) != 1:
        raise PermissionError("run as prime or violet, not root")
    return roles[0]

def private_endpoint(role):
    sys.path.insert(0, str(ROOT))
    from arc.bridge.core.supervisory_protocol import SupervisoryEndpoint
    if own_role() != role:
        raise PermissionError("wrong endpoint user")
    credentials = Path(os.environ["CREDENTIALS_DIRECTORY"])
    return SupervisoryEndpoint(
        state_path=Path("/var/lib") / name(role) / "supervision.sqlite3",
        arc="violet", profile="violet", role=role,
        signing_key=(credentials / "signing.key").read_bytes(),
        peer_key=(credentials / "peer.key").read_bytes(),
    )

def read_message(stream):
    raw = stream.readline(LIMIT + 1)
    if not raw or len(raw) > LIMIT or not raw.endswith(b"\n"):
        raise ValueError("invalid frame")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("object required")
    return value

def write_message(stream, value):
    raw = json.dumps(value, separators=(",", ":"), sort_keys=True).encode() + b"\n"
    if len(raw) > LIMIT:
        raise ValueError("oversized response")
    stream.write(raw)
    stream.flush()

def peer_uid(conn):
    return struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]

def exchange(role, target, body):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(8)
        conn.connect(address(target))
        if peer_uid(conn) != uid(target):
            raise PermissionError("unexpected peer Unix identity")
        with conn.makefile("rwb") as stream:
            write_message(stream, body)
            return read_message(stream)

def actual_status(role, operation):
    if operation not in ("health", "status"):
        return "unavailable"
    if role == "arc":
        return "ok" if subprocess.run(
            ["/usr/bin/systemctl", "is-active", "--quiet", GATEWAY],
            timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode == 0 else "blocked"
    # This is PRIME's supervisory endpoint health, not an inference/service claim.
    return "ok"

def actual_work(role, operation):
    """Bounded real work executed under PRIME's service identity, never a shell or model prompt."""
    if operation not in WORK_OPS:
        return actual_status(role, operation), None
    if role != "prime":
        return "unavailable", None
    try:
        if operation == "capacity":
            mem = next(int(x.split()[1]) for x in Path("/proc/meminfo").read_text().splitlines()
                       if x.startswith("MemAvailable:"))
            return "ok", {"disk_free_bytes": shutil.disk_usage("/var/lib").free,
                          "memory_available_kib": mem}
        if operation == "recovery":
            def active(unit):
                return subprocess.run(["/usr/bin/systemctl","is-active","--quiet",unit],
                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=1.5).returncode == 0
            details = {"gateway_active": active(GATEWAY),
                       "prime_bridge_active": active(name("prime")+".service"),
                       "arc_bridge_active": active(name("arc")+".service")}
            return ("ok" if all(details.values()) else "blocked"), details
        if operation == "canon_reference":
            meta = json.loads((ROOT/"canon-reference.json").read_text())
            valid = hashlib.sha256((ROOT/"canon-reference.md").read_bytes()).hexdigest() == meta["sha256"]
            return ("ok" if valid else "blocked"), {"revision":meta["revision"],"sha256":meta["sha256"],"verified":valid}
    except Exception:
        return "unavailable", None
    return "unavailable", None


def initiate(role, endpoint, operation):
    if operation not in ("health", "status") and not (role == "arc" and operation in WORK_OPS):
        raise ValueError("operation not exposed")
    request = endpoint.new_request(operation)
    response = exchange(role, peer(role), request)
    if set(response) != {"ack", "result"}:
        raise ValueError("invalid peer reply")
    endpoint.accept_reply(response["ack"])
    phase = endpoint.accept_reply(response["result"])
    if phase != "completed":
        raise ValueError("incomplete result")
    reply = {"phase": phase, "operation": operation, "peer": peer(role),
             "status": response["result"]["status"], "request_id": request["request_id"]}
    if "details" in response["result"]:
        reply["details"] = response["result"]["details"]
    return reply

def serve(role):
    endpoint = private_endpoint(role)
    path = Path(address(role))
    if path.exists():
        if not stat.S_ISSOCK(path.lstat().st_mode) or path.lstat().st_uid != uid(role):
            raise PermissionError("unexpected socket path")
        path.unlink()

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(8)
            try:
                caller = peer_uid(self.request)
                if caller not in (uid(role), uid(peer(role))):
                    return
                body = read_message(self.rfile)
                if caller == uid(role) and body == {"local_operation": "recover_first_delivery"}:
                    if role != "arc":
                        raise PermissionError("ARC only")
                    from arc.bridge.core.supervisory_protocol import send_activation_report
                    record = ROOT / "first-delivery-recovery.json"
                    st = record.lstat()
                    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
                        raise PermissionError("untrusted recovery receipt")
                    event = json.loads(record.read_text())
                    if set(event) != {"event_id", "stage"} or event["stage"] != "channel_accepted":
                        raise ValueError("invalid recovery receipt")
                    accepted = send_activation_report(endpoint, event, lambda req: exchange(role, peer(role), req))
                    reply = {"status": accepted, "stage": event["stage"], "event_id": event["event_id"]}
                elif caller == uid(role):
                    if set(body) != {"local_operation"}:
                        raise ValueError("local operation only")
                    reply = initiate(role, endpoint, body["local_operation"])
                    print("SIGNED EXCHANGE", reply["peer"], reply["operation"],
                          reply["phase"], reply["status"], reply["request_id"], flush=True)
                elif body.get("operation") == "activation_report":
                    from arc.bridge.core.supervisory_protocol import accept_activation_report
                    reply = accept_activation_report(endpoint, body)
                    print("ACTIVATION REPORT ACCEPTED", body["details"]["stage"], body["details"]["event_id"], flush=True)
                else:
                    request_id = endpoint.accept_request(body)
                    ack = endpoint.acknowledge(request_id)
                    status, details = actual_work(role, body["operation"])
                    result = endpoint.complete(request_id, status, details)
                    reply = {"ack": ack, "result": result}
                    print("AUTHENTICATED REQUEST", body["sender"], body["operation"],
                          result["status"], request_id, flush=True)
                write_message(self.wfile, reply)
            except Exception as exc:
                # Never log incoming payload or secret values.
                print("BRIDGE REJECTED", type(exc).__name__, flush=True)
                try:
                    write_message(self.wfile, {"error": "rejected"})
                except Exception:
                    pass

    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True
        request_queue_size = 8

    with Server(str(path), Handler) as server:
        # Traversable socket directory, kernel peer-UID checks before any payload,
        # then scoped HMAC/replay/correlation checks. No public network listener.
        path.chmod(0o666)
        print("SUPERVISORY ENDPOINT READY", role, flush=True)
        server.serve_forever()

def probe(operation="health"):
    role = own_role()
    if operation not in ("health", "status") and not (role == "arc" and operation in WORK_OPS):
        raise ValueError("operation not exposed")
    reply = exchange(role, role, {"local_operation": operation})
    if reply.get("phase") != "completed" or (operation not in WORK_OPS and reply.get("status") != "ok"):
        raise RuntimeError("peer exchange did not complete with ok")
    print(json.dumps(reply, sort_keys=True))

def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def systemd(unit, body):
    p = Path("/etc/systemd/system") / unit
    if p.exists():
        raise FileExistsError(str(p))
    p.write_text(body)
    p.chmod(0o644)
    return p

def install(recover=False):
    if os.geteuid() != 0:
        raise PermissionError("Founder root installation required")
    for role in USERS:
        uid(role)
    if uid("prime") == uid("arc"):
        raise PermissionError("endpoint users must differ")
    run("/usr/bin/systemctl", "is-active", "--quiet", GATEWAY)
    if recover:
        for p in (ROOT, ETC, ROOT / "arc", ROOT / "arc/bridge", ROOT / "arc/bridge/core"):
            info = p.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
                raise PermissionError("unexpected bridge directory: " + str(p))
        for role in USERS:
            p = ETC / (role + ".key")
            info = p.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1 or info.st_size != 32):
                raise PermissionError("unexpected bridge key metadata")
    elif ROOT.exists() or ETC.exists():
        raise SystemExit("Existing bridge installation detected; use the existing probe or reviewed recovery.")
    units = [name(r) + suffix for r in USERS for suffix in (".service", "-probe.service", "-probe.timer")]
    if any((Path("/etc/systemd/system") / u).exists() for u in units):
        raise SystemExit("Existing bridge units detected; no changes made.")
    # All source is checked against immutable known Git blob identities before privileged install.
    sources = {}
    for path, expected in FILES.items():
        data = run("/usr/sbin/runuser", "-u", "prime", "--", "/usr/bin/git",
                   "-C", REPO, "show", SOURCE + ":" + path, capture_output=True).stdout
        if blob(data) != expected:
            raise SystemExit("Protocol source hash mismatch: " + path)
        compile(data, path, "exec")
        sources[path] = data
    code = Path(__file__).read_bytes()
    compile(code, str(__file__), "exec")
    made_units = []
    try:
        # Shared immutable code must be traversable/readable by both identities,
        # even when the operator runs installation under umask 077.
        if not recover:
            ROOT.mkdir(mode=0o755)
            ETC.mkdir(mode=0o700)
        ROOT.chmod(0o755)
        ETC.chmod(0o700)
        def write_source(p, data, allowed_hashes):
            if recover:
                info = p.lstat()
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                        or info.st_mode & 0o022 or info.st_nlink != 1
                        or blob(p.read_bytes()) not in allowed_hashes):
                    raise PermissionError("unexpected installed source: " + str(p))
            fd, temp = tempfile.mkstemp(dir=p.parent, prefix=".bridge-source-")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                    os.fchmod(f.fileno(), 0o644)
                os.replace(temp, p)
            finally:
                if os.path.exists(temp):
                    os.unlink(temp)
        write_source(ROOT / "native_supervision.py", code,
                     {blob(code), "c6d30f879ab218803b682d34d93d59cb71502dd4"})
        for package in ("arc", "arc/bridge", "arc/bridge/core"):
            p = ROOT / package
            if not recover:
                p.mkdir(mode=0o755)
            p.chmod(0o755)
            write_source(p / "__init__.py", b"", {blob(b"")})
        for path, data in sources.items():
            write_source(ROOT / path, data, {FILES[path]})
        if not recover:
            for r in USERS:
                p = ETC / (r + ".key")
                fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(secrets.token_bytes(32))
                    os.fchmod(f.fileno(), 0o600)
        for role, user in USERS.items():
            for p in [ROOT / "native_supervision.py", *[ROOT / f for f in FILES],
                      *[ROOT / pkg / "__init__.py" for pkg in ("arc", "arc/bridge", "arc/bridge/core")]]:
                run("/usr/sbin/runuser", "-u", user, "--", "/usr/bin/test", "-r", str(p))
        print("PASS: shared bridge source readable by both service identities; private keys retained" if recover
              else "PASS: shared bridge source readable by both service identities", flush=True)
        for role, user in USERS.items():
            base = name(role)
            common = f"""User={user}
Group={pwd.getpwnam(user).pw_gid}
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
RestrictAddressFamilies=AF_UNIX
UMask=0077
"""
            made_units.append(systemd(base + ".service", f"""[Unit]
Description=RYZ3N VIOLET authenticated supervisory endpoint ({role})
After=local-fs.target
[Service]
Type=simple
{common}RuntimeDirectory={base}
RuntimeDirectoryMode=0755
StateDirectory={base}
StateDirectoryMode=0700
LoadCredential=signing.key:{ETC}/{role}.key
LoadCredential=peer.key:{ETC}/{peer(role)}.key
ExecStart=/usr/bin/python3 -I {ROOT}/native_supervision.py serve {role}
Restart=on-failure
RestartSec=3
[Install]
WantedBy=multi-user.target
"""))
            made_units.append(systemd(base + "-probe.service", f"""[Unit]
Description=RYZ3N VIOLET authenticated peer health exchange ({role})
After={base}.service
Requires={base}.service
[Service]
Type=oneshot
{common}ExecStart=/usr/bin/python3 -I {ROOT}/native_supervision.py probe health
"""))
            made_units.append(systemd(base + "-probe.timer", f"""[Unit]
Description=Automatic RYZ3N VIOLET peer health exchange ({role})
[Timer]
OnBootSec=2min
OnUnitActiveSec=1h
Unit={base}-probe.service
[Install]
WantedBy=timers.target
"""))
        run("/usr/bin/systemctl", "daemon-reload")
        run("/usr/bin/systemctl", "enable", "--now", *[name(r) + ".service" for r in USERS])
        import time
        for _ in range(100):
            if all(Path(address(r)).is_socket() for r in USERS):
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("bridge sockets did not start")
        for role in USERS:
            print("LIVE SIGNED EXCHANGE", role, flush=True)
            run("/usr/sbin/runuser", "-u", USERS[role], "--", "/usr/bin/python3", "-I",
                str(ROOT / "native_supervision.py"), "probe", "health")
        run("/usr/bin/systemctl", "enable", "--now", *[name(r) + "-probe.timer" for r in USERS])
    except BaseException:
        # Capture relevant diagnostic output before rollback. The endpoints log
        # only status, request IDs and exception classes, not credentials or payloads.
        for role in USERS:
            subprocess.run(["/usr/bin/journalctl", "-u", name(role) + ".service",
                            "-n", "12", "--no-pager", "-o", "cat"], check=False)
        # Roll back only units created in this install; never change VIOLET/PRIME gateways or memory.
        for p in reversed(made_units):
            subprocess.run(["/usr/bin/systemctl", "disable", "--now", p.name],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            p.unlink(missing_ok=True)
        subprocess.run(["/usr/bin/systemctl", "daemon-reload"])
        # Preserve root-owned source/key and isolated ledgers for recovery. No automatic deletion.
        print("Bridge installation failed; new units rolled back, diagnostic source/state retained.", flush=True)
        raise
    print("PASS: both independent Unix identities completed signed request/ack/result exchanges.")
    print("PASS: automatic hourly peer health timers enabled.")
    print("No Owner binding, gateway source, existing credentials, or personal memory changed.")
    print("Scope: live status/health bridge; native agent tool dispatch and LUX continuous sync are not proven.")

if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] in ("install", "recover"):
        install(recover=sys.argv[1] == "recover")
    elif len(sys.argv) == 3 and sys.argv[1] == "serve":
        serve(sys.argv[2])
    elif sys.argv[1:2] == ["probe"] and len(sys.argv) in (2, 3):
        probe(sys.argv[2] if len(sys.argv) == 3 else "health")
    else:
        raise SystemExit("usage: native_supervision.py install | recover | serve ROLE | probe [health|status]")
