# Native capture v2: queue, claim, dispatcher boundary

2026-12-22 — review only. **No installer, live source patch, service restart, production policy, grant or dispatch.** The previous independently qualified 73-test scratch run at 0f90536 is historical v1 evidence, not v2 deployment qualification.

## Corrected native contract

Founder-provided installed source:
- `persistence/sqlite/authority/_admission_store.py` (earlier actual writer inspection): new admission INSERT includes owner epoch, status queued and stored fingerprint, but not the final execution generation.
- `persistence/authority/admissions.py`: AdmissionRecord explicitly omits raw payload_json, payload_digest, lineage_json and includes decoded payload.
- `gateway/session_automation.py:768-786`: exact committed `store.admissions.admit` result and created flag, before tracked scheduling.
- `gateway/session_authority.py:45-52` (sha256 5d1c249e909bb12dbec6cfeb00736dc20975e5810ffef888c13e0aaf2b8dfc47): admission_row uses asdict(record), drops queued_owner_epoch; it does not recreate omitted stored fingerprint.
- `gateway/session_runtime_workers.py:119-160` (56a1358b17328809ebac7b1775d671a03f8938bb0290812b14acd2fa3b03f538): native worker write, loop-side follow-up, after scheduling, cancellation/shielding.
- `gateway/session_authority.py:1257-1277`: actual store claim return passes to _stamp_claim, whose stream stamp is authority epoch, execution generation, and admission id. `_drain:1448-1452` wraps actual finite execution in admission_turn_scope; `_execute_claimed:1376-1414` calls execute_finite_admission and differentiates completed/failed/unknown.
- `model_tools.py:918-1022` (a62d2ac80ab2ec358bee75071228aee50e62c0dbd600a05a3cb5f2cf108ef267): handle_function_call receives tool_call_id, task/session/turn ids, normalizes aliases, allows bridge/connector handling and middleware, invokes central execution.
- `model_tools.py:861-891`: _execute_tool has _CallIds and a final _dispatch(next_args) closure; registry.dispatch happens AFTER tool execution middleware, or dispatch_connector_call for connectors. A gate only in the terminal handler misses bridge and alternate tool surfaces; a gate only before middleware cannot constrain changed arguments.

## Implemented v2 candidate

- Replace v1 record_admitted with record_enqueued and record_claimed. Compare actual native record return with the protected query-only native DB snapshot. No caller-supplied digest substitute. Pin actual stored payload bytes, principal, identity, lineage and expected owner epoch.
- Queued state can never reserve a tool. Require a distinct started row with the same admission ID/sequence, unchanged payload bytes and exact reviewed claimed generation. The queued generation is recorded separately and need not equal the execution stamp. A failed/missing or reordered queue/claim correlation cannot qualify. New v2 journal schema; no automatic migration of v1 scratch state.
- Retain durable one-shot reservation, refusal on failed/malformed result, exact terminal bytes, and additionally verify unchanged admission bytes when comparing the closed native transcript. The first captured slot is only a local negative fence for slot 1; upstream signed decision gate remains mandatory.
- `lux_native_dispatch_boundary.py` adds explicit entry/registry adapters. Mandatory native task/session/turn/tool-call IDs, original and post-middleware exact command checks, no bridge/alias or alternate tool. Trusted fixed registry callback invoked only once after durable reservation; capture untouched return, preserve it for native persistence. Exceptions cannot create another reservation. This deliberately does not enforce the OS privilege of the callback or the internal foreground retry count: those still require real protected-runtime integration.
- 38 capture tests (including 13 additional relative to v1), 9 dispatcher tests, and 48 existing native/admission regression tests: **95/95 local PASS**. Fixtures only; no shell, native dispatch or actual command used. Previous v1 73-test VPS qualification remains intact.

## Required native integration

1. Bind the real created queued commit before schedule, and the actual claimed row before execution. Query the protected native DB via a separate read-only snapshot at each point. A concurrent claim that advances before the queued snapshot, missed hook, protection failure, unexpected stamp, or claim mismatch must stop qualification, not reconstruct success from final records. Because the native write may already be committed when capture refuses, reviewed recovery/rollback must handle actual queued/started state.
2. Trace the existing admission_turn_scope and execute_finite_admission to actual model tool call context, including worker/thread/process boundaries. Exact task/turn IDs must originate from that trusted claimed runtime, not the model or an assumed equality to the session ID. Inspect the claim writer and record type explicitly to confirm generation and return shape. No fabricated hook or claim-to-tool identity.
3. Before any alias/bridge/connector/middleware handling, check_entry; at final registry dispatch closure check original and effective args, reserve once, invoke actual native terminal handler, capture its untouched result. Verify native result persistence, deny all other model side effects or alternate registry entry paths and unreviewed plugins. Restrict foreground execution to exactly one attempt with no background promotion, fallback, or uncontrolled shell privileges. Do not bypass existing safety guards. If a reviewed runtime cannot guarantee this, stop.
4. Stage only under a distinct protected service identity with root-reviewed code/dependencies, controlled config, native state, capture DB, and restricted executor. Do not migrate active PRIME/session or authorize production until protection, precise source integration, native-route continuity and rollback are tested independently. If instance/session/epoch rebind changes pins, review and re-pin rather than counting a scratch route as production.
5. Canonical controlled publication and separate LUX decision still require verified current receipt and authorized two-slot plan. No indefinite wake.

Current state: LIVE_INDEPENDENT_EVIDENCE_CUSTODY=UNQUALIFIED, PRODUCTION_AUTHORIZED=NO, AUTOMATIC_WAKE_AUTHORIZED=NO.

**Superseded review:** V3 incorporates actual claim generation, typed status/intent, native transcript mark and source-pinned staged hooks. See NATIVE-CAPTURE-V3-STAGE.md. V2 local and VPS results are historical; no integration deployment is claimed.
