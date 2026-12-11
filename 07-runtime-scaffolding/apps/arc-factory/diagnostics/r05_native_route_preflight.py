"""One reviewed, read-only R05 host prerequisite probe with one receipt.

No wake, synthetic Founder message, session access, installation, or privilege
change. Native authority and actual route admission remain unqualified.
"""
import ast
import hashlib
from pathlib import Path
import re
import subprocess
import sys

CONTROL = Path("/opt/ryz3n-prime-control")
GATEWAY = Path("/home/prime/.hermes/hermes-agent/gateway")
DISPATCH_SHA = "ba62cead2f17f152465822eaa096fb3259183029615a3fe7df4e056995d96777"
INTEGRATION_BLOB = "fe11226d7baadefa3a338708e27c2649f4f2d027"
AUTOMATION_BLOB = "d7a26b46fa110e12ef3757249a2e594626cdea94"
INGRESS_BLOB = "35c2534c5323d836129513fac46be3555fa4303e"


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def route_signature(raw):
    tree = ast.parse(raw)
    nodes = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef)
             and n.name == "admit_route_wake"]
    if len(nodes) != 1:
        return False
    args = nodes[0].args
    return ([a.arg for a in args.args] ==
            ["runner", "adapter", "source", "text", "producer", "metadata"]
            and [a.arg for a in args.kwonlyargs] == ["request_id", "replay"]
            and args.vararg is None and args.kwarg is None)


def inspect(control, gateway):
    results = {}
    paths = (
        ("dispatcher", control / "dispatch_freshness.py", DISPATCH_SHA,
         lambda raw: hashlib.sha256(raw).hexdigest()),
        ("integration", control / "mission_context_integration.py", INTEGRATION_BLOB, blob),
        ("native_ingress", gateway / "session_ingress.py", INGRESS_BLOB, blob),
        ("native_automation", gateway / "session_automation.py", AUTOMATION_BLOB, blob),
    )
    for name, path, expected, digest in paths:
        try:
            raw = path.read_bytes()
            actual = digest(raw)
            results[name] = ("PASS" if actual == expected else "MISMATCH") + " " + actual
            if name == "native_automation":
                results["native_route_signature"] = "PASS" if route_signature(raw) else "MISMATCH"
        except (OSError, SyntaxError):
            results[name] = "UNAVAILABLE"
    return results


def main():
    if len(sys.argv) != 4:
        raise SystemExit("BLOCKED: expected cycle base checkout")
    cycle, base, work = sys.argv[1:]
    if not re.fullmatch(r"mission-[a-f0-9]{32}", cycle) or not re.fullmatch(r"[a-f0-9]{40}", base):
        raise SystemExit("BLOCKED: invalid mission identity")
    work = Path(work).resolve(strict=True)
    sys.path.insert(0, str(CONTROL))
    from mission_context import MissionContext
    from mission_context_integration import select_publication_mode, RUNNER_PUBLISHED
    ctx = MissionContext.from_checkout(cycle, base, work)
    if select_publication_mode(ctx.blob) != RUNNER_PUBLISHED:
        raise SystemExit("BLOCKED: host did not select runner publication")
    results = inspect(CONTROL, GATEWAY)
    report = ("R05 native route prerequisite probe; host runner-owned policy selected. "
              "Actual installed file identities and native interface; no route dispatch.\n"
              + "\n".join(f"{key}: {value}" for key, value in results.items())
              + "\nNative authority, standing route authorization, shared claims and automatic cycles remain unqualified.")
    argv, data = ctx.publication("AMBER", report)
    print(report, flush=True)
    subprocess.run(argv, input=data, timeout=145, check=True)


if __name__ == "__main__":
    main()
