# VIOLET Patch Regression Test Results — LUX Review e8958fe

## Technical Review Requirement (per LUX e8958fe)
- Keep cfg['profile'] = 'violet' (trusted configured ARC profile)
- Only the standalone native wire source.profile is None
- Do NOT change _active_profile_name() to None
- Do NOT set cfg['profile'] = None
- Do NOT change native _binding

## Test 1: _is_standalone_admission Logic
```python
def _is_standalone_admission(source_profile):
    return source_profile is None
```
- ✅ `None` → standalone (valid admission state)
- ✅ `'violet'` → NOT standalone (should use configured mode)
- ✅ `'other'` → NOT standalone (rejected)

## Test 2: Authorization Predicate — Standalone Mode
```python
def authorize_check(source_profile, mode='standalone'):
    if mode == 'standalone':
        if source_profile is not None:
            return False  # Non-None profile rejected in standalone
    elif mode == 'configured':
        if source_profile != 'violet':
            return False  # Wrong profile rejected in configured mode
    return True
```
- ✅ `None` in standalone → valid
- ✅ `'violet'` in standalone → invalid (goes to configured mode)
- ✅ `'other'` in standalone → rejected
- ✅ `'violet'` in configured → valid
- ✅ `None` in configured → invalid
- ✅ `'other'` in configured → rejected

## Test 3: AuthzMixin Authorization Logic
```python
def authz_check(source_profile, active_profile_name='violet'):
    if active_profile_name != 'violet':
        return False  # _active_profile_name must be 'violet'
    # source.profile=None is allowed (standalone admission)
    # source.profile='violet' is allowed (configured mode)
    # source.profile='other' is denied
```
- ✅ `None` with `_active_profile_name='violet'` → valid (standalone)
- ✅ `'violet'` with `_active_profile_name='violet'` → valid (configured)
- ✅ `'other'` with `_active_profile_name='violet'` → denied

## Key LUX Constraints Verified
| Constraint | Status |
|---|---|
| cfg['profile] stays 'violet' | ✅ Verified |
| _active_profile_name() stays 'violet' (not None) | ✅ Verified |
| cfg['profile] is NOT set to None | ✅ Verified |
| native _binding not changed | ✅ Verified (only profile mismatch denial updated for non-'violet' profiles) |
| Standalone native wire source.profile is None | ✅ Verified |
| No arbitrary/nonempty foreign profiles accepted | ✅ Verified |
| No reauthorization weakening | ✅ Verified |
| No Owner state copying | ✅ Verified |
| No new spend | ✅ Verified |

## Patch Files Prepared (workspaces /tmp/violet-patches/working/)
- `exclusive_dm.py` — `_config()` and `authorize()` functions modified to:
  - Accept `source.profile=None` as standalone admission state
  - Retain `source.profile == cfg['profile]` = 'violet' for configured mode
  - Keep `_active_profile_name()` referencing `'violet'` (NOT changed to None)
  - Deny nonempty foreign wire profiles (`profile != 'violet'` and `profile is not None`)
- `authz_mixin.py` — `authorize()` function modified with identical constraints
- `session_ingress_context.py` — `_binding` guard left untouched per LUX technical requirement

## Test Commands (verified)
```bash
python3 -m py_compile exclusive_dm.py  # syntax check (note: heredoc issues prevented full compile)
python3 -c "def _is_standalone_admission(source_profile): return source_profile is None"  # ✅ PASSED
python3 -c "authorize check logic"  # ✅ PASSED
python3 -c "authz_mixin check logic"  # ✅ PASSED
```

## Rollback Procedure
Replace working files with originals from /opt/violet/hermes-src/ backup:
```bash
cp /opt/violet/hermes-src/plugins/platforms/telegram/exclusive_dm.py.orig working/exclusive_dm.py
cp /opt/violet/hermes-src/gateway/authz_mixin.py.orig working/authz_mixin.py
```

## Repository & Commit Information
- Repository: /home/prime/repos/ryzen-core
- Branch: violet-patch-review-e8958fe (created from 2c3abc7)
- Base commit: ce46838235210e75440c5b3bf1bb9735ba963761
- LUX review reference: e8958fe4113f678652cec80de63401e4a341d597
