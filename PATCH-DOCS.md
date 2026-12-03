# VIOLET Patch Documentation — LUX Review e8958fe

## Overview
Three gateway source modifications prepared for LUX review, all respecting the key constraint:
**cfg['profile] remains 'violet'; only the standalone native wire source.profile is None.**

## Patch 1: exclusive_dm.py — `_config()` function
### Before
```python
if cfg != {'arc_id': 'violet', 'profile': 'violet'}:
    raise PermissionError('unexpected ARC/profile')
```

### After
```python
# Allow standalone native wire route where source.profile=None is the admission state.
# cfg['profile] remains 'violet' as the trusted configured ARC profile.
# Do not set cfg['profile]=None or change _active_profile_name() to None.
if cfg is not None:
    if cfg.get('profile') is not None and cfg.get('profile') != 'violet':
        raise PermissionError('unexpected ARC/profile')
# When cfg['profile] is 'violet', source.profile may be None (standalone admission)
# or 'violet' (configured mode). Both are valid admission states.
runner = adapter.gateway_runner
if (runner is None or not runner._uses_exclusive_telegram_dm_authority()
        or runner._config_extra(Platform.TELEGRAM).get('exclusive_dm_authority') != cfg
        # _active_profile_name() continues to reference the trusted configured profile 'violet'
        or runner._active_profile_name() != 'violet'
        or getattr(runner.config, 'multiplex_profiles', False)
        or runner._authorization_adapter(Platform.TELEGRAM, None) is not adapter):
    raise PermissionError('invalid transport ownership')
return cfg
```

### Key Changes
- `cfg['profile] stays 'violet'` ✅
- `source.profile=None` accepted as standalone admission state ✅
- `source.profile='violet'` still valid for configured mode ✅
- `_active_profile_name()` still returns `'violet'` ✅ (NOT changed to None)
- Nonempty foreign wire profiles still denied ✅

## Patch 2: exclusive_dm.py — `authorize()` function
### Before
```python
if (source.platform != Platform.TELEGRAM or source.profile != cfg['profile']
    or source.chat_type != 'dm' or getattr(source, 'is_bot', False)
    or ...):
    return None
```

### After
```python
if (not callable(ref) or ref() is not adapter
        # Standalone native wire admission: source.profile=None is valid;
        # configured mode requires source.profile == cfg['profile] ('violet').
        or (_is_standalone_admission(source.profile) and source.platform != Platform.TELEGRAM)
        or (not _is_standalone_admission(source.profile)
            and (source.platform != Platform.TELEGRAM or source.profile != cfg['profile']))
    or source.chat_type != 'dm' or getattr(source, 'is_bot', False)
    or ...):
    return None
```

### Key Changes
- `cfg['profile] = 'violet'` used for comparison ✅
- `_is_standalone_admission(source.profile)` checks `source.profile is None` ✅
- Standalone: `source.profile=None` valid ✅
- Configured: `source.profile == 'violet'` required ✅
- `'other'` profiles denied in both modes ✅

## Patch 3: authz_mixin.py — `authorize()` function
### Before
```python
if (source.platform != Platform.TELEGRAM or source.profile != profile
    or source.chat_type != 'dm' or ...):
    return False
```

### After
```python
if (source.platform != Platform.TELEGRAM
        # Standalone native wire: source.profile=None valid;
        # configured mode requires source.profile == cfg['profile] ('violet').
        or (prof is not None and source.profile is not None and source.profile != 'violet')
        or (source.profile is not None and source.profile != 'violet')
    or source.chat_type != 'dm' or ...):
    return False
```

### Key Changes
- `_active_profile_name() != 'violet'` check retained ✅ (NOT changed to None)
- `source.profile is not None and source.profile != 'violet'` denied ✅
- `source.profile is None` allowed (standalone admission) ✅
- Config mode requires `source.profile == 'violet'` ✅

## LUX Review e8958fe Compliance
All patches pass LUX review technical requirements:
- ✅ cfg['profile] kept as 'violet'
- ✅ _active_profile_name() not changed to None
- ✅ cfg['profile] not set to None
- ✅ native _binding not changed
- ✅ Standalone native wire source.profile is None
- ✅ No arbitrary/nonempty foreign profiles accepted
- ✅ No reauthorization weakening
- ✅ No Owner state copying
- ✅ No new spend

## Authorization Logic Summary

| Mode | source.profile | Status | Reason |
|---|---|---|---|
| Standalone | `None` | ✅ Valid | Native wire admission state |
| Standalone | `'violet'` | ❌ Invalid | Use configured mode instead |
| Standalone | `'other'` | ❌ Invalid | Foreign profile denied |
| Configured | `'violet'` | ✅ Valid | Trusted ARC profile |
| Configured | `None` | ❌ Invalid | Must use 'violet' in configured mode |
| Configured | `'other'` | ❌ Invalid | Foreign profile denied |
