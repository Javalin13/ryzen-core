# CURRENT — RYZ3N operational bridge
Scope: existing nonprivileged operational authority

## R01 — one native source-delivery action
Founder authorizes applying exact reviewed PR #10 delta, tests, local preservation, one new review ref push and correlated AMBER receipt. Native diagnostic 565d6f7 accepted; independent candidate CI 42/42. No merge, installation, paid calls, cleanup, force push, replay, other changes or R05 rebuild.

Use ONE actual terminal tool invocation for the entire shell sequence below. Substitute real cycle, full base and CURRENT CYCLE checkout from authenticated header; never literal placeholders or generate another mission. No separate publisher call. This is delivery of LUX-reviewed code, not independent code authorship.

```sh
set -eu
export GIT_TERMINAL_PROMPT=0
cycle='ACTUAL_CYCLE'
base='ACTUAL_BASE'
work='ACTUAL_CHECKOUT'
cd -- "$work"
test "$(git rev-parse --show-toplevel)" = "$work"
test "$(git rev-parse HEAD)" = "$base"
test -z "$(git status --porcelain --untracked-files=all)"
blob=$(git rev-parse "$base:TO_PRIME.md")
d=07-runtime-scaffolding/apps/arc-factory
p="$d/mission_publication_gate.py"
t="$d/test_mission_publication_gate.py"
patch="$d/diagnostics/R01-NATIVE-SOURCE-DELIVERY-20261211.patch"
test "$(git hash-object "$patch")" = 3c73c83f802aa0a8de2e51b20c549aa44edc2427
test "$(git hash-object "$p")" = 2ad6be204ddb8d1bc0c8425a42451a00bb505d4e
test "$(git hash-object "$t")" = 3fe4ffb2b79dc2d3838a383beb5fc004a2c81f89
git apply --index --check "$patch"
git apply --index "$patch"
test "$(git hash-object "$p")" = 1f4c34356d6fa53bdfc462eaa6e975bd1526bc70
test "$(git hash-object "$t")" = afae5dd7b24963fa2218635710939d78699f9c5a
test "$(git diff --cached --name-only)" = "$(printf '%s\n%s\n' "$p" "$t")"
out=$(/usr/bin/python3 -B -m unittest discover -s "$d" -p 'test_*.py' 2>&1) || { printf '%s\n' "$out"; exit 1; }
printf '%s\n' "$out"
printf '%s\n' "$out" | grep -q '^Ran 42 tests'
printf '%s\n' "$out" | grep -qx 'OK'
git diff --quiet
test -z "$(git ls-files --others --exclude-standard)"
/usr/bin/python3 -B -I -c 'import sys; sys.path.insert(0,sys.argv[1]); from mission_publication_gate import approved_origin; assert approved_origin(".")' "$work/$d"
git commit -m 'R01: deliver reviewed push-origin policy and regression tests'
head=$(git rev-parse HEAD)
test "$(git rev-parse "HEAD:$p")" = 1f4c34356d6fa53bdfc462eaa6e975bd1526bc70
test "$(git rev-parse "HEAD:$t")" = afae5dd7b24963fa2218635710939d78699f9c5a
test "$(git diff --name-only "$base" HEAD)" = "$(printf '%s\n%s\n' "$p" "$t")"
test -z "$(git status --porcelain --untracked-files=all)"
git branch --no-track "recovery/r01-native-$cycle" "$head"
ref="refs/heads/review/r01-native-source-delivery-${cycle#mission-}"
git push origin "$head:$ref"
/usr/bin/python3 -B -I -c 'import sys; sys.path.insert(0,sys.argv[1]); from mission_publication_gate import PublicationPolicy,verify_publication; cycle,base,blob,ref,p,t=sys.argv[2:]; r=verify_publication(".",PublicationPolicy(cycle,base,blob,ref,(p,t),(p,t))); print("gate="+r.reason); assert r.delivery_verified' "$work/$d" "$cycle" "$base" "$blob" "$ref" "$p" "$t"
printf 'Native PRIME delivery of LUX-reviewed PR #10 delta. Actual 42 tests PASS; source commit=%s; remote ref=%s; source blob=1f4c34356d6fa53bdfc462eaa6e975bd1526bc70; test blob=afae5dd7b24963fa2218635710939d78699f9c5a; local recovery ref retained; publication gate verified. No deployment.\n' "$head" "$ref" | /usr/bin/python3 -I /opt/ryz3n-prime-control/bridge_sync.py publish --base "$base" --blob "$blob" --id "$cycle" --status AMBER
```

On any failure stop, preserve actual artifacts and report exact sanitized failing step; no retry or invented success. LUX checks source/ref and receipt independently. No host-enforcement or auto-wake claim.

# HISTORY — superseded and pending historical directives
Previous canary: ff43f3c11cdd3ec66dadeaf4c849e2273b43ca1e:TO_PRIME.md.
Full lifecycle mandate: c40f290c96ee323b36a07f38e7750d03c8333469:TO_PRIME.md.
Evidence: 565d6f713dbea5abd2fdf160b7aedc2e8eaa3651; PR #10 head 9a3c4e518f10fcd8574b5416b9fbcb8f654be50c; RAE 67779436bcd4b155e307f539975ecf151062d69e.
