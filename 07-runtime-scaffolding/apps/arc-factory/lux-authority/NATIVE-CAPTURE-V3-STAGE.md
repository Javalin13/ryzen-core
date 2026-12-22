# Native capture v3 — source-pinned protected staging

Founder-provided VPS source and V2 test output (22 Dec 2026): source integrity PASS; 95/95 tests PASS twice as PRIME; no automatic wake. V2 independent LUX VPS qualification is not claimed. V1 73-test LUX isolation checkpoint remains historical.

## Actual source corrections

- `persistence/sqlite/authority/_admission_store.py:153-189` (80110082dd4fcb6daf1424dc1959330f8199424d7529c7964f1a4fa778e577d0): real claim increments the session runtime_generation, updates queued admission to started with same generation, records global messages.id transcript_mark in the actual claim transaction. The queued generation is not the final execution fence.
- `persistence/authority/admissions.py:92-111` (94e4045734c0e76a8c6b13db8037e9ae1e657b92ae0128d4f67d6fc57284d0c1): actual AdmissionRecord stores status and intent as typed enums. Normalize those two enum fields explicitly, not epoch/identity/integer fields.
- Queue and claim now verify actual protected session generation (next execution generation at queue, exact started generation at claim), independently read native DB bytes, and persist the real claim transcript high-water mark. Both originating assistant tool call and result must postdate the mark. No inferred mark from a later DB read. No V2 journal migration or proof upgrade.
- `gateway/run_plugin_injection.py:41-51` admission_turn_scope is plugin wait behavior, not a general native identity carrier; a non-plugin turn receives nullcontext. `gateway/session_finite.py:71-81` executes native admission in existing scopes including submission_turn_scope with native admission/request IDs. Existing scopes do not establish worker/tool identity propagation.
- `agent/tool_executor.py:1767` native agent handoff supplies actual task, tool_call_id, session and agent._current_turn_id to model_tools; skips hooks/middleware already run upstream. `agent/agent_runtime_helpers.py:2092` is an additional central caller. Need inspect and constrain these upstream paths, including agent-loop handled tools, prior middleware, managed worker/process boundaries, and direct registry calls. Central gate alone cannot protect arbitrary earlier model actions.

## Implemented stage — eight exact source edits

`stage_hermes_native_capture.py` validates exact installed whole-file SHA256 pins and unique AST function anchors before creating an external disposable staging directory. It renders and syntax-compiles patched copies without importing or executing Hermes.

1. gateway/session_automation.py: capture actual fresh committed queue row before native scheduling.
2. gateway/session_authority.py: capture actual started claim in _stamp_claim, then add claimed_turn_scope around _drain's existing native execution scope.
3. model_tools.py: check entry before argument coercion/alias/bridge/middleware handling; recheck and reserve at final registry dispatch closure, retaining native registry handler and native middleware/guards. Reject alternate connector dispatch in this qualification-only candidate.
4. tools/terminal_tool.py: require protected registry budget at native terminal entry; refuse background auto-promotion; require actual foreground entry and set its outer retries to zero in the qualification-only copy.

Required scope shim `lux_native_protected_runtime.py` has no auto-bootstrap and no fallback when trusted native claim context is absent. It opens distinct externally protected databases; checks exact native entry, registry, terminal, plan and foreground phases. The temporary per-registry budget cannot be used twice. This is a staged integration candidate only; the configured slot must originate from separately authorized protected bootstrap, not PRIME. The exact registry callback is bound by the patched code. Its phased callbacks and resulting transcript correlation still require real native runtime qualification.

The render checks eight anchor strings against the Founder-supplied installed source excerpts. Tests use synthetic SQLite and callback fixtures plus syntax-only stage fixtures; no actual shell, network, model turn, gateway activation, or installation. 44 capture + 9 dispatch + 10 runtime shim + 6 renderer + 48 existing native/admission regression = **117/117 local PASS**. Actual full-file VPS render pending. No root-owned state or live source written.

## Limitations and remaining commissioning blockers

- Real source staging only; generated copies omit actual trusted process bootstrap. No runnable release or live gateway patch. Do not copy staged files into PRIME's Hermes tree. The protected runtime must start from a fully reviewed root-managed code/dependency/config and dedicated service identity, with separately controlled native DB/capture state and probe executor. The shim verifies immediate file/parent restrictions only; cannot authenticate a same-UID attacker.
- ContextVar is deliberately fail-closed if a native worker/thread/process loses the claimed context. Native task/turn identities are bound at the first protected entry from actual native dispatcher arguments within the claimed scope; source-level claim-to-worker propagation and upstream agent-tool restrictions still unqualified. A forged same-principal caller is not independently authenticated by these objects.
- Earlier agent-loop tools or model middleware may bypass the central entry; real production mode must deny every nonapproved model-tool entry and unreviewed extension before side effects. Inspect exact upstream agent tool executor, runtime helper and ingress worker route. Protect direct registry invocation and native executor. Foreground wrapper retries are disabled by staged edit, but backend-internal process retries, initialization, fallback and privilege separation still need real review; no claim that one OS subprocess executed.
- Native queue/claim hooks run after actual native commits. On any failure, never treat committed queue or started row as accepted proof; protected runtime must refuse model execution and provide explicit reviewed recovery/rollback. Do not strand actual production sessions while testing.
- If the protected native route/session/epoch cannot be preserved, stop and review/re-pin. Do not count a synthetic stage or altered route as a live cycle. Canonical controlled publication and separate first/second LUX signed decision review remain required.
- Current LIVE_DEPLOYED=NO, RUNTIME_QUALIFIED=NO, PRODUCTION_AUTHORIZED=NO, AUTOMATIC_WAKE_AUTHORIZED=NO.

**Superseding stage:** V4 expands the source-pinned stage to direct ingress and earlier agent routing guards, with negative entry rehearsal. See NATIVE-CAPTURE-V4-UPSTREAM.md. V3 actual VPS staging remains historical and uninstalled.
