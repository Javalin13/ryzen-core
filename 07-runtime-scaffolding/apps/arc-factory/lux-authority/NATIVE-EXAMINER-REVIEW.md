# LUX native evidence examiner — incremental review checkpoint

Date: 2026-12-22 (Europe/Brussels). Status: **REVIEW ONLY**. Base:
`b97e2632c5a9643c14d12f29ebc30a4bd9909c48`.

## Observed VPS rehearsal

Founder supplied terminal screenshot from the pinned candidate rehearsal:
PIN_VERIFIED=PASS, SOURCE_INTEGRITY=PASS, 47 tests OK (13.888s),
READ_ONLY_LIVE_BACKUP=PASS, EXACT_HISTORICAL_R2_GATE=PASS,
SYNTHETIC_SIGNED_CYCLE_1=PASS, SYNTHETIC_SIGNED_CYCLE_2=PASS,
HISTORICAL_LEDGER_PRESERVED=PASS, REHEARSAL_SIGNED_BUDGET=2,
PRODUCTION_POLICY_CREATED=NO, PRODUCTION_CLAIMS_WRITTEN_BY_REHEARSAL=NO,
AUTOMATIC_WAKE_AUTHORIZED=NO, VPS_CANDIDATE_QUALIFICATION=PASS.
Source is Founder-provided terminal output, not direct LUX access to VPS.
This qualifies the temporary-copy rehearsal only, not a deployed service.

## New source

- `lux_native_examiner.py`: query-only snapshot reader for a unique exact
  terminal result, persisted session ancestry, unique preceding assistant
  tool call, exact reviewed command SHA256 and complete canonical argument
  SHA256. A distinct reviewed marker and byte-exact output are mandatory.
  It emits the four terminal hashes/identifiers needed by the handoff summary.
  It cannot grant authority, execute a tool, or independently identify which
  admission is legitimate.
- `calibrate_native_examiner.py`: uses the existing historical R2-B verifier
  to inspect the actual native record format without emitting raw payload,
  command, argument, session/route, or result values. It maps known mission
  identifiers to structural paths, records whether the payload digest matches
  the raw hash, and checks historical Git objects. An observed expected
  transcript is permitted only for this historical format calibration, never
  to authorize fresh execution. No new mission or decision.
- `test_lux_native_examiner.py` and `test_calibrate_native_examiner.py`:
  18 new targeted synthetic tests, including false output, changed arguments,
  duplicate result/call, missing lineage, nonzero exit, duplicate JSON key,
  and refusal to operate without a query-only snapshot.

Independent LUX development run: **65 tests passed**, consisting of the 47
pinned signature/ledger/handoff tests and 18 new tests. VPS deployment and
new-format calibration remain **unverified**. This branch is not main.

## Next gate

Run format calibration as PRIME against historical records with no writes.
Use its redacted output to pin exact native admission metadata and field
correlation; implement and adversarially test independent admission and
canonical current Git receipt proof. The caller must independently verify
current route/fences, reviewed probe expectations and trusted evidence
custody before any root grant is even considered. A same-UID mutable
SQLite transcript is not by itself independent evidence of execution;
the root-controlled evidence trust boundary must be established separately.
Direct HTTPS/SSH isolation demonstrated earlier does not establish full
credential scope or retirement of the prior broad credential.

No policy, grant, signer request, outbox, runtime file, scheduler, or
production authority has been created or changed by this source.
