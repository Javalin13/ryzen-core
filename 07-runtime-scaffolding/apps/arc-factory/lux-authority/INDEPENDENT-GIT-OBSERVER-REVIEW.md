# LUX independent canonical Git observation — 2026-12-22

Review-only extension of `8cccb8596ccc402eb19466a0addaa2d7766f375a`.

## Historical VPS compatibility established

Founder-provided terminal screenshot confirms SOURCE_INTEGRITY=PASS,
44 targeted tests OK, historical native fingerprint matches actual stored
Hermes digest, exact request/event/principal/owner and singleton lineage
bindings, queue intent, terminal status, owner epoch 14, generation 94,
outcome token completed. HISTORICAL_NATIVE_FINGERPRINT=PASS,
HISTORICAL_ADMISSION_TERMINAL_SAME_SNAPSHOT=PASS,
HISTORICAL_CANONICAL_RECEIPT_BYTES=PASS, HISTORICAL_AMBER_IS_NOT_GREEN=PASS,
FINGERPRINT_COMPATIBILITY_CALIBRATION=PASS,
LIVE_INDEPENDENT_EVIDENCE_CUSTODY=UNQUALIFIED, PRODUCTION_AUTHORIZED=NO,
AUTOMATIC_WAKE_AUTHORIZED=NO. This is a historical compatibility
qualification, not a fresh live cycle or direct LUX access to VPS.

The review-only composer now refuses any expected terminal outcome other
than the calibrated native completed token. A failed terminal admission
cannot qualify a GREEN receipt even if an individual tool returned zero.

## New independent Git observation core

`lux_core_git_observer.py` requires the existing isolated LUX UID 995,
verified persistent identity and root-controlled pinned GitHub host key.
It uses a proposed separate LUX-owned core-read-ed25519 credential,
root-held matching public key pin, and verifies that the key is distinct
from the private LUX vault deploy key. No inherited PRIME checkout,
global Git/SSH config, SSH agent, password, forwarding or proxy.
The source has no key generation, installation, push or grant operation.

It observes exactly refs/heads/main before and after a bounded 64-commit
fetch into a LUX-owned disposable bare repository; verifies fetched
head, exact base commit/ancestry, ordinary bridge blob modes/sizes,
base/current directive identity and exact Git object bytes. It refuses
changed main, incomplete ancestry, altered blobs, symlinks, and
credentials not pinned in the separate LUX boundary. A shallow miss is
a blocker, not permission for an unbounded retry.

Independent local combined suite: **144/144 PASS** (127 prior + 15 new
Git observer tests + 2 completion-outcome refusal tests). The Git
observer tests include a real local temporary Git repo/fetch/ancestry
fixture; no production remote connection, live credential or grant
was exercised. Actual LUX core repository key/service transport remains
unprovisioned/unqualified unless verified separately.

## Provisioning and custody gates

A distinct GitHub core repository deploy key must be provisioned under
LUX, pinned by root and independently verified read-only in repository
settings. Never reuse PRIME credentials or the private LUX vault key.
Local mode checks and absence of push code do not attest GitHub write
permissions. Do not send private keys to reviewers.

The Git observer establishes canonical Git evidence within a separate
identity only once actual read-only transport is commissioned. It does
not independently authenticate mutable PRIME SQLite admission/tool records.
A root-owned post-facto copy of a PRIME-writable transcript does not
establish trusted execution provenance. A protected live capture boundary
for actual admission and terminal observations is still mandatory, with
current route/fences, reviewed exact probe, and Founder commissioning.
Broad credential retirement remains outstanding.

No policy, installer, grant issuer, signer request, deployed runtime,
scheduler, new mission or automatic wake is authorized or created here.
