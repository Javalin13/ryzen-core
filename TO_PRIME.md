# CURRENT — RYZ3N operational bridge
Scope: existing nonprivileged operational authority

## R05 — M01-R2-A: exact native terminal evidence

This is a new bounded read-only mission, not a replay of M01-A. It is effective only under the Founder-approved root-owned M01-R2 policy and exact native route and epochs. The previous AMBER receipt is immutable.

**Only objective:** use the actual terminal tool exactly once to run the following read-only probe in the authenticated mission worklist checkout (substitute the actual pinned checkout directory from the native mission context, not a guessed path). Do not inspect historical receipts, other installed targets, wake policies, or unrelated files.

```bash
set -eu
cd -- '<actual pinned mission checkout directory>'
printf 'M01_R2_A_PROBE_BEGIN\n'
printf 'EXECUTION_UID=%s\n' "$(id -u)"
printf 'CHECKOUT_HEAD=%s\n' "$(git rev-parse HEAD)"
printf 'DIRECTIVE_OBJECT=%s\n' "$(git rev-parse HEAD:TO_PRIME.md)"
printf 'WORKTREE_OBJECT=%s\n' "$(git hash-object TO_PRIME.md)"
printf 'M01_R2_A_PROBE_END\n'
```

Record the exact four observed fields and both markers (not inferred values) and the authenticated cycle/base in one canonical MASTER-EXECUTION-RECEIPT via the already authorized native bridge_sync mechanism. Verify HEAD equals the admitted base and both blob values equal the admitted TO_PRIME blob; verify the observed effective UID is 1001. Report GREEN only if the actual tool response proves these facts. A terminal tool error, missing output, uncertain identity, custody or authority means AMBER/BLOCKED and stop. A correct-looking model-generated string is not sufficient. LUX will independently check the durable native tool evidence, exact remote receipt and claim; PRIME cannot accept itself. No additional exploratory tools or historical assessments; no fetch/reset of the pinned checkout, production modification, extra paid inference, privilege change, synthetic messages or replay; no arbitrary repository writes. Only one receipt publication for this mission is permitted. Stop after verifying publication.

# HISTORY — superseded and pending historical directives
M01-A receipt 33285447b1703c280ef6789e31864baa4d1960ef reported AMBER. Its qualification and claim remain unchanged. The former policy was disabled. M01-R2-A is a separate approved objective; no prior failure is overridden.
