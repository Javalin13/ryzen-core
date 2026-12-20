# LUX ACK transport pilot 001 — observed live acceptance

Date: 2026-12-20 (Europe/Brussels). Status: **LUX ACK TRANSPORT PILOT 001 — QUALIFIED (isolated scope)**.

## Chain of custody

- Pinned verifier source commit: `035963a607cc67acdb77c57669bbb05141b7d9f1`
- Verifier SHA256: `18b4a03d8cb96ae70a279d2a95ac18b423605a7e0b537a12be4664cad4da8c1f`
- Ephemeral pilot public key SHA256: `e875b0683a4d9c02070dfc03b62fde2a58838fce70b7b5bacf3354b79e5ff2dc`
- Challenge SHA256: `49b2460a5b5d3c78d98ff2f5536ba30dfa837060c8ff7919e894f073f9b453ad`
- Host challenge issued at Unix 1797785854; expires at 1797787654.
- LUX recomputed the challenge digest, signed and locally verified its exact canonical ACK_TEST_ONLY at Unix 1797786245.
- Published ACK commit: `98a506468f91ad63d118ed2311baa762ba67edf9`
- ACK SHA256: `39fd2d87fac837e8e7ff2c39d6d5702983c8e9142d4fa59e0c32586be413f6d7`
- GitHub readback matched the exact signed envelope.

## Founder-supplied VPS terminal evidence

Both SHA256 checks returned OK. The terminal showed:

```text
VERIFIED_PILOT_ACK_SHA256=39fd2d87fac837e8e7ff2c39d6d5702983c8e9142d4fa59e0c32586be413f6d7
PILOT_LEDGER_STATE=acknowledged
STATUS=LUX_ACK_TRANSPORT_PILOT_ACCEPTED
PRODUCTION_POLICY_MODIFIED=NO
PRODUCTION_CLAIMS_MODIFIED=NO
AUTOMATIC_WAKE_AUTHORIZED=NO
```

A separate --status invocation showed state=acknowledged, acknowledged_at=1797786376, and the same challenge and envelope digests. This is observed terminal output, not direct LUX access to the VPS filesystem. The pilot private-key file was removed from the LUX work environment after acceptance; no claim is made of cryptographic erasure of storage backups. The public key and signed envelope remain auditable.

## Live replay refusal — passed

The Founder reran the identical pinned verifier with the already consumed ACK. The new VPS screenshot showed:

```text
PILOT_REFUSED: pilot already spent or absent
```

This matches the expected fail-closed duplicate-consumption refusal. The live pilot is now qualified within its isolated test scope.

## Remaining production gate

The independently signed cross-environment Git transport and durable isolated host acceptance worked. Local tests already passed 22/22 (including replay and concurrent duplicate attempts). Live replay refusal has now been observed; no further pilot replay or renewal is needed. No production authorization changed, no new mission was dispatched and no permanent LUX identity or unattended watcher has been provisioned. The test namespace and key must not be trusted for production.
