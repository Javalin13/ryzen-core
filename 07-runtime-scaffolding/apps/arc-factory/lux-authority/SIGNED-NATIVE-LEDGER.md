# Signed native ledger — disabled review candidate

The fixed new two-cycle namespace is in **NativeWakeClaims**, not in a second
scheduler or separate competing claims database. It is gated on the completed
independent R2 resolution and the exact durable historical A/B receipt
identities. Old qualification, recovery, resolution and claim rows remain
untouched. No reset, retry or third slot is allowed.

A new SignedQualificationPlan binds exactly two fresh blob/digest pairs and
a pinned LUX public key fingerprint. The existing reservation, staging,
dispatch, receipt, fail-stop and reconciliation paths share the new namespace.
Normal receipt eligibility is current GREEN; AMBER/RED/historical receipts
fail-stop. A GREEN receipt is a claimed execution disposition, not independent
acceptance. The legacy unsigned acceptance API refuses the new plan type.

The new accept_signed_qualification transaction checks the exact durable
closed slot, invokes the separately reviewed LUX signature verifier against
trusted grant and independently reviewed snapshot, rechecks the supplied
context and expiry, then atomically archives the grant/signature, consumes
the nonce and records the native decision. An exception rolls everything
back. Each slot and nonce is unique. The next slot cannot reserve until A
is accepted; B acceptance completes the finite program. Signed archive
records are cryptographically rechecked against the pinned plan on reopen.

## What this does not establish

- The live policy parser and Hermes tick are **unchanged**. No live caller,
  root grant issuer, evidence exporter, signing service or deployment
  transaction is included. This candidate cannot arm itself.
- The review_current callback is a trusted internal host seam. It must
  independently read a root-authorized grant and evidence, check current
  canonical Git and native route/authority fences. Its return value must
  never be populated solely from an untrusted request, including Git text.
  The host must serialize acceptance with route/stop/authority changes.
- SQLite transactions cover the native claims database, not distributed
  Git or gateway state. The PRIME-owned database is not a security
  boundary against arbitrary writes by PRIME; consumer verification,
  root-controlled grant custody and independent audit remain essential.
- The old broad credential retirement remains Founder review. Do not claim
  full isolation merely because tested access paths deny vault access.
- The test-only watcher ACK protocol remains distinct.

## Rehearsal

Use a hash-pinned scratch copy of this module, the signed protocol and the
rehearsal script with the existing installed, reviewed dependencies.
The rehearsal runs only as PRIME UID 1001, refuses an enabled policy or
outstanding claims, takes a SQLite read-only backup and exercises the
new ledger on that private temporary copy with ephemeral signing keys
and synthetic decisions. It checks production history/counts unchanged
at exit, but does not confer any authorization or certify live execution.

A production cutover must be separately reviewed and installed disabled.
