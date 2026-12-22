# LUX native admission fingerprint and composed proof — 2026-12-22

Review-only extension of `a2642959fbdcec14d6d9af99d3c4008561222f68`.

## Source contract received from Founder

Founder-supplied installed Hermes source excerpts (read-only):
`persistence/sqlite/authority/_admission_store.py`,
`persistence/authority/vocabulary.py`, and
`gateway/session_automation.py`. These show the native writer calculating
admission_fingerprint(canonical_target=session_id,
payload={'input': retry_input(payload), 'intent': intent}), serializing
{'target': canonical_target, 'payload': payload} with ensure_ascii=False,
sort_keys=True, compact separators, allow_nan=False, UTF-8 surrogatepass,
then SHA256. retry_input excludes only surface_v1.client, without dropping
other surface fields. The direct automated route stores request_id=identity,
principal_id='automation:'+entry.session_key, target=session owner,
lineage initially [session_id], queue intent, and the snapshot's exact
route, epoch-zero timestamp, event.message_id=identity, automation identity
and logical owner, committed source and provenance. No producer metadata
is submitted by the reviewed RYZ3N caller.

## New source

- Complete direct-route admission proof core recomputes the actual fingerprint
  and checks a trusted expected native admission ID/sequence, exact request,
  principal, target/lineage, terminal outcome, owner epoch and generation,
  exact route/event/owner/timestamp, staged prompt and committed source and
  provenance digests. A fresh valid fingerprint alone cannot accept modified
  content. Unexpected extra fields or session rotation/rehome fail closed.
- The combined admission+terminal proof reads both in a single query-only
  transaction and produces only the native hashes/identifiers used in the
  canonical handoff evidence document.
- The proof composer correlates the exact signed plan ordinal, pinned mission,
  reviewed route and epoch, exact terminal probe and matching current GREEN
  report bytes. It returns an evidence summary, not a grant. Independent
  capture/authentication of its expectations and live evidence remains
  mandatory.
- Historical calibration recomputes the real R2-B fingerprint, tests the
  same-snapshot admission/terminal path against prior known evidence, and
  verifies exact historical AMBER Git bytes. Its expected values are sourced
  from that old transcript only for compatibility; it cannot qualify a fresh
  autonomous cycle. No raw target, route, prompt or principal is emitted.

Independent local combined suite: **127/127** unique tests (90 previous +
26 new admission tests + 3 historical calibration tests + 8 composition
tests). An intermediate unittest run duplicated an imported test class;
the import was corrected and the final count is the unique suite. The new
historical compatibility calibration is not yet run on the VPS.

## Remaining trust and commissioning gates

Expected admission stamp, reviewed outcome semantics and current runtime
fences must be independently captured/authenticated; this code does not
assume that status=terminal means success. A PRIME-writable SQLite record
cannot establish independent evidence custody, even if its calculated
fingerprint matches. The canonical Git observer must be authenticated
independently; proof composition cannot authenticate its own inputs.
No new independent root capture, grant issuer integration, signer policy,
production credential retirement, runtime deployment, or Founder
authorization has been accomplished by this commit.

This review-only source changes neither the live runtime nor the production
policy. Prior historical AMBER remains AMBER, and no new native mission,
grant, decision request, or autonomous wake is authorized.
