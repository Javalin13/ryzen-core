# Native LUX grant, decision transport and Hermes consumer

Review-only candidate following the successful read-only VPS signed-ledger
rehearsal. Neither publishing this branch nor running its tests authorizes
live execution; no installation scripts, systemd units or policy file are
created by these modules.

## Data flow

1. A separate trusted examiner must verify the live native admission,
   exact terminal tool call/result and canonical current Git receipt.
   It derives a minimal evidence summary, not a model report or command
   transcript, with claim, report, receipt-blob, route digest and native
   correlation hashes.
2. The root-only issuer primitive publishes one immutable expiring
   grant/evidence bundle in a root-controlled directory (no private route
   data). It will not replace, refresh or reissue an existing different
   or expired grant. Public key DER is pinned separately.
3. An independent authorized reviewer writes the exact decision request
   to the PRIVATE LUX vault, at
   `native-decisions/requests/<grant nonce>.json`. The request binds the
   plan, ordinal, nonce, grant SHA256, evidence SHA256 and decision. The
   test-only ACK protocol is not a native decision. A request by itself
   never creates a grant.
4. LUX's poll_exact primitive reads that specific ordinary Git blob using
   the isolated read-only vault deploy key and pinned GitHub host key,
   without PRIME credentials or inherited Git configuration. It requires
   the exact root-reviewed grant before and after the fetch and signing.
   LUX signs once in its own protected SQLite ledger; both decision and
   grant are authenticated by the existing Ed25519 native protocol.
   The ledger records the private vault commit and request digest.
   Repeated reads return the existing signature, never another decision.
5. The LUX-owned outbox publishes an immutable signed envelope, readable
   but not writable by PRIME. The receiving native Hermes tick recognizes
   a separate root-reviewed signed-canary policy format. It refuses
   unsigned acceptance and checks the actual route, current canonical Git
   HEAD and both bridge file identities. It rechecks the root grant, signed
   outbox, runtime/route fences and unchanged policy inside the existing
   native transactional decision path, on the event-loop owner without
   yielding during local acceptance. Rejection fails the program. An
   accepted decision can open only the next bounded native slot, and only
   on a subsequent tick after a fresh route/directive check.

## Trust boundaries and outstanding production work

- The evidence exporter and independent review authority must still be
  wired to actual native records and canonical Git proof. The summary
  constructor validates schema and correlation fields only; it cannot
  establish their truth. Do not feed PRIME's own claimed evidence into
  the root issuer.
- Source-only host and signer integration is not a deployed service.
  The root grant directory, separately pinned public key, and LUX outbox
  must be provisioned under verified ownership; the signer must be
  incorporated into the reviewed existing LUX supervision workflow.
  No automatic root grant issuer or signing timer is installed here.
- The host's Git observation is external, not covered by SQLite locking.
  The host refuses an already changed remote head and checks current
  route/authority locally before consumption, then independently observes
  the next authorized directive before admitting it. This is not a
  distributed atomic transaction with GitHub.
- The signed ledger is still on PRIME's local state boundary. Its
  cryptographic archives detect invalid decision material, but arbitrary
  same-UID database manipulation is not prevented by SQLite itself.
  Root-controlled grant custody, isolated signer key, and independent
  verification are mandatory; this cannot confer unrestricted authority.
- The prior broad PRIME Git credential is not yet attested retired.
  Tested direct HTTPS/SSH isolation is not proof of full credential scope.
  Do not activate production while that Founder review is outstanding.
- The signed program is exactly two fresh read-only cycles after the
  completed R2 resolution, not indefinite autonomous wake authorization.

## Verification

The local combined suite ran 170 tests against the candidate native and
host modules, including 15 new handoff tests, prior signed-ledger and
signature tests, manual/automatic ingress and watcher regressions.
Tests use synthetic evidence, temporary keys, mocked private-vault/remote
observations and offline SQLite; they exercise the actual native acceptance
transaction and the tick's decision path. The earlier real VPS claims
rehearsal passed without modifying its production ledger. The new
candidate has not been installed or run against actual LUX keys.
