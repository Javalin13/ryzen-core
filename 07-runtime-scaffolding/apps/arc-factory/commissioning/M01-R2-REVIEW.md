# M01-R2 bounded qualification recovery — 2026-12-20

## Observed predecessor

VPS M01-A mission `mission-b7a395a4957d43c3b2f0e5fc4db58dcc`, base `15a36bfb610be535585ea079423da027336360da`, directive blob `65663d97692dceb652e1a0e5f5b2626525bbe248`, receipt `33285447b1703c280ef6789e31864baa4d1960ef`, current AMBER. The VPS durable ledger closed the claim and failed the original qualification. The policy was removed after its hash matched the retained protected preview. PRIME reported no actual effective execution UID and incorrectly reported policy absent. Native dispatch, receipt publication and local reconciliation were demonstrated; the canary objective was not accepted.

## Scope of successor

Founder authorized maximum two fresh read-only cycles on 20 December. Recovery requires exact failed predecessor plan and closed current AMBER receipt. The original qualification tables are retained unmodified. Two additional singleton tables hold one immutable successor program and slots; a different successor, prior replay, active uncertain claim, noncurrent/non-AMBER predecessor, or failed successor cannot grant another program. Existing digest deduplication and one-active-claim boundary remain. Same native scheduler, same actual route, existing manual policy, existing independent acceptance guard. No new controller, no new privileges, no automatic policy creation by installer.

The source-only recovery and disabled-only transactional installer are reviewed candidates, not VPS proof. Offline 103 tests pass (91 prior, 8 recovery cases, 4 cutover tests). The existing installer uses the same protected sources, writer gate, exact native/peer/import checks and maintenance boundary, but is adapted for two replacements and a snapshot of all old claim/mission/qualification rows. The new tables must be empty after migration. An actual VPS `--check` then controlled `--apply` are necessary; no AutoWake until a separate exact policy preview and authorization. No source or canonical directive is published to main by this review delivery.

## Acceptance

M01-R2-A produces one read-only actual native terminal evidence block. M01-R2-B independently checks three installed source SHA256s plus execution identity. Correlate each exact claim with a current GREEN canonical receipt and actual persisted native tool response; a model report or transport receipt alone is not objective evidence. A failed or uncertain cycle halts. B cannot execute before independent acceptance of A is durable. The independently authenticated unattended LUX decision transport remains a separate implementation requirement; interim delivery of a LUX acceptance by Founder remains operator mediated. Full standing recurring automation is not authorized by two qualification canaries.
