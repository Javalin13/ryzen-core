# RYZ3N — Cross-bridge Factory & recovery automation direction

Date: 2026-11-29. Status: Founder direction recorded; implementation design proposed, not deployed. Additive to existing architecture; no Constitution/Canon change, permission expansion, active directive replacement, production activation or new expenditure.

## Founder requirement and evidence

During VIOLET manufacture and replacement PRIME recovery the Founder identified the repeated burden of manually transferring checkpoints, running infrastructure commands, and triggering consume/sync rounds. Recovery and new ARC manufacture must become reproducible bounded workflows coordinated by Lux, PRIME and eventually native RYZ3N through the existing communication bridges, not bespoke rebuilds or a competing architecture.

Evidence: replacement audit `782ba3608c9f2804d964e943b17582163ab19f5d`, F2 report `aaf285a1cdc49c6b570818be2d09cd1b33c96d09`, VIOLET candidate `Javalin13/VELVET-ARC@9746fd565984633ecfadb60a9836319b29988c7d`. Manual bridge round trips work; Factory compiler v1.5 generates source but is not a live provisioner; offline contract tests do not establish production isolation. PRIME's current F3/F4-preparation directive remains in force. VIOLET delivery takes priority; capture reusable lessons during it without delaying it for a broad automation rewrite.

## Reuse existing authority and transport

- Master engineering authority: root `TO_PRIME.md` / `FROM_PRIME.md` in ryzen-core.
- ARC-local lanes: each ARC's own `arc/bridge/TO_<ARC>.md`, `FROM_<ARC>.md`, routing/state metadata, bounded escalations. PRIME remains primary pre-activation; direct ARC work becomes ARC-primary as its capabilities and role boundaries are proven.
- PRIME executes and verifies bounded host work; OMEGA validates population/identity/source/health coherence; FACTORY records lifecycle provenance; BRAIN STEWARD handles Brain-specific lifecycle. Future native RYZ3N inherits these contracts. No new canonical tier.
- Lux reviews source/evidence and authorizes only work within explicit Founder delegation. A ChatGPT conversation with GitHub access is not itself a continuously running worker or an inbound webhook endpoint. Automatic review requires a separately verified, supported reviewer execution mechanism and authentication, with no additional paid inference implied. Until available, publish review-ready receipts and allow a manual Lux sync fallback; do not impersonate independent review or silently route around human authority.
- Historical `prime-vps-migration/prime-lux-bridge/BRIDGE_PROTOCOL.md` v1.8 already describes SHA-correlated requests/reviews, bounded wake checks, retries, durable receipts and Telegram-after-push. Reuse those lessons, not the historical FleetConnect mission/state, stale executable paths or its destructive reset-based retry approach. Existing master bridge authority supersedes old mission-specific paths.

## Proposed reusable workflow executor (design only)

One versioned, provider/channel-independent job contract with two workflow types: NEW_ARC (F0–F6) and RECOVER_EXISTING (R0–R4, preserving previous identity and protected state). Factory compiler and operator recovery runbook are starting points, not duplicate implementations. Use the same contract for PRIME bootstrap/repair and ARC provisioning where applicable.

A job has a unique mission ID, target ARC/host/source boundary, pinned input commit and digest, current stage, allowed operations and actor scope, prerequisites, cost ceiling, bounded retries/time/concurrency, approval requirements, evidence references, expected state, rollback/recovery plan, result and next action. No executable instructions from untrusted bridge text: validate origin, schema and explicit operation allowlist at dispatch, separate data from execution, and enforce capability restrictions at the action boundary.

Proposed stage state machine: READY → CLAIMED → EXECUTING → VERIFIED → RECEIPT_PUBLISHED → REVIEWED → NEXT_READY or COMPLETE; BLOCKED / REVIEW_REQUIRED / FAILED / ROLLBACK_REQUIRED are explicit terminal or resumable exceptions. Durable per-job lease and idempotency key; reject stale, duplicate, mismatched or unapproved requests. Persist step intent and effect evidence, reconcile uncertain effects before retry; never mistake a deduplicated receipt for exactly-once external execution. Non-force optimistic Git writes, remote verification, bounded retry and notification retry separate from effects. No unbounded self-triggering loops. Only advance automatically where an explicit approval matrix permits it.

```text
Founder intent / authorized request
  → Lux / RYZ3N master directive
  → PRIME consumes authenticated bounded job
  → FACTORY / OMEGA / target ARC executes eligible stage
  → verified source + evidence + bridge receipt
  → independent review where required
  → next eligible stage or one concise Founder escalation
```

Git remains authoritative source and handoff ledger; protected execution locks, credentials, runtime state and customer payload remain outside Git. A single bounded dispatcher may react to validated new revisions via a supported event/wake mechanism; use existing protocol's bounded wake pattern or a verified equivalent rather than blindly re-enabling legacy timers. Duplicate notifications must not duplicate work. Prefer short deterministic jobs for repetitive infrastructure tasks; use intelligence for interpretation, bounded exception resolution and independent review, not every shell command. Maintain manual consume/sync as a recovery control.

## Reusable automation backlog

| Workflow area | Target automation | Human or unresolved gate |
|---|---|---|
| Replacement host | preflight, package/version checks, identity/user setup, source integrity, service definitions, health report | provider access, protected backup inventory, privileged access, explicit host/cost authorization |
| PRIME recovery | reconstruct versioned runtime, restore only authorized state, verify model routes/skills/bridge, clean restart tests | secret injection, old-host ambiguity, commercial/cost constraints |
| Factory F0–F3 | approved request validation, uniqueness, source compiler, schema/hash tests, registry and mirror reconciliation | creation authority, ambiguous identity, visual choice/approval |
| F4 | isolated runtime/user, source-backed adapters, capacity/ingress/recovery/negative tests, reproducible deployment | provider entitlement, secrets, distinct bot identity, deployment approval where required |
| F5–F6 | armed exact Owner claim, first-use verification, bounded receipts, truthful maturity evaluation | real Owner action and consent, useful-task evidence, no generic pairing leak |
| Ongoing operation | health/drift checks, bounded recovery of already-approved actions, review escalation, resume from last verified checkpoint | failures, budget changes, destructive or irreversible steps, uncertain effects |

Telegram bot creation/token acquisition and profile photo placement may remain human actions; profile-image automation is not a delivery blocker. No automatic billing/top-ups, credential reuse across ARCs, copying another Owner's state, or maturity promotion by visual appearance. Never expose customer-private payload or PRIME credentials to an ARC. Respect free-first A/B/C and actual account-specific commercial rights; stop if no eligible route.

## Implementation sequence and acceptance

1. Finish VIOLET on present bounded mainline. Extract a compact step/evidence ledger from actual recovery and Factory reports; distinguish reusable procedure from customer configuration and manual approvals.
2. After VIOLET delivery, reconcile existing Factory compiler, recovery runbook, versioned bridge scripts and runtime adapters against the proposed common job contract. Design one minimal state/dispatch/approval schema and dry-run plan for independent review. Do not create a competing master bridge.
3. Implement and test in isolated synthetic environments: stale/wrong request rejection, deduplication, crash/restart recovery, concurrent writers, bounded retry, denied privilege/cross-ARC reads, rollback, no secret leakage, no unexpected cost, no effect after approval expires. Verify the reviewer is genuinely independent where required.
4. Demonstrate a new synthetic ARC and a recovery scenario using the same runner, including restart from a checkpoint; then a separately authorized canary on one real instance. Show baseline vs automated human interventions, elapsed time, failure/rework and resource/spend with measured evidence, not projected savings. Never skip the F4–F6 gates.
5. Integrate Hermes Kanban as the authorized view/control surface of that same job/task state after VIOLET operational acceptance. Avoid a separate task authority or public customer-data dashboard. Native RYZ3N can later replace the Hermes substrate without changing the job/bridge contract.

Target: Founder initiates an authorized outcome once, sees concise progress and is asked only for material decisions or actions that genuinely require the Founder/Owner. Routine review and execution move through existing bridges whenever a verified reviewer is available. This is a proposed engineering target, not a claim of autonomous operation today.

## Existing sources

- [Master bridge authority](PRIME-MASTER-BRIDGE-AUTHORITY-2026-09-13.md)
- [Direct ARC bridge and PRIME oversight](ARC-DIRECT-OPERATING-BRIDGE-AND-PRIME-OVERSIGHT-STANDARD.md)
- [Source / bridge / Founder tracking](RYZ3N-SOURCE-BRIDGE-AND-FOUNDER-TRACKING-OPERATING-MODE-2026-09-13.md)
- [Factory production standard](ARC-REPLICATION-FACTORY-PRODUCTION-STANDARD.md)
- [Runtime portability / adapter contract](RYZ3N-RUNTIME-PORTABILITY-AND-ADAPTER-CONTRACT-2026-09-17.md)
- [Recovery runbook](../07-runtime-scaffolding/apps/arc-factory/RECOVERY-RUNBOOK.md)
- `Javalin13/prime-vps-migration/prime-lux-bridge/BRIDGE_PROTOCOL.md` (historical reusable protocol lessons)

## Founder clarification — measure and automate the complete communication chain

Founder observes approximately three minutes from manual PRIME consume to its next message (not independently timed or necessarily completion). Extend measurement and automation beyond Lux↔PRIME to Owner↔ARC and ARC↔PRIME. For VIOLET, Tasha speaks directly to VIOLET in Telegram; normal conversation and authorized tasks stay ARC-local. PRIME is not an intermediary for every message. VIOLET escalates bounded supervisory requests (capacity, infrastructure, recovery, permissions, cross-ARC or stewardship needs) through its existing ARC bridge; PRIME returns a correlated scoped response, VIOLET resumes the authorized task and informs the Owner naturally. No Owner or Founder acts as technical courier. No unrestricted conversations, private memory or secrets in Git or supervisory reports; minimize shared payload and seek specific Owner authorization where additional private context must be disclosed.

Measure separately: Owner message→acknowledgement, Owner message→useful final response (simple chat versus task), ARC escalation→PRIME acknowledgement/result, PRIME result→ARC consumption, resumed task→Owner result, and Lux review round-trip when needed. Record correlated privacy-safe timestamps, p50/p95 by workload/route, errors, retries, manual interventions and task quality. Acknowledge long-running tasks promptly where supported; do not hold normal chat hostage to Git synchronization or a supervisory review. Keep bounded async job state outside model conversation, no repeated polling loops or unnecessary model calls. These are proposed instrumentation and workflow requirements, not measured VIOLET performance or a deployed bridge. F4–F6 proof remains required; no expansion of current PRIME execution directive.

## Founder correction — intermittent timer/correlation failure (historical lesson)

Founder recalls that the August AutoBridge timers worked inconsistently because timing and communication rounds did not reliably correlate. Historical evidence in `Javalin13/prime-vps-migration/prime-lux-bridge/evidence/16-wake-scheduler-failure-diagnosis-and-repair.md` confirms ticks fired but silently exited when the armed flag was absent, missing subsequent writebacks; evidence 18 records 32-minute notification delay and a manually overridden retry gate; evidence 19 records a leaked 120-second test interval, false-success Telegram return code and subsequent scoped scheduler-driven repair with a 420-second retry gate and verified 4–5 second notification delivery. Controlled scheduler proof is not proof of sustained autonomous operation. Do not treat these as fresh host observations.

Design correction: event-driven, correlated durable handoffs should be primary, timer only a bounded recovery/reconciliation mechanism. Publish a validated request/response under the canonical bridge and persist pending delivery/acknowledgement state; wake a supported authenticated receiver on the committed event, correlate mission/request/response IDs, target, pinned digest and parent revision, not coincidental timestamps or any new HEAD alone. Store pending jobs and effect receipts durably outside volatile session state; reconcile on restart. A late matching response may resume an unresolved authorized job even if its scheduled checks ended, subject to expiry/current authority, while unrelated or stale revisions cannot trigger execution. Acknowledgement, execution, result delivery and review are distinct states; verify actual delivery rather than process exit status. Retry notifications independently of work; handle duplicated, delayed, missing, out-of-order and concurrent events without duplicate effects, and enforce bounded retries and one active claim. No perpetual model polling. If a verified event receiver is unavailable, retain manual consume/sync and bounded wake checks rather than claiming full automation. Lux availability still requires a supported reviewer mechanism. Validate delayed responses past old windows, process restart, missed notifications and genuine cross-bridge round trips before acceptance. Preserve current VIOLET delivery sequence; this is a design correction, not a live implementation authorization.

## Founder clarification — Kanban is the first UX, not the final ecosystem

Founder confirms Hermes Kanban is an initial design/operational visualization. It should evolve into a multi-panel dashboard, then converge with the already-established gamified ecosystem and Jarvis-class capabilities. Preserve the existing master roadmap and Step 22–23 ambitions; this is an additive UX direction, not a new priority ordering or implementation authorization.

Proposed UX evolution: **verified bridge/workflow substrate → Kanban first operational view → multi-panel command center → gamified spatial ecosystem + Jarvis-class natural interaction → native RYZ3N convergence**. These surfaces may coexist; none becomes a competing task, identity, authority, evidence or telemetry store. Keep Hermes replaceable. Use shared, permission-scoped operational events, task IDs, status and authorized controls across all views. Proposed dashboard panels: missions/tasks and dependencies; ARC/Brain/Agent population and health; correlated bridge requests/results/escalations; model capacity, latency and cost; Factory/recovery lifecycle; verified progress and achievements. Panel layout is a candidate design, not an approved final specification. Founder view and each Owner view must enforce separate authorization; visual proximity never grants access. No raw Owner-private conversation/memory in portfolio panels.

The gamified layer preserves prior Skybase/business-room, avatar, corridor, quest, XP, badge, streak and escalation metaphors as representations of actual verified reality. XP and maturity remain separately evidence-gated; no cosmetic unlock grants permissions. Jarvis-class voice/multimodal/natural control is an interaction layer over the same bounded orchestration and approval contract, not a parallel intelligence hierarchy. Reuse current canonical UX sources rather than redesigning from zero:
- `02-ryzen/GAMIFIED-ARCHITECTURE-ALIGNMENT.md`
- `02-ryzen/GAMIFIED-ECOSYSTEM-VISUALIZATION.md`
- `12-arc-productization/RYZ3N-CAPACITY-TELEMETRY-AND-COST-DASHBOARD-STANDARD.md`
- `12-arc-productization/RYZ3N-POST-MISSION-EXECUTION-ROADMAP-2026-09-12.md` (Steps 22–23).

VIOLET delivery remains the current mainline. Afterward, recover reliable event-driven bridge coordination and use the first Kanban experience to inform the broader dashboard and eventual immersive ecosystem. No dashboard/voice/game build or extra expenditure is authorized by this note.

## Founder product requirement — responsive interactive intelligence by design

Founder identifies the responsiveness observed during PRIME's NVIDIA Nemotron 3.5 Lightning 30B-A3B fallback as a desired ARC interaction characteristic: fast, natural, continuous communication, not merely eventual completion of a background task. This is a provider-independent product requirement and input for future native ARC development, not a claim that this model has passed all engineering or customer-service gates. Preserve the distinction between observed responsiveness, independently verified useful results, and model-handover integrity.

Design interactive and execution workloads as separate, coordinated lanes over the same identity, task and bridge state. A qualified low-latency model should handle ordinary conversation and prompt acknowledgement; longer reasoning, tools or engineering may be delegated to eligible execution routes when authorized. Do not require every Owner message to await PRIME or a Git round trip. Give concise truthful progress on longer tasks and return the correlated result to the originating conversation. Preserve role/privacy, source freshness, budget limits, durable handover and fail-closed boundaries across model changes. Avoid unnecessary model calls, repetitive status messages and uncontrolled parallelism. Measure time to first meaningful response, useful final response, task success, p50/p95 latency, fallback recovery, context continuity, cost and error rates by workload; distinguish user-observed speed from measured service levels. Establish numeric targets from representative benchmarks before making guarantees. Prefer qualified responsive routes without sacrificing correctness or commercial eligibility. Founder preference recorded: after VIOLET delivery, qualify Nemotron primary / GPT-6.2 Codex fallback for PRIME; no immediate routing change and no customer entitlement inferred. No additional scope or spend authorized for the current VIOLET round.


## 2026-11-30 — verified VIOLET reliability inheritance checkpoint

Founder-directed Factory inheritance is recorded in [FACTORY reliability ledger](https://github.com/Javalin13/prime-vps-migration/blob/43987feccb5bab64a766141cb0f21d093498d5cb/FACTORY-RELIABILITY-INHERITANCE-2026-11-30.md). VIOLET source 5ae0fc99e8b86cc530f891941ebc491155887a87 supplies a pinned offline replay reservation implementation; five regression tests passed on VPS, 51-file inventory checked. Extract customer-neutral component and tests into existing compiler/runtime contract after VIOLET delivery; do not copy customer state or certify another ARC from this evidence. Require explicit private persistent state for production, deterministic fetch-before-consume, isolated authoritative checkouts, model-independent handover, actual remote publication and behavioral proof. Complete authenticated correlated result routing, durable pending/acknowledgement state, live isolated runtime and provider entitlement before activation. Nemotron Lightning-first preferred for eligible workloads; PRIME UI selection verified, fallback and commercial routes not qualified. No compiler change, deployment or new spend by this checkpoint.


## Founder direction — cognitive highway push signals (2026-12-03)

The Founder authorizes engineering of a lightweight event-driven tunnel over the existing GitHub bridges: CONSUME, SYNC and SOS. Replace routine manual wake calls, not existing bridge authority, independent code review or canonical execution discipline. GitHub remains the durable source of truth and cumulative intelligence reservoir; signals are wake notifications, never executable instructions or a second message store.

| Signal | Producer / condition | Recipient / action |
|---|---|---|
| CONSUME | Verified authorized active TO_PRIME change | PRIME's existing authenticated dispatcher consumes the pinned current mission |
| SYNC | Verified FROM_PRIME receipt | LUX independently reviews the correlated mission; a new CONSUME follows only a genuinely new actionable directive |
| SOS | Genuine actionable blocker or bridge failure | LUX FIRST for independent diagnosis and resolution; only AFTER LUX review, PRIME relays the concise reviewed SOS to the Founder if intervention is needed |

Founder clarification: SOS is not a simultaneous alert to the Founder. PRIME or an authorized ARC signals LUX first. LUX attempts resolution within existing authority, coordinates corrective action through PRIME and records the reviewed outcome. If Founder intervention remains necessary, LUX directs PRIME to send the concise SOS to the Founder on the existing verified Telegram route, with the decision/action needed. No routine AMBER noise, no raw technical reports, no Founder relay of bridge messages. If LUX is unreachable, keep SOS durably pending; a distinct bridge-delivery failure notice may be sent by PRIME only when necessary to restore the unavailable channel, explicitly stating that LUX review has not happened. Never represent it as a reviewed SOS.

Use minimal authenticated wake envelopes: signal type, repository/lane, exact commit and active directive blob or receipt ID/digest, incident ID if applicable, timestamp and correlation ID. Re-fetch authoritative Git state before execution. Ignore unrelated commits, history-only edits, duplicates, stale events and own-event loops. Coalesce newer pending work during single-flight execution without invalidating the pinned current mission. Keep credentials, leases, replay state and private payload outside shared Git. Authenticate webhook origin, restrict to approved repository/branch and actor authority, verify receipts, persist acknowledgment and deduplication. No shell evaluation of payloads, new privileges, automatic paid inference or unbounded recursive loops. Manual Consume/Sync remain recovery fallback.

Prefer existing VPS and existing dispatcher/bridge transport; reuse native supported wake mechanisms and avoid another architecture. A ChatGPT chat is not a verified inbound webhook listener. Direct automatic SYNC/SOS to LUX requires a supported event-triggered reviewer or future persistent LUX ARC runtime. Until that is available, retain pending signals and existing read-only monitoring/manual Sync; do not claim real-time receipt or independent review. An attempted connected automation event-source discovery returned NOT_FOUND; no inbound endpoint or live webhook is established. PRIME must propose a concrete source-backed candidate for authenticated signal delivery and existing runner integration, with actual deduplication, loop prevention, failure recovery and end-to-end wake evidence, for LUX review before activation. Do not interrupt VIOLET P0 recovery or introduce paid services. Inherit the validated common transport through Factory for future ARCs, without copying private data.

Status: Founder-approved engineering direction, not deployed.


## Founder direction — AutoWake communication supervisor (2026-12-10)

AutoWake is a mandatory communication-supervision functionality **within AutoBridge**, not a new ARC, mission controller, task queue, approval tier, transport or authority. It closes the existing CONSUME/SYNC/SOS handoff loop by detecting genuinely actionable events, correlating them with the recipient's authorized lane, delivering minimal authenticated wake signals through existing native ingress, and supervising acknowledgement, admission, completion receipt and subsequent review feedback. LUX reviews engineering outcomes, PRIME directs execution, COP selects relevant context, CAL/RAE qualify and reuse lessons, OMEGA observes; AutoWake supervises communication and delivery, not their decisions or permissions.

The 10 December experiment demonstrated scheduled LUX review and ledger publication without Founder intervention (0adc8aa2, 1d56a36), and a manually activated correctly correlated PRIME cycle. Review-to-directive feedback was published at 3b522364. Automatic recipient activation, native dispatch and autonomous round-trip completion remain unqualified. A published directive is not a delivered wake; delivery is not admission; admission is not execution; a receipt is not functional acceptance.

Operational contract:
- Use existing canonical bridge lanes, authenticated actor/recipient and native admission. CONSUME wakes PRIME/authorized ARC on a materially new actionable directive or distinct review-feedback handoff; SYNC wakes the authorized independent reviewer for a correlated receipt; SOS routes to LUX first under existing escalation rules. No impersonation, private data or expansion of authority.
- Correlate repository, lane, recipient, active directive digest, admitted mission/cycle and parent receipt/feedback reference. Ignore unrelated HEAD changes, history-only edits, duplicate events, own-event loops and superseded requests. Re-fetch authoritative state and preserve pinned active execution. Distinguish an actionable next step on a completed cycle from redundant repetition of the same mandate.
- Persist delivery/acknowledgement state and durable claims outside Git. One active native cycle per authorized lane; coalesce pending work while busy. Retry notification separately from execution, reconcile unknown effects and never erase live state or manufacture mission IDs to bypass deduplication.
- Prefer event-driven delivery; bounded polling/scheduled wakes are recovery fallback, not an always-running model loop. Founder suggests 15-minute reconciliation as a design input; qualify cadence against actual p50/p95 delivery and task durations, capacity, cost and platform scheduling limits. Current ChatGPT wakes are hourly, staggered, not a verified native event receiver. No new paid service. Manual Consume/Sync remains available.
- Track distinct states: feedback/directive published, wake pending/delivered, acknowledged, admitted, executing, receipt published, independently reviewed, next action or blocked. Never infer one state from another. Use existing OMEGA telemetry and Command Center/Maze projection under AutoBridge; show unknown/stale explicitly. Keep payloads and private state isolated.
- Implement by extending the existing R05 candidate 87532d6965211345d1bcc8f6ac781bb851fca902 and actual native dispatcher, not a competing scheduler/controller. R01/R03 qualify actual execution and context; R06 guards freshness; R07 learns from communication outcomes; R08 projects evidence; R09 packages only qualified compatible behavior through Factory. Reuse existing A–Z recovery and Reliable Excellence contracts. R02 remains P0. No new production approval gate or permission change.

Acceptance: under existing authority and review, demonstrate two consecutive real correlated cycles, starting with a scoped automatic read-only canary: authorized directive -> automatic native delivery and single admission -> actual tool outcome -> immutable receipt -> independent LUX review -> actionable feedback -> automatic next authorized admission. Demonstrate duplicate, stale, unauthorized, busy, lost delivery, restart and uncertain-effect cases; verify no extra effect, no Owner data, no incremental spend, manual fallback and bounded recovery. Record exact source/version, executed outputs, timestamps, independent readback and intervention counts. Do not equate fixture tests or GitHub publication with live delivery. Factory inherits qualified transport/adapter behavior, not Owner state or authority.

Status: Founder-approved functional requirement; live connection and end-to-end qualification pending. Existing production review applies.


## Founder direction — universal and ARC-local AutoBridge infrastructure (2026-12-10)

Founder clarifies that AutoBridge is a primordial shared communication capability for the RYZ3N ecosystem **and within each individual ARC**, not merely the PRIME–LUX review bridge. AutoWake is its internal communication supervisor. The immediate R05 LUX–PRIME feedback loop is the first qualification target, not the eventual limit of the infrastructure.

Use a common versioned communication contract with separate compatible, authorized lanes: ecosystem components and supervisory/review channels; ARC-to-PRIME bounded engineering consultation; ARC-local Brain-to-Brain context/reasoning; Brain-to-Agent bounded execution and return of actual outcomes; eligible local component events and recovery notifications. Each lane preserves its existing decision owner, identity, data scope, side-effect permissions, correlation and evidence return path. Extend the existing ARC Brain interconnect and Agent delegation contracts rather than invent a new hierarchy or route every interaction through PRIME. Ordinary synchronous local calls may remain local; use event-driven AutoWake only where a recipient genuinely needs activation or continuation. The shared protocol does not mean one centralized bus, global memory, mandatory model turn for every event, or universal access to all components.

The existing prohibition on routine ARC Brain traffic through the PRIME–LUX governance bridge remains fully in force. ARC-local routes are isolated by ARC/organization and authorized scope; cross-ARC/private Brain access is not granted. Shared lessons use the existing CAL/RAE/Factory promotion and review path. OMEGA observes authorized minimal evidence; COP selects relevant context; native runtime adapters preserve their own authority and lifecycle semantics. No self-granted permissions, identity impersonation, uncontrolled recursive loops, duplicate side effects, new spending or unreviewed deployment.

Qualify the current R05 native automatic feedback loop first. Under R07/R09, reuse the qualified transport contract in representative ARC-local request/result and bounded ARC-to-PRIME guidance flows, including isolation, wrong-scope rejection, duplicate/restart recovery, no unnecessary wake, and actual verified outcome. Factory versions and inherits only compatible qualified implementations. Status: Founder-directed architectural requirement; universal and ARC-local runtime connectivity is not yet demonstrated.
