# LUX persistent watcher — bounded transport qualification

This is a test-only infrastructure candidate, not operational approval or an
independent judgement that a PRIME mission succeeded. It reuses the established
UID 995, permanent Ed25519 key, read-only SSH key and separate private vault.
No secret, token, or new qualification challenge belongs in the public Core repo.

## Contract

- Root installs a root-owned program and oneshot systemd service/timer; neither
  started nor enabled by the installer. Existing identities and files are not
  overwritten. Polling is non-production and bounded to two test ACKs.
- Root creates one fresh two-slot batch (2 hour validity, random batch ID and
  independent nonces). Its canonical JSON is root-owned and readable by LUX.
- An authorized private-vault writer publishes the exact printed request bytes
  (no trailing newline) to each printed path on vault main; the private vault's
  ACL is the external delivery boundary. No remote text is executed. No general
  request, other repository, production disposition or arbitrary path accepted.
- The LUX service fetches the main ref into a fresh isolated bare Git repo using
  the dedicated key, hard-pinned GitHub host key, no inherited Git configuration,
  no worktree or hooks. It checks ordinary blob mode, bounded size and exact
  request bytes. A signed domain-separated ACK includes the batch, slot,
  request digest, fetched commit, timestamp and TEST_ONLY disposition.
- A SQLite immediate transaction stores at most one ACK per poll, in order.
  Every later poll verifies existing signatures and nonce sequence before
  processing. Failure rolls back, expiry refuses new ACKs, two spent slots
  return COMPLETE rather than resigning. Restart status verifies persisted
  evidence. The test key/domain does not authorize execution or modify claims.
- The local signing key is trusted only for this qualification domain.
  LUX does not push to the vault or Core, does not read PRIME transcript data,
  and cannot activate AutoWake. Live mission adjudication requires a separate
  reviewed native integration, authenticated evidence schema, revocation and
  production authorization. No automatic judgement based on Git text.

## Host commissioning (Founder)

1. Verify the pinned Core commit and program digest, run the root install
   command. This creates only the two disabled systemd units and a root-owned
   code directory /opt/ryz3n-lux-watcher. Re-run the existing corrected vault
   verifier as needed. Its tested Git access routes passed but full credential
   scope remains unconfirmed.
2. Run credential_scope_inventory.py via root's stdin redirect into a PRIME
   process. Review metadata only (no tokens in chat). Review GitHub token,
   SSH/deploy-key and app scope; revoke the replaced broad token when confirmed
   no other necessary integration depends on it. Inventory cannot prove
   absence of every credential. No blind credential deletion.
3. Run installed lux_watcher.py --prepare-batch as root exactly once. Deliver the
   two printed request objects to the private vault, byte exact and without
   trailing newline. No signing secret or token leaves the VPS.
4. Start only the **qualification** timer explicitly:
   systemctl start ryz3n-lux-qualification.timer
   (not enable). View service journal and run the installed program --status
   as ryz3n-lux. Both ACKs must verify; test that a further poll does not create
   a third. Stop the timer after collection. This is not a production wake.
5. Qualification success needs live VPS service UID, signature verification,
   two distinct accepted slots, preserved state, positive/negative credential
   probes, and independent review. This offline implementation is not proof of
   host qualification.

## Stop / rollback without deleting evidence

systemctl stop ryz3n-lux-qualification.timer ryz3n-lux-qualification.service

These units are never enabled by the installer. If stopping permanently, verify
inactivity, retain the batch and SQLite ledger, then remove only the two exact
new unit files (review their contents first), reload systemd, and retain the
root-owned code for auditing. No existing keys, policies or claims are removed.
If any install step fails, inspect the partial state; don't rerun or overwrite
blindly. If the batch expires, preserve it and the ledger; a separately reviewed
new qualification run is needed rather than resetting nonce history.

## Local verification

19 offline tests for protocol, signatures, state and credential metadata; 37
identity/vault tests including both 403 classifiers. Real GitHub poll and
systemd service startup remain host tests. No production authorization.
