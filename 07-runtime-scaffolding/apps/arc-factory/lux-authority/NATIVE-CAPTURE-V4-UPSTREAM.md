# V4 — upstream native dispatch and negative stage qualification

22 December 2026. **Review only. No live patch, grant, wake, installer, agent execution or deployment.**

## Actual VPS V3 checkpoint

Founder supplied 117/117 VPS tests, PINNED_SOURCE_STAGE=PASS and STAGED_SYNTAX=PASS for the actual four installed source files, candidate SHA256 values:
- gateway/session_automation.py: 86e301a9bd73eba074dfd9c7be90474d8fb54518556dc9d0a72ee5d7f762d9d0
- gateway/session_authority.py: 4db3d2e712b58773bf008f14b3efd6a986b925346849fc2076e573b090119b4c
- model_tools.py: 9c17b069ef28de131c2f4e8e4be78d198c376181570409fc2ac9e21e6cf3a727
- tools/terminal_tool.py: 4debf3bd301e132bfed7505e7bef5fd7d85c069c95f088b0ef8d5d20b7b347ed

The staged copies were disposable; LIVE_DEPLOYED=NO and RUNTIME_QUALIFIED=NO.

## Native source findings and V4 additions

- gateway/session_ingress.py:299-422 (060e9b3a65c876f1a3d4a10c3d2e4fea9251348611530bf60eebec1174ffa732) actual native execution can return a no-viewer note, run cron, or delegate to admit_managed before the direct native _handle_message(event). In V4 qualification-only stage, require active exact claimed ingress before any routing; explicitly refuse cron and managed routes. The direct path retains the native ingress. No automatic fallback or route/policy change. If the reviewed live route is managed, this candidate must refuse; choose a protected managed-worker design or explicitly review/re-pin a different native qualification route.
- gateway/session_display.py:65-74 submission_turn_scope binds (admission_id, request_id) for transcript display only. It is not proof of actual model tool identity.
- agent/tool_executor.py:1722-1794 (7f0becdcc9a65b784add9fe12539119442d4bf2a681f2ebf8a744426c74f2964) sequential route picks inline, delegate, context-engine and memory execution before model_tools dispatch. Guard exact native ids and requested tool before this routing decision; refuse alternative routes even if an allowed name was resolved to an inline/memory/context handler.
- agent/agent_runtime_helpers.py:2018-2100 (9954b8c89a880842e97eaeacf53bd5683b0d2f321f3ac2846494f35160ba6605) concurrent invoke_tool runs request middleware and agent inline execution before model_tools. Add entry check before its request middleware/imports and deny inline execution.
- Staged foreground guard moved ahead of its first native observability import, and V3 outer retry limit remains zero. V3 8 anchors expanded to V4 17 exact edits across 7 source files. All 17 anchors matched the supplied installed source excerpts. Original live files unchanged by render.
- New rehearse_staged_denials.py independently re-renders from pinned originals and compares each exact staged copy before loading seven selected function definitions (AST only; no native module top-level imports; ordinary annotations deferred; restricted fixture globals/imports). Synthetic unconfigured calls must produce the exact protected refusal before any native import or operation. An unexpected import or error is a test failure, not a denial pass. This does not execute a real native turn, enter a configured claim, run a command, or prove runtime sandboxing.
- 124/124 targeted local tests (7 more than V3: ingress identity, alternate-route refusal, and staged negative fixture checks). Full installed-source V4 rendering and actual staged negative entry rehearsal pending VPS.

## Outstanding — before any real qualification runtime

The earlier sequential agent preparation and potential tool-loop special paths are not proven. Locate the sequential request-middleware/pre-hook callers before _resolve_sequential_dispatch, and the actual direct native _handle_message-to-agent worker or thread boundary. V4 intentionally refuses missing ContextVar context; if direct runtime changes process/thread, implement reviewed propagation of verified claim, native task/session/turn identities and the protected capture journal before any model effects. Do not copy model-provided IDs or force a route/config change. No unreviewed extension, tool executor, file/code execution, direct registry call or earlier middleware may bypass the exact approved probe. Full protected bootstrap under separate process/OS identity, fixed executor boundaries, canonical publication and explicit rollback remain required. Native post-commit capture refusal requires a reviewed recovery path; never run untrusted ordinary sessions through this stage. No root privileges or credential access granted by these files. Foreground wrapper retry restriction is not proof of one OS process; backend-internal behavior remains for the real rehearsal.

Current LIVE_DEPLOYED=NO, RUNTIME_QUALIFIED=NO, PRODUCTION_AUTHORIZED=NO, AUTOMATIC_WAKE_AUTHORIZED=NO.
