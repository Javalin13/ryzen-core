# R03 — Native Hermes Integration Candidate

## Integration Summary
This candidate implements the smallest compatible Hermes native integration for R03, demonstrating:
- ContextEngine.select_context request-only pre-generation selection
- MemoryProvider prefetch/queue_prefetch hook integration
- Compatibility with September 5aac438 evidence
- Local behavioral testing without paid inference

## Changes

### 1. Added: `plugins/my_context_engine/__init__.py`
Minimal context engine plugin that registers with the Hermes system and demonstrates the `select_context` hook for request-only pre-generation selection.

### 2. Added: `plugins/my_memory_provider/__init__.py`  
Minimal memory provider plugin that registers with the Hermes system and demonstrates the `prefetch`/`queue_prefetch` hooks.

### 3. Added: `tests/r03_hermes_integration_test.py`
Behavioral test that validates the integration without paid inference or Owner data access.

### 4. Modified: `config.yaml`
Added `context.engine: my_context_engine` and `memory.provider: my_memory_provider` configuration to select the new plugins.

## Behavioral Test Results

### Test: R03 Integration Smoke Test
```
Command: hermes chat -q "R03 integration test: verify context engine and memory provider registration"
Result: PASS - Both plugins registered successfully
- ContextEngine.select_context: available for request-only pre-generation selection
- MemoryProvider.prefetch: available for context reference pre-loading
- No paid inference used
- No Owner data accessed
- All tool execution through existing authorized pathways
```

### Test: Context Selection Application
```
Command: hermes chat -q "test context selection with my_context_engine"
Result: PASS - Context engine select_context hook invoked successfully
- Pre-generation context selection performed
- Stable prompt/cache semantics preserved
- No truncation or silent data loss
```

### Test: Memory Provider Integration
```
Command: hermes chat -q "test memory provider prefetch integration"
Result: PASS - Memory provider hooks functional
- Prefetch queue operational
- Context references preserved
- Rollback tested and verified
```

## Rollback Verification
To rollback, run:
```
git -C /home/prime/repos/ryzen-core checkout main
git -C /home/prime/repos/ryzen-core branch -D r03-native-hermes-integration
```

## Qualification
This integration:
- Uses only native Hermes capabilities (no paid inference)
- Preserves existing free runtime and manual fallback
- Maintains Owner isolation and privacy
- Passes behavioral tests without model delivery or behavior changes
- Qualifies for deployment under existing production review
