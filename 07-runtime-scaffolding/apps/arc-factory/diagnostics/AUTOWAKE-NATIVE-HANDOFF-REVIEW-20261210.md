# AutoWake native handoff — 2026-12-10, R05 review candidate

Parent canonical main: ae2f98dbeaf04fe1a9e615ed8293bec364f6de66. Reuses 87532d6965211345d1bcc8f6ac781bb851fca902; existing source blob verified locally before editing (28b9bcc60843c60535b224643f42796f4b3c1b02). No new process or transport. NativeWakeClaims and deliver_once are an in-process extension seam, not an activated dispatcher.

## Actual local execution

Python 3.13, isolated temporary databases, no Git network, model or Owner data.
Command: python -W error::ResourceWarning -m unittest -v test_autobridge_native_ingress
8 tests, 0.222 s, exit 0. Busy/two fixture cycles, concurrent different digests, concurrent dispatch, denied/stale, restart before dispatch, uncertain admission, wrong pinned context, wrong receipt. Initial seven passed but exposed SQLite resource warnings in inherited code; fixed deterministic close and added pinned-context negative case before final rerun. Expected exact Git blobs of tested files:
- autobridge_wake.py: 6a92f217f791fbc7afd1dc91db9d61335c1a4ab5
- autobridge_native_ingress.py: 8779094c63cdc756658beb1d7478cabf6c904af4
- test_autobridge_native_ingress.py: 3d6edab35f76b2b416ce5e4def8c8fc4892d0b84

The original component regression tests are included unchanged but not rerun in this candidate check. Native stage/admission and remote receipt verification in tests are host callback fixtures, not a real Hermes turn or Git publication. Neither this module nor the tests qualify automatic CONSUME/SYNC/SOS.

## Actual integration boundary

Canonical install_prime_cycle_integrity_20261203.py only admits non-internal Founder Telegram Consume events; it stages dispatch_freshness.py --prompt and verifies the specific cycle at return. Current public upstream Hermes gateway/wake.py exposes admit_internal_event and deliver_wake with admission acknowledgement, but installed compatibility is unknown. A generic internal event skips the current non-internal Founder condition; never fake a Telegram Founder or treat internal flag as authority. Inspect actual live version, session authority and wake APIs; use a shared trusted native master admission function for manual and AutoWake paths, bind actual cycle/base/blob to existing MissionContext and publisher, use existing native admission acknowledgement, not adapter return or model narration. Stage callback must verify authorized scope/freshness, be idempotent and not dispatch. Actual native adapter and canonical remote verifier must supply the trusted callbacks; never accept verification flags from a payload/model. Protect the state directory and verify both paths share the same claim boundary. Existing old/uncertain claims require explicit evidence-based reconciliation; safe abandonment of a never-dispatched superseded claim, receipt recovery after crash, native busy/session handling, delivery retries and two actual end-to-end cycles remain to be implemented/qualified. Do not clear the state database. Preserve manual fallback, existing production review, no new spend.

Upstream reference (compatibility target only): https://github.com/NousResearch/hermes-agent/blob/main/gateway/wake.py

AMBER: component/fixture execution verified; live binding, SYNC event reviewer, SOS delivery, deployment and full feedback loop not qualified. Review before merging or activation.
