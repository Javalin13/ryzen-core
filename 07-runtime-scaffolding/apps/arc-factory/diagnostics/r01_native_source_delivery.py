"""One explicitly authorized R01 source-delivery action, not a controller.

Read the exact patch from the admitted Git object, not a model-reconstructed
command or an optional worktree file. Never install, merge, force-push, clean
up, retry or grant authority. The native host still owns mission admission
and final receipt verification. This runner is deliberately narrow.
"""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = "07-runtime-scaffolding/apps/arc-factory/"
PATCH = ROOT + "diagnostics/R01-NATIVE-SOURCE-DELIVERY-20261211.patch"
SOURCE = ROOT + "mission_publication_gate.py"
TEST = ROOT + "test_mission_publication_gate.py"
OLD = ("2ad6be204ddb8d1bc0c8425a42451a00bb505d4e",
       "3fe4ffb2b79dc2d3838a383beb5fc004a2c81f89")
NEW = ("1f4c34356d6fa53bdfc462eaa6e975bd1526bc70",
       "afae5dd7b24963fa2218635710939d78699f9c5a")
PATCH_BLOB = "3c73c83f802aa0a8de2e51b20c549aa44edc2427"
GUARD_BLOB = "3d37d4e19680c35517ec7c45fc8d116b7a709915"
EXPECTED_TESTS = 47
REPO = Path("/home/prime/repos/ryzen-core")
PYTHON = "/usr/bin/python3"
PUBLISHER = "/opt/ryz3n-prime-control/bridge_sync.py"


class Blocked(Exception):
    pass


def require(ok, stage):
    if not ok:
        raise Blocked(stage)


def run(stage, args, *, cwd, data=None, timeout=60):
    # No raw stderr or environment/credentials in receipts.
    try:
        r = subprocess.run(args, cwd=cwd, input=data, capture_output=True,
                           timeout=timeout, env={**os.environ,
                           "GIT_TERMINAL_PROMPT": "0"}, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Blocked(stage + ":" + type(exc).__name__) from None
    if r.returncode:
        raise Blocked(f"{stage}:exit={r.returncode}")
    return r.stdout


def git(work, *args, data=None, stage="git"):
    return run(stage, ["/usr/bin/git", "-C", str(work), *args],
               cwd=work, data=data)


def line(raw):
    return raw.decode("ascii").strip()


def blob_hash(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def pinned_blob(work, base, path, expected):
    require(re.fullmatch(r"[a-f0-9]{40}", base) is not None, "invalid_base")
    require(line(git(work, "rev-parse", base + ":" + path,
                     stage="pinned_tree")) == expected, "pinned_tree_mismatch:" + path)
    raw = git(work, "cat-file", "blob", expected, stage="pinned_blob")
    require(blob_hash(raw) == expected, "pinned_bytes_mismatch:" + path)
    return raw


def validate_identity(cycle, base):
    require(re.fullmatch(r"mission-[a-f0-9]{32}", cycle) is not None,
            "invalid_cycle")
    require(re.fullmatch(r"[a-f0-9]{40}", base) is not None, "invalid_base")


def validate_test_output(raw, expected=EXPECTED_TESTS):
    result = raw.decode("utf-8", errors="replace")
    matches = re.findall(r"^Ran (\d+) tests? in [0-9.]+s$", result, re.M)
    require(matches == [str(expected)] and result.rstrip().endswith("\nOK"),
            "unexpected_test_result")
    return matches[0]


def check_delta(work, *, committed=False, base=None):
    if committed:
        paths = git(work, "diff", "--no-renames", "--name-only", "-z",
                    base, "HEAD", "--", stage="committed_scope")
    else:
        paths = git(work, "diff", "--cached", "--no-renames", "--name-only",
                    "-z", "--", stage="staged_scope")
    require(set(paths.split(b"\0")) - {b""} == {SOURCE.encode(), TEST.encode()},
            "unexpected_delta_scope")


def prepare(work, base):
    require(not git(work, "status", "--porcelain=v1", "--untracked-files=all"),
            "dirty_checkout")
    patch = pinned_blob(work, base, PATCH, PATCH_BLOB)
    for path, expected in zip((SOURCE, TEST), OLD):
        pinned_blob(work, base, path, expected)
        require(blob_hash((work / path).read_bytes()) == expected,
                "baseline_worktree_mismatch:" + path)
    pinned_blob(work, base, ROOT + "master_alignment_guard.py", GUARD_BLOB)
    require(blob_hash((work / (ROOT + "master_alignment_guard.py")).read_bytes())
            == GUARD_BLOB, "guard_worktree_mismatch")
    git(work, "apply", "--index", "--check", "-", data=patch, stage="patch_check")
    git(work, "apply", "--index", "-", data=patch, stage="patch_apply")
    check_delta(work)
    for path, expected in zip((SOURCE, TEST), NEW):
        require(blob_hash((work / path).read_bytes()) == expected,
                "result_blob_mismatch:" + path)
    print("prepared_exact_reviewed_delta", flush=True)


def execute(cycle, base, work):
    validate_identity(cycle, base)
    require(os.geteuid() != 0, "root_not_allowed")
    work = Path(work).resolve(strict=True)
    require(line(git(work, "rev-parse", "--show-toplevel")) == str(work),
            "checkout_mismatch")
    common = Path(line(git(work, "rev-parse", "--path-format=absolute",
                           "--git-common-dir"))).resolve()
    expected_common = Path(line(git(REPO, "rev-parse", "--path-format=absolute",
                                    "--git-common-dir"))).resolve()
    require(common == expected_common and work != REPO.resolve(),
            "not_admitted_linked_checkout")
    require(line(git(work, "rev-parse", "HEAD")) == base, "head_mismatch")
    blob = line(git(work, "rev-parse", base + ":TO_PRIME.md"))
    require(re.fullmatch(r"[a-f0-9]{40}", blob) is not None, "directive_blob")
    prepare(work, base)
    # unittest writes its summary to stderr, so use merged output here.
    try:
        test = subprocess.run([PYTHON, "-B", "-m", "unittest", "discover",
                               "-s", ROOT, "-p", "test_*.py"], cwd=work,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=120, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Blocked("regression:" + type(exc).__name__) from None
    require(test.returncode == 0, f"regression:exit={test.returncode}")
    count = validate_test_output(test.stdout)
    print("regression_tests=" + count + " PASS", flush=True)
    check_delta(work)
    git(work, "diff", "--quiet", stage="unstaged_delta")
    require(not git(work, "ls-files", "--others", "--exclude-standard"),
            "untracked_delta")
    for path, expected in zip((SOURCE, TEST), NEW):
        require(blob_hash((work / path).read_bytes()) == expected and
                line(git(work, "rev-parse", ":" + path)) == expected,
                "post_test_blob_mismatch:" + path)
    sys.path.insert(0, str(work / ROOT))
    from mission_publication_gate import approved_origin, PublicationPolicy, verify_publication
    require(approved_origin(work), "origin_not_approved")
    git(work, "commit", "-m", "R01: deliver reviewed push-origin policy and regression tests",
        stage="commit")
    head = line(git(work, "rev-parse", "HEAD"))
    require(line(git(work, "rev-parse", "HEAD^")) == base, "unexpected_parent")
    check_delta(work, committed=True, base=base)
    for path, expected in zip((SOURCE, TEST), NEW):
        pinned_blob(work, head, path, expected)
    require(not git(work, "status", "--porcelain=v1", "--untracked-files=all"),
            "post_commit_dirty")
    local = "recovery/r01-native-" + cycle
    git(work, "branch", "--no-track", local, head, stage="preserve_local")
    ref = "refs/heads/review/r01-native-source-delivery-" + cycle[8:]
    print("local_ref=" + local + " source_commit=" + head, flush=True)
    require(approved_origin(work), "origin_changed")
    # Reject an existing destination, including a previous uncertain attempt.
    require(not git(work, "ls-remote", "--heads", "origin", ref,
                    stage="new_ref_check"), "review_ref_already_exists")
    git(work, "push", "--no-follow-tags", "origin", head + ":" + ref, stage="push")
    policy = PublicationPolicy(cycle, base, blob, ref, (SOURCE, TEST), (SOURCE, TEST))
    result = verify_publication(work, policy)
    require(result.delivery_verified and result.evidence.head == head,
            "publication_gate:" + result.reason)
    print("verified_remote_source=" + head, flush=True)
    report = (f"Native PRIME delivery of LUX-reviewed PR #10 delta using versioned runner. "
              f"Actual {count} regression tests PASS; source commit={head}; remote ref={ref}; "
              f"source blob={NEW[0]}; test blob={NEW[1]}; local recovery ref={local}; "
              "publication gate verified. No deployment.")
    raw = run("receipt_publish", [PYTHON, "-I", PUBLISHER, "publish",
              "--base", base, "--blob", blob, "--id", cycle, "--status", "AMBER"],
              cwd=work, data=report.encode(), timeout=145)
    output = raw.decode("ascii", errors="replace")
    require(re.search(r"PUBLISHED_COMMIT=[a-f0-9]{40} VERIFIED_REMOTE_MAIN=[a-f0-9]{40}", output)
            is not None, "receipt_output_unverified")
    print(output.strip(), flush=True)


def main():
    if len(sys.argv) != 4:
        raise SystemExit("BLOCKED: expected cycle base checkout")
    try:
        execute(*sys.argv[1:])
    except Blocked as exc:
        print("BLOCKED: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
    except (OSError, ValueError, ImportError) as exc:
        print("BLOCKED: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
