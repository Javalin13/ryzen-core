# LUX → PRIME authenticated decision transport — isolated pilot

## Objective

Demonstrate an actual cross-environment, challenge-bound signed LUX return message over the existing Git carrier. This test does not restart a service, create a new mission, amend a qualification slot, authorize automatic execution, or write production policy/claims. The completed R2-B receipt is historical test input only.

## Trust boundaries

- The VPS operator pins the reviewed code hash and the **ephemeral test-only** public Ed25519 key. The private key remains in the current LUX working environment; it is not included in Git, the VPS, prompts or output. Destroy it at pilot completion. It is not a permanent institutional identity.
- GitHub transports exact bytes; its author names, branch names and commit signatures are not sufficient authority for this design.
- PRIME creates one unpredictable host challenge with protocol, scope, issuer/audience, exact historical plan/cycle/base/blob/active digest/receipt/report/evidence, public-key fingerprint, and a 30-minute lifetime.
- LUX recomputes the full canonical challenge digest from the emitted nonce/timestamps and the reviewed constants, compares against the host digest, and signs the domain-separated body for that exact challenge. The only possible pilot decision is ACK_TEST_ONLY.
- The VPS verifies the exact expected challenge, time bounds, strict canonical JSON (including duplicate-key refusal), pinned Ed25519 SPKI key, signature and scope. It commits the single ACK and raw envelope to a dedicated root-only SQLite ledger in one transaction. Duplicate consumption is refused, including simultaneous attempts; reinitialization after consumption is refused.
- The historical evidence archive must still match its recorded digest and exact identifiers. The old AutoWake policy must be absent. No write path references it or any existing claims DB.
- A malicious signer can attest to its own statement; signatures are not objective evidence by themselves. Root compromise, malicious operator, compromised signer, and malicious modifications of the existing PRIME-owned evidence DB are not solved by this pilot.

## Pilot operation

1. Founder executes the pinned script with --init on the VPS. It creates only /var/lib/ryz3n-lux-ack-pilot-20261220, with mode 0700, and a 0600 pilot ledger. It prints a nonce, UTC Unix issue/expiry times, challenge SHA256 and public key fingerprint. An existing pending challenge is returned unchanged.
2. Founder sends the complete printed challenge fields to LUX. LUX checks the exact digest and time validity, signs once with the temporary key, verifies locally, and publishes **only the canonical envelope** on the review branch (no private key).
3. VPS fetches the exact commit and envelope into a root-private file and executes --consume. Git is the carrier, not the verifier. On success the pilot ledger becomes acknowledged and the result prints LUX_ACK_TRANSPORT_PILOT_ACCEPTED. On any failure no ACK is committed. A second consume must fail. --status is read-only.
4. Record the observed results, destroy the ephemeral private key, preserve the pilot record, keep all production wake authorization disabled. No retry or renewal of an expired challenge without a new explicitly scoped pilot.

## Offline verification

Run python3 -m unittest -v test_lux_ack_transport.py with Python 3 and OpenSSL 3.x on a disposable working directory. 22 tests passed in the LUX environment, plus an Ed25519 signature/verification round trip with the actual ephemeral pilot key. The VPS implementation still requires live qualification. The test corpus includes wrong key, tampering, foreign nonce, expiration/future timestamps, duplicate keys, oversized input, forbidden scope/decision, replay, concurrency, and durable ledger behavior.

## Subsequent production gate (not implemented or approved here)

Provision a durable, separately controlled LUX signing identity in an authorized service or key store; no private key on PRIME or in Git. Define key rotation/revocation, evidence quality and provenance, and explicit Founder-scoped execution budgets. Build a restricted, unattended carrier poller and a native policy/claims integration that verifies current admission and receipt, binds decision to the exact live challenge, and commits the ACK and effect atomically/idempotently with fail-closed recovery. Qualify on a fresh isolated bounded program under explicit Founder authorization. The current test key and namespace must never be accepted in production. A normal GitHub connector identity alone is not an independent LUX signing identity.

Reference for the cryptographic primitive: OpenSSL 3 Ed25519 EVP signature documentation and RFC 8410 SPKI encoding. No new cryptographic algorithm is implemented.
