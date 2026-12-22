# Live native evidence custody — review decision (22 December 2026)

Status: **BLOCKED / REVIEW ONLY**. No live policy, grant, wake, installer, permission change or gateway restart authorized.

## Founder-supplied VPS preflight

- Native PRIME gateway is the active user-level `hermes-gateway.service`. The process inventory showed Hermes running with real/effective UID 1001 (prime).
- PRIME owns and can write the Hermes home, state database and WAL/SHM, native claims ledger, gateway source, and terminal tool sources. LUX (UID 995, GID 986) cannot read or write those files.
- Root-owned control directory is not writable by PRIME or LUX. LUX's private state is writable by LUX but inaccessible to PRIME in the tested checks.
- auditd is not installed/active on the observed host; ptrace_scope reported 1. Neither a setting nor an archived snapshot establishes a protected event producer.
- Separate LUX read credential and canonical Git observer passed VPS qualification (15/15 tests). GitHub read-only deploy-key scope was confirmed by Founder, not by an attempted write.
- No active AutoWake policy was present; automatic wake remains unauthorized.

This is evidence of the current custody limitation, not evidence that PRIME falsified any record. Historical receipts remain historical and must not be relabeled GREEN.

## Decision

Do not issue a root native qualification grant from a database, log, webhook or signed summary whose underlying event can be supplied or altered by the same execution principal. LUX's private signer and independent canonical Git observation are necessary, not sufficient. A read-only post-run copy, file ACL permitting LUX reads, or a root service accepting PRIME's claimed output does not repair producer provenance.

Preferred implementation to investigate: a **bounded protected native qualification runtime**. Keep the existing native admission/terminal/receipt protocol and route binding; isolate reviewed runtime code and admission/result persistence from arbitrary PRIME-controlled execution. The protected runtime must capture the actual native admission commit and actual terminal completion at the trusted production points, with immutable externally held plan/slot, cycle, route, owner epoch, generation, full tool arguments, output, completion, and receipt correlation. Derive values from trusted producers and a pre-reviewed authorization; never treat values read back from PRIME's DB as their own authority.

The first candidate is a narrowly scoped qualification mode of Hermes, not a second simulated gateway or arbitrary privileged exec endpoint. A root-managed review deployment and separate service principal for the evidence producer are the intended boundary; ordinary model-controlled shell/file/code execution must not be able to modify its code, dependencies, configuration, state, credentials or evidence. The two reviewed read-only canary slots may use a restricted native tool path or a separate unprivileged worker with a fixed, authenticated request/result contract. A canonical publication operation must not confer the power to forge native proof. Whether Hermes supports these boundaries without changing the route, logical session or epoch is **unverified**. Do not silently substitute a new session or count a scratch/native-like route as the previously pinned production route. If a necessary migration alters identities/fences, stop and review/re-pin the entire qualification plan.

This is a proposed architecture, not an installed or proven solution. Inspect the active unit and installed native terminal backend/dispatch and non-terminal code/file execution surfaces before choosing the smallest implementation. Retain the current PRIME service untouched until the plan and rollback are reviewed.

## Acceptance gates

1. Exact installed source and active gateway identity reviewed; native admission commit point and actual local/remote terminal result path identified. Inventory other model-accessible code execution or file-writing paths that could bypass isolation.
2. Scratch qualification deployment: positive native path and negative isolation tests; PRIME cannot write protected code, state, evidence or authority configuration or impersonate the producer. No arbitrary command escalation, privilege-bearing credentials, or unrestricted IPC available to PRIME. No live policy or route dispatch.
3. Demonstrate route/session/epoch continuity under the proposed boundary or obtain explicit new plan and pin. Verify protected capture source/result correlation and fail closed on missing, conflicting, stale, malformed or duplicate evidence. Test forged same-UID transcript/receipt, replay, restart, failed command, wrong slot/route, and refusal to sign.
4. Only after independent review and separate Founder authorization, commission exactly the two bounded read-only native cycles. Require independently observed actual admission, exact completed terminal result, canonical current GREEN receipt and LUX decision for each. Verify second slot cannot proceed before first valid decision. No indefinite automatic wake.
5. Rollback must preserve the prior working service and historical evidence, with live policy absent on failure.

Next step: static review of `tools/terminal_tool.py`, terminal configuration/backend selection, `tools/environments/local.py`, tool result assembly, and native gateway commit boundary; no execution of PRIME-writable modules as root. Do not print process environments, private configuration, credentials or transcript content.
