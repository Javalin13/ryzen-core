# LUX authenticated native decision protocol — review candidate

The persistent watcher qualification proves test-only ACK transport. It is
not an authorization to accept production receipts. This candidate implements
the separate named protocol `RYZ3N-LUX-NATIVE-DECISION/1`, using Ed25519
signatures over canonical JSON with an explicit signature domain. No service,
scheduler, database, policy or GitHub writer is installed by this candidate.

## Boundary

1. A trusted host derives a claim snapshot from the native ledger, an
   independently validated current canonical receipt and native execution
   evidence. It binds the plan, ordinal, cycle, base, directive blob, active
   digest, receipt commit, report digest, evidence digest, authenticated
   route-binding digest and authority/stop fences. Route binding canonicalization
   and evidence extraction remain the responsibility of the reviewed host.
2. A Founder-authorized host issues one exact grant (nonce, key fingerprint,
   issued/expiry times, snapshot). Its maximum lifetime is two hours. An
   envelope from Git must never supply its own trusted grant, key fingerprint,
   clock or expected snapshot.
3. LUX independently verifies the evidence, then performs the signing
   primitive inside its isolated trusted account. This implementation supplies
   no remote signing listener. LUX decides accepted or rejected only; a normal
   native acceptance requires a current GREEN receipt. The old exceptional
   R2 AMBER adjudications are preserved as-is and cannot be re-issued using
   this adapter.
4. The host verifies the envelope against its locally trusted grant, pinned
   Ed25519 public key and fresh independently reviewed snapshot. It maps the
   signed decision to the existing native QualificationAcceptance type and
   confirms the exact plan identity and slot blob/digest. Verification alone
   is read-only and does not spend the nonce.

## Required native cutover work (NOT implemented here)

- Existing M01/R2 plan slots are spent. Preserve historical program/slot/
  resolution records and receipt identities; do not delete, update or replay
  them. Add a new reviewed plan namespace with finite budget and explicit
  Founder authorization. No additional polling controller.
- Implement the trusted native evidence export and independent LUX review
  of that evidence. Verify current canonical Git receipt/report and native
  admission/tool correlation; PRIME-originated statements alone are not proof.
- Wire signed decision delivery into the existing native host. In its
  acceptance transaction reread the durable current claim and exact grant,
  enforce phase and fences, expiry, uniqueness of plan/slot and nonce,
  persist the signed envelope/evidence identities and consume the nonce
  atomically with the native decision. An identical previously committed
  envelope may be reported as already spent, not authorize another turn.
  Rollback leaves no partially spent slot. The Python object returned from
  verify is not itself a privilege boundary.
- Pin trust anchors in root-controlled files; ensure permissions and separate
  account boundaries are verified before using the signer. Never publish
  grant/evidence contents, private keys or credentials to a public repository.
- Prove negative controls, live canaries and fail-stop in a disabled cutover.
  Founder explicitly authorizes any subsequent bounded production activation.

The production policy remains absent. Test-only ACKs cannot authorize execution.
This code is not an autonomous adjudicator or a new plan allocator.

## Offline tests

Run with the M01 adjudication native source and dependencies available on
PYTHONPATH, using an ordinary unprivileged user, synthetic claims/evidence
and temporary Ed25519 keys:

```sh
PYTHONPATH="<this-directory>:<native-source-directory>" python3 -B -m unittest discover -s "<this-directory>" -v
```

The test suite verifies signature and domain separation, strict canonical
format, pinned key, exact snapshot, evidence digest, time bounds, refusal
of historical and AMBER self-acceptance, and conversion to the real native
qualification acceptance type. It does not prove atomic live nonce spending,
production authority, or independent truth of a supplied snapshot.
