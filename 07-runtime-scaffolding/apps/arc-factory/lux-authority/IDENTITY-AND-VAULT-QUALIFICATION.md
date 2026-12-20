# Persistent LUX identity — live result and vault boundary probe

## Observed host result (2026-12-20)

Founder supplied the actual VPS transcript after executing the SHA256-pinned
identity provisioner at commit 8f53eee9fa9c8f3da8b6f16683229604db6b7310:

- PILOT_ACK_LEDGER=VERIFIED
- PRIME_PRIVILEGED_GROUPS=NONE
- PRIME_SUDO=DENIED
- PRIME_PROTECTED_PATH_WRITE_ACCESS=DENIED
- PRIME_GATEWAY_CAPABILITIES=NONE
- LUX_ACCOUNT_CREATED=YES
- PRIME_LUX_SECRET_ACCESS=DENIED
- LUX_SIGNING_KEY_POSSESSION=VERIFIED
- LUX_SIGNING_PUBLIC_KEY_SHA256=454ee83031187b60addd407ad5d4992a4d6024d8e2cea807aa35e55b710bd829
- VAULT_ACCESS_VERIFIED=NO
- WATCHER_INSTALLED=NO
- AUTOMATIC_WAKE_AUTHORIZED=NO
- STATUS=LUX_PERSISTENT_IDENTITY_PREPARED_DISABLED

The LUX system account was successfully created, separate persistent signing
and SSH keys were generated on the host, PRIME's tested secret-read/traverse
access was denied, and a disjoint-domain possession challenge was verified.
No private key was published. This is evidence from the Founder-supplied VPS
transcript, not direct LUX access to the host. Existing PRIME credentials and
production execution remain unchanged.

## Next gate: GitHub vault transport (disabled)

Founder creates a distinct private `Javalin13/ryzen-lux-authority` repository
with initialized main branch and attaches the LUX SSH *public* deploy key
with Allow write access unchecked. The GitHub reviewer connector must have
access to this vault; PRIME must not. The core repository may separately be
made private but cannot serve as the independent review write boundary.

Run the pinned `verify_lux_vault.py --check` as root. The script rechecks the
pinned identity provisioner and local fences. It tests anonymous HTTPS denial,
LUX SSH read access using the official Ed25519 GitHub host-key pin, and a
dry-run push with explicit GitHub read-only-key refusal. It uses disposable
repositories under the protected LUX authority directory; existing production
repositories are not checked out or modified. GitHub's main ref must remain
stable during the LUX read probe.

The PRIME negative vault test runs the configured Git route as PRIME both in a
sanitized account context and with the effective live gateway process
environment, refusing URL rewrites. A dry-run core push demonstrates the
gateway credential can still perform its intended function without changing
remote refs. Git subprocess outputs, credential values and environment contents
remain local and are not printed. The gate refuses any successful PRIME vault
read, ambiguous denial, unproven gateway core write or gateway PID drift.

This is evidence for the tested Git credential routes, not exhaustive proof
of every credential PRIME could access. Full credential-scope review, vault
write-authority provenance, rotation/revocation, host integrity, and separate
evidence/approval semantics remain mandatory before a production signer
or automatic watcher is installed. No keys are transferred to LUX ChatGPT.
No new standing automatic authorization is provided by this test.

36 local unit tests passed (23 identity + 13 vault). Actual vault/network
tests are still pending. Source references: GitHub Docs (GitHub's SSH key
fingerprints and managing deploy keys); Git documentation (git push --dry-run).
