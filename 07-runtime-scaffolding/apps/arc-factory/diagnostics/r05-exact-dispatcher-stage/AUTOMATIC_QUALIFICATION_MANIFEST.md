# Bounded Automatic Qualification Mandate
# LUX Independent Approval Required

## Mandate Scope
This mandate specifies exactly two consecutive native autonomous bidirectional cycles
under fail-closed authorization. It is published for LUX independent approval and
must not be self-granted.

## Cycle Specification

### Cycle A — Native Autonomous Bidirectional Cycle
- **Prerequisite**: PRIME process identity verification via `_process_identity(pid)`
- **Qualification**: `qualify_systemd_executor(exe, pid)` must pass all 5 criteria
- **Bidirectional verification**: Parent identity must be verified via `_process_identity(parent_pid)`
- **Fail-closed**: Any failed check returns False; no partial qualification

### Cycle B — Consecutive Native Autonomous Cycle
- **Prerequisite**: Same as Cycle A, executed on consecutive process identity
- **Requirement**: Both Cycle A and Cycle B must pass sequentially
- **Consecutive requirement**: Cycle B must follow Cycle A without intervening resets

### Bidirectional Routing
- Cycle A → Cycle B: identity continuity verification
- Cycle B → Cycle A: reverse identity verification
- Both directions must satisfy the 5-criterion qualification check

## Bounded Execution Authority

### Authorization Limits
- **Fail-closed behavior**: Any unreadable /proc entry or failed check returns False
- **No partial qualification**: All 5 criteria must pass simultaneously
- **No privilege expansion**: Beyond delegated authority (UID 1001, cgroup verification)
- **No automatic wake**: Explicitly effective; no automatic wake activation permitted

### Qualification Criteria (5 required, all simultaneous)
1. Executable provenance: `exe == TRUSTED_EXE and trusted_exe(exe)`
2. Exact cgroup: child group == `EXPECTED_CGROUP` (`/user.slice/user-1001.slice/user@1001.service/init.scope`)
3. Effective UID: child UID == `UID` (1001)
4. Trusted parent executable provenance: parent exe == `TRUSTED_MANAGER` (`/usr/lib/systemd/systemd`)
5. Observed sd-pam role: normalized to `session_helper` (from `'(sd-pam)'` or `'sd-pam'`)

### Fail-Closed Enforcement
- Unreadable /proc entries → `False` / `RuntimeError`
- Missing/corrupt metadata → `False`
- Any check failure → immediate qualification failure
- No partial or conditional qualification

## Rollback Conditions

### Trigger Conditions
- Either Cycle A or Cycle B fails qualification → revert to `infrastructure` classification
- Manager PID mismatch → revert to `gateway` classification
- Parent role mismatch → revert to `gateway` classification
- Any /proc read failure → fail-closed `return False`

### Rollback Actions
- Revert classification to prior state
- Preserve existing gateway/infrastructure classification
- No state mutation on qualification failure
- Log qualification attempt with exit status

## Idempotent Execution

### Invariants
- Repeated classification of same PID/classification returns consistent result
- No state mutation on classification failure
- Classification is read-only observation, not state change
- Same PID + same conditions → same classification result

### Idempotency Guarantees
- `classify()` has no side effects
- Qualification result depends only on /proc state at call time
- No persistent state is modified during classification
- Repeated calls with identical conditions produce identical results

## Fail-Closed Authorization

### Enforcement Mechanisms
- `/proc` readability checks before any read operation
- Integer validation for UID/GID readings (`int(parts[2])`)
- Cgroup field validation (must have exactly 1 field starting with `0::`)
- Parent PID validation (`parent_pid > 0 and parent_pid != pid`)
- Role normalization and verification (`'(sd-pam)'` → `'session_helper'`)
- Manager PID validation via `systemctl show user@1001.service -p MainPID --value`

### Failure Responses
- Unreadable file → `False` (not exception, unless configured)
- Invalid format → `False`
- Criteria mismatch → `False`
- Exception propagation only for truly unexpected errors

## LUX Independent Approval Required

### Publication Requirements
- This manifest is published to `origin/main` for LUX review
- Automatic activation is NOT self-granted
- LUX must independently verify the bidirectional cycle specification
- No new architecture, no new framework (standing rule across all 40 missions)

### Approval Criteria
- Bidirectional cycle specification verified
- Bounded execution authority confirmed
- Rollback conditions validated
- Idempotent execution confirmed
- Fail-closed authorization verified
- Automatic wake prohibition confirmed effective

### Publication Channel
- Manifest published via `bridge_sync.py publish` to `origin/main:FROM_PRIME.md`
- Founder receives concise status + Sync after verified remote publication only
- No narrative report delivered through Founder

## Automatic Wake Prohibition

### Effective Status
- **EFFECTIVE**: No automatic wake activation permitted
- **Subject to**: Canonical approval via independent LUX review
- **Not subject to**: Self-granting, priority override, implicit activation

### Enforcement
- `qualify_systemd_executor()` explicitly does not activate automatic wake
- All 5 qualification criteria are purely observational (no side effects)
- Classification is read-only; no state mutation
- Automatic wake remains prohibited in this implementation

## Manifest Publication

### Required Actions
1. Publish manifest to `origin/main` via bridge synchronization
2. Verify `VERIFIED_REMOTE_MAIN` matches `origin/main` HEAD
3. Telegram concise disposition + Sync after verified remote publication
4. Founder receives: status + brief disposition, no narrative report

### Prohibited Actions
- Do not claim completion without LUX approval
- Do not self-grant automatic activation
- Do not modify without LUX review
- Do not publish narrative-only reports to Founder

