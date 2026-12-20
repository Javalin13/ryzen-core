# Persistent LUX identity — disabled provisioning candidate

This candidate follows the completed M01-R2 and isolated signed ACK pilot. It
creates a persistent, distinct Unix authority on an existing VPS; it does not
activate autonomous production execution. Source is intentionally published in
the review branch at the Founder's direction. No private keys, credentials, or
new mission evidence are stored in Git.

## Trust model

Founder/root is the trusted host administrator. PRIME and LUX must not share UID,
secret access, privileged groups, sudo access, or writable protected paths. This
is Unix-account isolation on a common host, not isolation from root or a
compromised kernel. The preflight tests known conditions; it is not an exhaustive
privilege-escalation audit. A compromised LUX account, root, or GitHub review
authority can invalidate the boundary.

A permanent signing key belongs to a disabled-login, locked-password
`ryz3n-lux` system account. Its independent SSH deploy key is only for
read-only retrieval of separately authorized review requests. The two key
materials must differ. The test/pilot key is prohibited from production.
Root owns the policy and public trust metadata. PRIME must have no read/traverse
access to the private key directory. The private key files are generated on the
VPS, never transferred, and never output by the provisioner.

**A local LUX key alone is not independent review authority.** A separate private
GitHub repository (suggested: `Javalin13/ryzen-lux-authority`) is required for
review decisions. PRIME's existing credentials must be restricted to the
necessary core repository and must not be able to write to the authority
repository, even if core itself later becomes private. The LUX signer will read
only the separate vault using a repository-specific, read-only deploy key.
GitHub deploy keys are scoped to one repository and read-only unless explicitly
given write access. Verify all credentials accessible to PRIME, including its
service's effective credential sources; one unsuccessful unauthenticated probe
is not sufficient. No access token or private key should be sent in chat.

## Sequence

1. `--check`: read-only VPS preflight checks the spent pilot ledger, absent
   production policy, PRIME account/group/sudo/path boundary, live gateway
   process UID and capability state, and tool prerequisites. Git configuration
   is inspected as PRIME; output reports only transport scheme/userinfo flag,
   not a URL, helper command, token, or secret. The remote access boundary is
   explicitly unverified.
2. `--prepare`: repeats preflight and takes a root-only provisioning lock.
   It creates a new dedicated system account and private directory, generates
   independent signing and SSH keys, verifies key separation and possession,
   checks that PRIME cannot read the keys, and writes root-owned public identity
   metadata. It refuses to overwrite an existing account or directory. If
   creation partially fails, inspect the partial state; do not blindly rerun
   or delete credentials.
3. `--status`: reads and validates the prepared identity, rederives only public
   key values as LUX, and reports the public signing fingerprint and SSH deploy
   public key. No production service or watcher exists yet.
4. Founder creates the separate authority repository, grants only read access
   to its LUX deploy public key, restricts PRIME's credentials, and qualifies
   the negative write-access boundary. Only then implement live challenge,
   independent LUX evidence review, signed response, durable ACK transition,
   key rotation/revocation, and a fresh bounded end-to-end program.

## State after prepare

- /var/lib/ryz3n-lux-authority: root:LUX, 0710.
- secret and state: LUX-owned, 0700. Signing + SSH private keys: LUX-owned, 0600.
- public: root:LUX, 0750. Public metadata and DER key: root:LUX, 0640.
- No new daemon, timer, service, production claim change, or AutoWake policy.
- No approval repository created, credentials rotated, or remote permissions
  changed. The authority identity remains prepared-disabled.
- No standing authority to sign an operational ACK.

23 local unit tests passed (including malformed key formats, public remote
metadata sanitization, sudo ambiguity, capability checks and pilot ledger
tampering). Actual root account creation and effective fences are pending
VPS execution. The first live read-only check reported a successful sudo list query despite the explicit denial for PRIME. The correction accepts only the entire exact account-denial message at exit 0 or 1, never mixed or unclear output. The signing key is not a test artifact; operation requires
a trusted root and independent vault access verification.

Official reference: GitHub Docs, Managing deploy keys and Managing your personal
access tokens. Use GitHub App/repository-scoped credentials for durable access;
do not give PRIME authority over the LUX review namespace.
