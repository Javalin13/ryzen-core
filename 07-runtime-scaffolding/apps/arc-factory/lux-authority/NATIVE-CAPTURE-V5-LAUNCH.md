# V5 — native model launch, sequential dispatch and context revocation

22 December 2026. **Qualification-only review branch. Do not copy these staged files into ordinary PRIME's runtime.**

## Actual VPS checkpoint

V4 f07d8db4cc39a79d6302a0811396a047c8c6ba83: Founder supplied source integrity PASS, 124/124 VPS tests, seven staged actual source copies rendered and compiled, and seven actual staged entry definitions refused an unconfigured context. No live install or execution.

The subsequent native-launch inspection identifies:
- gateway/run_turn.py _run_agent_inner (2042–2150): optional proxy branch before agent construction, then the actual gateway worker launch at 2125; pending activity can recurse through _run_agent_queued_followup.
- gateway/run_turn_runner.py _run_conversation_with_approval (1076–1157): actual model call at 1140 with native task_id=ctx.session_id; approvals/prelude are registered earlier. Guard this worker entry before any of those operations. No invented provider id.
- agent/tool_executor.py sequential (989) and concurrent (1464) submissions already use propagate_context_to_thread. Their source comments explicitly describe context propagation. The gateway worker submit implementation and actual runtime propagation are not independently exercised. Do not silently restore missing context from model input.
- _dispatch_authorized_once (687–783) runs hosted scope, plugin pre-hooks, argument pruning, existing RYZ3N freshness and guardrails before the executor. Preserve ALL existing policies; entry check before these hooks. _hermes_pipeline (842–859) runs request and execution middleware: compare original and relay arguments before that request-middleware entry. No claim that every earlier relay, batch-preparation or provider hook has been audited.
- _execute_tool_calls_sequential (1924–1979) starts parsing/routing a batch; require exactly one call and one sequential batch per claim. Explicitly refuse ordinary concurrent worker submission/direct worker entry and prepared alternate worker consumption. A split or pre-started prepared batch is not established safe; full agent-loop origination and preparation must be constrained by the qualified runtime.

## Changes

V5 extends V4 from 17 to 27 exact AST-scoped anchors across nine pinned Hermes files. All ten new anchors matched the supplied installed-source excerpts. Direct model route and actual worker entry are once only; proxy, queued follow-up, concurrent worker and prepared alternate dispatch are refused; single model entry and single sequential batch are required before protected tool entry. Earlier RYZ3N freshness, native terminal approvals, native policy and guardrails remain intact.

A ContextVar reset alone does not revoke a context previously copied into a worker. ActiveClaim and RegistryBudget now carry shared closed flags, checked under locks; scope exit revokes stale copied contexts. Check claim again before/after the registry callback. This is a staged application guard, not process isolation or cancellation of a callback already running when the claim closes. An isolated bounded process/executor and termination/recovery policy remain mandatory.

130/130 local targeted tests, including synthetic copied-context one-shot dispatch and stale claim/registry-context refusal, and 15 selected staged entry fixture refusals. Local stage uses source-shaped fixtures, not a live Hermes install. Actual installed-source stage/negative rehearsal pending VPS.

## Next architectural gate

Plan a separate disposable protected qualification principal/process (neither PRIME nor LUX signer), root-reviewed immutable code/dependency/launch chain, dedicated private native/capture state, no production login/session secrets, and a narrow fixed diagnostic executor. Only explicitly reviewed native route/session/fence can qualify; if the currently reviewed identity cannot be preserved, re-pin and obtain independent review instead of claiming continuity. Establish the exact gateway thread launch, earlier batch/relay preparation, local backend subprocess restrictions, and trusted bootstrap in that isolated runtime. No account/service creation, model provider credential copying, live data migration or network/runtime launch is authorized by this commit.

A positive real native turn, exact durable proof reconciliation and separately authorized two consecutive live cycles have NOT occurred. R2 historical AMBER is not GREEN. LIVE_DEPLOYED=NO; RUNTIME_QUALIFIED=NO; AUTOMATIC_WAKE_AUTHORIZED=NO.
