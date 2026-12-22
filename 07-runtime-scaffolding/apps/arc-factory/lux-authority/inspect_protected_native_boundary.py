"""Read-only, pinned installed-Hermes source review aid, not a custody proof.

Run as the unprivileged source owner: never import or execute the inspected
modules. Hashes are the Founder's observed source-map baseline, not trusted
deployment attestations. No state database, profile config, environment,
credentials, service, network or wake policy is accessed.
"""
import argparse
import ast
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat


class Refused(ValueError):
    pass


@dataclass(frozen=True)
class Point:
    section: str
    symbol: str
    first: int
    last: int


@dataclass(frozen=True)
class Source:
    path: str
    sha256: str
    points: tuple


SOURCES = (
    Source("tools/terminal_tool.py",
           "eaefd9ea7abff927274c7664a9d6b93c96dd34d7f1b95b42a3748064ff120ce7",
           (Point("execution", "_get_env_config", 890, 961),
            Point("terminal", "_run_foreground", 1423, 1492),
            Point("terminal", "terminal_tool", 1574, 1709),
            Point("terminal", "_handle_terminal", 1780, 1854))),
    Source("tools/terminal_tool_config.py",
           "7f5886b3e56a2780af893fb0dd375907db42c5db345f52689998bfbf2aba77f4",
           (Point("execution", "_tenv", 305, 312),)),
    Source("tools/terminal_tool_backends.py",
           "503649cd21b78d4a693ad58ecf31d0aea1464474a6cd5f274fbfe787308c4049",
           (Point("execution", "_build_local_env", 137, 138),
            Point("execution", "_create_environment", 299, 324))),
    Source("tools/environments/local.py",
           "0317f6b42f11e8bb268859fe2ea791fdb12f0c1cd81c6a7c4d7504068c6d98da",
           (Point("execution", "_run_bash", 1268, 1327),
            Point("execution", "_spawn_long_lived", 1344, 1359))),
    Source("tools/terminal_tool_result.py",
           "f6eccba8f8259c9586a884c3f3f17a7c2d634a9e38cf3e01a3cadb5c146397a2",
           (Point("terminal", "_verification_evidence", 207, 215),
            Point("terminal", "finalize_foreground_result", 218, 290))),
    Source("tools/terminal_scope.py",
           "9c801db61d6b8de043a8080a90b0e8f4d371dacdff411f64d758bba7496bb1a0",
           (Point("execution", "build_profile_terminal_scope", 169, 249),)),
    Source("gateway/session_automation.py",
           "b5e8ea471d28b3b90fcfaceb60ec5f141bccfd7bb52554e5247c590c5b04cdf7",
           (Point("admission", "admit_automation", 738, 786),
            Point("admission", "admit_route_wake", 971, 1016))),
)
MAX_BYTES = 2 * 1024 * 1024


def read_source(root, relative):
    base = Path(root)
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise Refused("invalid source path")
    path = base.joinpath(rel)
    try:
        # The exact hash is the source baseline; symlinks aren't supported.
        for directory in (base, *[base.joinpath(*rel.parts[:i])
                                    for i in range(1, len(rel.parts))]):
            if not stat.S_ISDIR(directory.lstat().st_mode):
                raise Refused("source directory is not ordinary: " + relative)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= MAX_BYTES:
                raise Refused("source is not a bounded ordinary file: " + relative)
            raw = stream.read(MAX_BYTES + 1)
        if not 0 < len(raw) <= MAX_BYTES:
            raise Refused("source size differs: " + relative)
    except OSError as exc:
        raise Refused("source unavailable: " + relative) from exc
    return raw


def verify(root, sources=SOURCES):
    """Check all pins and exact function identities before returning excerpts."""
    results = []
    for source in sources:
        raw = read_source(root, source.path)
        if hashlib.sha256(raw).hexdigest() != source.sha256:
            raise Refused("source digest differs: " + source.path)
        try:
            code = raw.decode("utf-8")
            tree = ast.parse(code, filename=source.path)
        except (UnicodeError, SyntaxError) as exc:
            raise Refused("source cannot be parsed: " + source.path) from exc
        definitions = [(n.name, n.lineno, n.end_lineno)
                       for n in ast.walk(tree)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for point in source.points:
            if definitions.count((point.symbol, point.first, point.last)) != 1:
                raise Refused("source point differs: " + source.path + ":" + point.symbol)
        results.append((source, code.splitlines()))
    return results


def render(results, sections):
    out = []
    for source, lines in results:
        out.append("SOURCE_SHA256=" + source.sha256 + " " + source.path)
        for point in source.points:
            out.append(f"POINT={point.section} {point.symbol} {point.first}-{point.last}")
            if point.section in sections:
                out.extend(f"{i}: {lines[i-1]}" for i in range(point.first, point.last + 1))
    out.append("PINNED_SOURCE_BASELINE=PASS")
    out.append("LIVE_INDEPENDENT_EVIDENCE_CUSTODY=UNQUALIFIED")
    out.append("PRODUCTION_AUTHORIZED=NO")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/home/prime/.hermes/hermes-agent"))
    parser.add_argument("--section", action="append", default=[],
                        choices=("terminal", "execution", "admission"),
                        help="include exact static source excerpts; verify all files regardless")
    args = parser.parse_args()
    try:
        print(render(verify(args.root), set(args.section)))
    except Refused as exc:
        parser.exit(1, "PINNED_SOURCE_BASELINE=REFUSED " + str(exc) + "\n")


if __name__ == "__main__":
    main()
