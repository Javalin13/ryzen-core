# LUX native receipt evidence core — 2026-12-22

Review-only extension of `edbf383f6827192428da21b898c7c6941dcfc730`.

## Observed VPS format calibration

Founder-provided terminal output: SOURCE_INTEGRITY=PASS, 18/18 new tests,
historical_probe_correlated=true, terminal_core=PARSER_COMPATIBILITY_PASS,
historical_git_objects_verified=true, EXAMINER_FORMAT_CALIBRATION=PASS,
AUTOMATIC_WAKE_AUTHORIZED=NO. The source pin was fetched and verified.

Actual Hermes schema includes session_admissions.request_id, principal_id,
target_session_id, lineage_json, payload_json, payload_digest, intent,
status, outcome, owner_epoch and generation. The historical mission cycle
was embedded in automation.identity, event.message_id and text; base and
blob were embedded in text. The raw payload SHA256 comparison was false.
Historical owner epoch was 14. These are calibration observations, not
an admission authorization, and no new native claim was opened.

## Canonical receipt verification

The pinned master_bridge source computes SHA256(disposition + LF + exact
stripped report body). LUX independently retrieved the actual historical
R2-B FROM_PRIME Git object 41b91c0d8736b97395d50a2ec95dc7bcbba0d767 at
d92dbb45f734168e867728135f2f95932423adbe and verified its full byte-level
Git blob hash and the exact historical AMBER report digest. The canonical
report contains one blank line before the installed-file hashes; the older
historical verifier filtered blank lines. Exact digest recomputation
requires preserving that blank line. The historical AMBER proof cannot
satisfy the new GREEN qualification.

The new pure receipt examiner binds stable independent canonical
before/after Git observations, actual bridge bytes, exact base directive
identity and verified ancestry, exact trailing receipt and reviewed report
body. It rejects changed observations, non-GREEN receipts, duplicate
markers, altered content even if the forged digest is recomputed, and
trailing unrelated text. It cannot authenticate its Git observer or prove
native execution on its own.

The admission contract inspection is static/read-only: no runtime module
is imported, no state values containing route or principal are printed.
An exact installed-code digest algorithm must be reviewed before a fresh
admission proof can be accepted. Diagnostic serialization comparisons are
not permission to choose a digest algorithm by guesswork.

Independent development suite: **83/83 PASS** (47 pinned + 18 terminal and
format calibration + 15 receipt + 3 admission inspection tests). Actual
historical receipt byte/probe compatibility also verified separately.
The new tests/inspection have not yet been executed on the VPS.

Remaining: exact native admission contract and implementation, independently
authenticated canonical Git observer, root-controlled trusted admission/tool
evidence custody, route and current-native-fence verification, credential
scope/retirement, deployment rehearsal, Founder commissioning of exactly two
fresh read-only cycles. Source publication alone opens none of these gates.

No production policy, grant, signer request, runtime installation, scheduler,
new mission, or automatic wake is authorized or created.
