# CURRENT — RYZ3N operational bridge
Scope: existing nonprivileged operational authority

## R01 — single-call native execution and publication canary
Founder authorizes ONE read-only diagnostic plus existing correlated AMBER receipt. Operator publisher/verifier test 800776b7eb574f8592ae6ac530615b7472c51ce7 passed; prior native turn stopped after terminal output without receipt. No new code, paid calls, runtime mutation, restart, cleanup, replay or R05 rebuild.

Use the actual terminal tool ONCE to execute the following shell sequence together. Substitute the three real values from the authenticated mission header (cycle, full base and CURRENT CYCLE checkout) before invoking the tool; never execute literal placeholders or generate another mission. Use the existing service account. No separate publisher tool call.

```sh
set -eu
cycle='ACTUAL_CYCLE'
base='ACTUAL_BASE'
work='ACTUAL_CHECKOUT'
test "$(git -C "$work" rev-parse HEAD)" = "$base"
blob=$(git -C "$work" rev-parse "$base:TO_PRIME.md")
hashes=$(sha256sum /opt/ryz3n-prime-control/dispatch_freshness.py /opt/ryz3n-prime-control/bridge_sync.py)
printf 'Native PRIME terminal diagnostic: actual installed controller hashes:\n%s\n' "$hashes" | /usr/bin/python3 -I /opt/ryz3n-prime-control/bridge_sync.py publish --base "$base" --blob "$blob" --id "$cycle" --status AMBER
```

Actual terminal output must show publisher success with remote commit. If any step fails report exact sanitized error and stop; do not retry an uncertain effect. Do not narrate before execution or substitute a prose report for the command. Existing gateway independently verifies exact receipt. LUX checks remote evidence. This tests single-call execution/publication, not automatic wake or generic host finalization. One attempt only; if no verified receipt, HOLD further Consume.

# HISTORY — superseded and pending historical directives
Previous diagnostic: fe75e55cdc4e19a77f7567164daefe7531bfebff:TO_PRIME.md.
Full lifecycle mandate: c40f290c96ee323b36a07f38e7750d03c8333469:TO_PRIME.md.
Evidence: 800776b7eb574f8592ae6ac530615b7472c51ce7; RAE a79af6d32ad11d6c11b6467df47ddeb4481ef837. No R05 rebuild until LUX review.
