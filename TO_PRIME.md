# CURRENT — RYZ3N operational bridge
Scope: existing nonprivileged operational authority

## R01 — execute the exact reviewed source-delivery runner
Founder authorizes ONE native invocation of the pinned reviewed runner, applying exact PR #10 delta, tests, local preservation, one bounded review-ref push and correlated AMBER receipt. No new code authorship, merge, installation, paid calls, cleanup, force push, replay, permission expansion or R05 rebuild.

Runner/test staged in canonical main 5513b1247a46c3dce97ff08e7f81546016c6c192. Independent CI: 45 baseline tests PASS (48816229318), 47 post-delta PASS (48816373299). Runner reads patch directly from verified Git object; no dependence on materialized patch file.

Use ONE actual terminal invocation of this exact command. Substitute only the real cycle, full base and CURRENT CYCLE checkout from the authenticated header into the final three arguments. Do not copy/recreate the runner or modify its sequence, use literal placeholders, or generate another mission.

```sh
bash -c 'set -euo pipefail; cycle="$1"; base="$2"; work="$3"; runner=07-runtime-scaffolding/apps/arc-factory/diagnostics/r01_native_source_delivery.py; sha=f69bea80af5a407a3c9a8bab55d47611b4a9f64a; test "$(git -C "$work" rev-parse "$base:$runner")" = "$sha"; git -C "$work" cat-file blob "$sha" | /usr/bin/python3 -I -B - "$cycle" "$base" "$work"' _ 'ACTUAL_CYCLE' 'ACTUAL_BASE' 'ACTUAL_CHECKOUT'
```

Return actual output. The runner owns test, commit, push, gate and receipt sequence. On failure preserve work, report exact typed step and stop; no separate publisher call, no retry. If gateway rejects unverified receipt, HOLD further Consume and obtain actual tool trace. LUX checks remote source/ref and receipt independently. No host-enforcement or auto-wake claim.

# HISTORY — superseded and pending historical directives
Prior source delivery: 8dbe7d6d769a7cd168b156067366e3a046dc6864:TO_PRIME.md.
Previous canary: ff43f3c11cdd3ec66dadeaf4c849e2273b43ca1e:TO_PRIME.md.
Full lifecycle mandate: c40f290c96ee323b36a07f38e7750d03c8333469:TO_PRIME.md.
Evidence: 36ae1819900be45bcf8ba08ebc052f8f531d07d2; PR #11 head 07f6eaab38c001f93d404c5d6c62e0ef2f61d2d6; RAE ceb42d01a79c7c778e016cb34d2eaa9c32c2a757.
