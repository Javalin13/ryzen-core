# Protected native capture gate — review candidate

22 December 2026. **No production authorization. No installation, wake, grant or dispatch.**

## Actual VPS source findings

The Founder supplied the complete pinned-source excerpts; the seven digests and 9 VPS source-review tests passed. The hooks must be derived from this specific Hermes runtime, not a simulator:

- `gateway/session_automation.py:768-786`: nested native store admission write calls `store.admissions.admit` with the actual epoch, principal, session, request identity, payload and gate; returns the committed row, stamps replay.created, and uses tracked_write with scheduling after admission.
- `tools/terminal_tool.py:1780-1854`: model terminal handler normalizes arguments and passes task/session to the native terminal executor. It does not expose a native admission id or unique tool-call identity at this inspected boundary. Hooking here alone is insufficient.
- `tools/terminal_tool.py:1423-1492`: foreground wrapper invokes the selected environment; retries transient backend failures, has a distinct yielded-to-background result, and delegates finalization. `tools/environments/local.py:1268-1327` launches a shell using the runtime's process authority, environment and inherited file descriptors. A configured backend is not itself a complete sandbox of all model tools.
- `tools/terminal_tool_result.py:218-290`: native finalizer transforms/redacts/truncates the output and serializes the tool result. Capture the actual final dispatcher return/persisted bytes, not a raw subprocess result or a model summary. If any serialization differs, correlation must refuse.
- `tools/terminal_scope.py:169-249`: scoped terminal configuration supports a managed overlay and pinned backend, but does not demonstrate control of non-terminal tool surfaces.

## Implemented offline core

`lux_native_capture_gate.py`:

1. Bind a separately reviewed plan/slot, exact direct route/cycle/target/fences and prompt/source/provenance digests, exact command and full arguments digest and expected result.
2. Record a *fresh* actual native admission return (the adapter supplies authentic row stamp, identity, principal, payload, fingerprint, intent and created flag).
3. Reserve exactly one terminal tool call using native turn context and unique call id from the trusted central dispatcher. Deny delegated/other session contexts, non-terminal tools and every argument except the exact reviewed command. Optional arguments materialized by a provider are deliberately refused until a separate reviewed contract permits them.
4. Commit the reservation before execution. A random in-memory ticket binds the return; only its hash remains in the journal. Restart cannot create a new reservation. The gate does not itself execute a command. Invalid, yielded, incomplete or failed returns cannot become a successful capture; malformed/failed results permanently refuse the slot. There is no reset API.
5. Check the captured exact result bytes and tool call identity against the closed native admission/terminal proof in a query-only snapshot. Refuse even identical output with different result bytes, mismatched call id, delegated result, or non-completed outcome.

The second slot requires prior capture, but that is only an additional negative fence: the already reviewed signed-plan ingress must separately verify LUX's first acceptance before admitting slot 1. This module has **no** wake, root grant, signer or issuance path.

25 local tests cover positive synthetic capture/native proof and failure/refusal/restart/correlation/slot-order cases. No actual command was executed by those fixtures. The module assumes its caller is trusted; a same-UID attacker can supply fabricated objects or edit a writable journal. It does not make the current PRIME-owned gateway trusted.

## Integration required before commissioning

- Keep the live gateway and policy unchanged. Stage a reviewed native runtime with a distinct protected service identity. Ensure code, dependencies, configuration, working directory, admission/terminal state and capture journal cannot be modified by PRIME or model tools. Do not copy secrets into a review slot. Verify process/tool privilege boundaries and rollback first.
- Identify the actual central dispatch and the native queued-admission-to-model-turn context propagation. Bind the real committed row before it can schedule work; ensure exact row, task, call, session and admission identifiers survive the handoff. Fail closed if available context does not match. The existing handler's task/session kwargs alone are not sufficient. Do not invent a callback or pass identifiers supplied in model arguments.
- Adapt centralized tool dispatch for the explicitly authorized qualification turn. Deny alternate code execution, file changes, delegation, plugins and indirect tool bypasses; allow only one exact reviewed terminal probe under a reviewed nonprivileged executor. Preserve native admission, terminal execution, transcript persistence and route/epoch identity, or explicitly re-pin after review. Refuse terminal foreground promotions/retries that introduce ambiguity. A separate bounded canonical publication path needs review; do not allow arbitrary Git write commands or give LUX's core read credential write power.
- Confirm actual source-level integration, real UID custody, native context and final persisted bytes in a scratch rehearsal before separate Founder commissioning. A synthetic scratch pass is not a qualifying live cycle. Never turn a PRIME-writable DB snapshot into a root grant.

No changes to PRIME or Hermes were made by developing this core. Current status: LIVE_INDEPENDENT_EVIDENCE_CUSTODY=UNQUALIFIED, PRODUCTION_AUTHORIZED=NO, AUTOMATIC_WAKE_AUTHORIZED=NO.

**Superseded API:** the v2 review replaces the single admission hook with queue and claim capture; see NATIVE-CAPTURE-V2-INTEGRATION.md. The original v1 test checkpoint remains historical.
