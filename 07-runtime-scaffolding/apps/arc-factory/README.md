# apps/arc-factory/ — PLANNED / NOT YET OPERATIONAL

```yaml
---
type: scaffolding
status: PLANNED-NOT-YET-OPERATIONAL
created: 2026-06-15
updated: 2026-09-11
implements_concept: ARC Factory (native RYZ3N capability that generates/provisions ARCs)
classification: approved-architecture + active-productization-target
amendable: true-additively
current_execution_mode: manual-evidence-producing-replication-via-PRIME
---
```

## Current status

The native RYZ3N **ARC Factory is not yet an operational runtime capability**.

That statement must now be read together with the September current-reality overlay:

- PRIME currently prototypes bounded ARC provisioning/stewardship;
- VONDA is ARC #1 and the reference proving node;
- the Golden ARC Blueprint v1.1 is the current reusable engineering contract;
- Cargo ARC is ARC #2 and is being instantiated manually/boundedly from that contract;
- the purpose of the first replications is to discover exactly what is repeatable, configurable and safety-critical before automating the Factory.

Historical June text that said no ARC runtime implementation should begin immediately was correct for that phase. It does not mean RYZ3N has abandoned the Factory or that current PRIME-mediated ARC prototypes are architectural forks.

## Target responsibility

The ARC Factory should eventually turn an **authorized ARC creation request + configuration package** into a validated isolated ARC instance without bespoke architectural reconstruction.

Target flow:

```text
authorized ARC request
  → creation/governance validation
  → unique arc_id + instance configuration
  → isolated runtime/profile/workspace/secrets
  → identity + approved-user/channel binding
  → permissions + memory/task/Brain namespaces
  → model-capacity-pool assignment
  → telemetry + health + recovery/checkpoint
  → steward/registry registration
  → isolation + functional validation
  → truthful V1 activation/evidence
```

The mature Factory should implement the principle:

> **Build once, instantiate many. Customize by configuration, not architectural fork.**

## What the Factory must NOT do

The Factory must never:

- create a new PRIME per ARC;
- copy another ARC's private memory, credentials, client payload or maturity evidence;
- prebuild an exhaustive specialist Brain catalogue without necessity evidence;
- auto-bind the first unknown user as Owner/primary user;
- grant cross-ARC authority merely because the same Founder/PRIME operates the provisioning layer;
- hard-code customer/company-specific governance into universal RYZ3N logic;
- claim an aura/maturity that the new ARC has not earned;
- provision empty customer ARCs merely to satisfy a commercial cohort count.

## Input contract — current candidate

Cargo ARC #2 is helping validate the minimum Factory input/config contract. Current candidate fields include:

- `arc_id`;
- display identity/domain/purpose;
- Owner and authorized-user roles;
- channel bindings;
- workspace/state namespace;
- secrets boundary;
- permission/escalation policy;
- language/tone where relevant;
- runtime/service identity;
- model route and `model_capacity_pool`;
- telemetry/health/recovery policy;
- commercial/service tier where applicable;
- source repository / evidence pointers;
- migration/export/reassignment contract;
- initial maturity target (normally truthful V1 Foundation) without pre-awarding evidence.

This remains a **candidate contract until ARC #2+ evidence proves it**.

## Creation / necessity doctrine

Creating a separate ARC still requires a genuine reason under current RYZ3N doctrine: real domain/Owner need, strategic opportunity, durable specialization or another valid creation trigger. A new project or feature does not automatically deserve its own ARC.

Within an ARC, specialist Brains follow a separate necessity/evidence lifecycle and are not pre-populated merely because the Factory can create the ARC shell.

## Relationship to PRIME

Current phase:

```text
Founder authorization
  → PRIME bounded provisioning/operator role
  → ARC instance
  → evidence/lessons
  → RYZ3N productization
```

Target mature phase:

```text
Founder / authorized RYZ3N governance
  → RYZ3N ARC Factory + native orchestration
  → ARC instance

PRIME = supervisor / auditor / mentor / high-trust execution steward
```

The transition should change who provisions/orchestrates the ARC, not the ARC's identity, privacy or lifecycle contract.

## Evidence-driven automation path

The durable active backlog is:

`12-arc-productization/PROVISIONING-BACKLOG.md`

Current rule:

> **Do not automate speculation. Automate what repeats or what is safety-critical.**

Cargo ARC is intentionally being built manually enough to measure:

- provisioning steps and time;
- what parameters are truly instance-specific;
- which isolation/security checks repeat;
- identity/binding friction;
- capacity-pool selection;
- telemetry/recovery setup;
- Founder/operator intervention;
- what should become one idempotent Factory action.

After repeated evidence, these steps should move from manual PRIME-mediated execution into native RYZ3N Factory capability.

## Expected future implementation shape

Exact implementation language/files remain an implementation decision, but mature capability should cover equivalents of:

- create/provision ARC;
- validate creation request/config;
- instantiate standard isolated runtime surfaces;
- register ARC and model-capacity attribution;
- run required isolation/health/functional gates;
- checkpoint/version deployed ARC;
- support idempotent update/rollback/migration;
- output durable evidence and truthful current state.

The old June illustrative names such as `factory.py`, `topology.py` and `constitution.py` are historical scaffolding ideas, not mandatory file names.

## Success condition

The ARC Factory becomes credible when a new real authorized ARC can be created with materially less Founder/operator work than earlier ARCs while preserving:

- identity isolation;
- privacy and secrets boundaries;
- correct user binding/access;
- evidence-derived maturity/aura;
- independent health/recovery;
- capacity attribution;
- channel independence;
- migration/exportability;
- canonical RYZ3N alignment.

ARC #10 should require materially less Founder attention than ARC #1 without degrading reliability or user value.

## Current references

- `CURRENT-REALITY-2026-09.md`
- `12-arc-productization/PROVISIONING-BACKLOG.md`
- `12-arc-productization/PRIME-RYZ3N-ARC-PROTOTYPE-DOCTRINE.md`
- `12-arc-productization/ARC-SELF-PROVISIONING-BRAIN-LIFECYCLE.md`
- `Javalin13/VONDA-Corporation/arc/GOLDEN-ARC-BLUEPRINT.md` v1.1
- `Javalin13/CargoConnect` Cargo ARC creation/evidence surfaces


## 2026-11-29 — Factory v1.5 source compiler candidate

Run from RYZ3N Core with Python 3, Node and installed requirements:

```sh
python -m pip install -r 07-runtime-scaffolding/apps/arc-factory/requirements.txt
python 07-runtime-scaffolding/apps/arc-factory/factory.py path/to/authorized-request.json /path/to/new-output
```

The output is deterministic, validated against the canonical v1.5 schema and legacy package validator, includes integrity hashes, and refuses existing destinations. The compiler is customer-neutral and offline. A request's authorization/visibility fields are declarations, not external proof. No live service, registration, provider or bot is created. Runtime adapter, verified provisioning and live tests remain to be implemented. Use a private working copy for actual customer configuration; never add customer data to this public repository.


## 2026-11-30 — verified VIOLET reliability inheritance checkpoint

Founder-directed Factory inheritance is recorded in [FACTORY reliability ledger](https://github.com/Javalin13/prime-vps-migration/blob/43987feccb5bab64a766141cb0f21d093498d5cb/FACTORY-RELIABILITY-INHERITANCE-2026-11-30.md). VIOLET source 5ae0fc99e8b86cc530f891941ebc491155887a87 supplies a pinned offline replay reservation implementation; five regression tests passed on VPS, 51-file inventory checked. Extract customer-neutral component and tests into existing compiler/runtime contract after VIOLET delivery; do not copy customer state or certify another ARC from this evidence. Require explicit private persistent state for production, deterministic fetch-before-consume, isolated authoritative checkouts, model-independent handover, actual remote publication and behavioral proof. Complete authenticated correlated result routing, durable pending/acknowledgement state, live isolated runtime and provider entitlement before activation. Nemotron Lightning-first preferred for eligible workloads; PRIME UI selection verified, fallback and commercial routes not qualified. No compiler change, deployment or new spend by this checkpoint.

## 2026-11-30 — Founder rapid production mandate
[ARC Factory rapid activation standard](../../../12-arc-productization/ARC-FACTORY-RAPID-ACTIVATION-STANDARD.md) is the active target: create the real ARC with its live PRIME bridge in 5–10 minutes under prepared prerequisites, then monitor and improve. No bespoke per-instance prototype or repeated Founder test loops. Use the current compiler as the source stage and extend it with one idempotent authorized runtime/bridge provisioning action. VIOLET source and construction evidence are pinned in the standard; neither the offline compiler nor VIOLET-specific bridge candidate proves this target achieved. Preserve previous records as history.

## 2026-12-01 — Factory-ready runtime component inheritance
The [runtime component inventory](runtime-components.json) now records pinned source and separate verification states for native runtime/ingress, authenticated supervisory transport, native tool registration, distinct Founder/Owner lanes, one-click Owner handoff, session policy upgrades, continuity, recovery and missing integration capabilities. The offline compiler now packages that inventory and the generic [session policy helper](runtime/components/session_policy.py) in each generated ARC source package, covered by its integrity manifest. The helper allows a new session only after the exact native Hermes pre-query toolset mismatch; it never retries an ambiguous executed request or deletes history. Regression coverage added; execution of the shared suite and live generic provisioner integration still pending. Historical instance scripts are references, not cross-instance installers. No private state or identifiers copied. Actual model dispatch, durable recall, broader PRIME work and MCP integration remain explicit acceptance gates. Next work: integrate validated generic components into one idempotent live activation transaction, measure on LUX creation and reuse on NARC reactivation.

## 2026-12-01 — Collective recursive Brain MCP capability
Every generated ARC source package now includes the generic runtime/components/mcp_connection.py configuration preparation helper. It creates a disabled, explicit-tool-allowlisted native Hermes remote OAuth MCP entry using a reviewed catalog input; no network, credentials, consent, runtime installation or account binding occurs in the helper. This is a source candidate supporting the existing collective recursive Brain lifecycle, not a new Brain or standalone architecture. The live integration must qualify Hermes manage_connections, catalog review, egress and tool isolation, Owner-only OAuth and approvals, native tool refresh and execution, and revocation, without copying accounts across ARCs. Reference pinned Hermes a428f5344f777ccafe389c79d5b09384abef1437. VIOLET's current runtime explicitly suppresses connections/no_mcp, so no live MCP activation is implied. See ../../../12-arc-productization/ARC-SELF-PROVISIONING-BRAIN-LIFECYCLE.md.

## 2026-12-03 — mandatory experience capability continuation

Every generated ARC includes the JARVIS, Obsidian and gamified ecosystem contracts in `runtime/ARC-EXPERIENCE-CAPABILITIES.md` and `experience_capabilities` in its profile. Recover prior prototypes; consolidate rather than fork. Source inheritance is not runtime completion. The release check asserts the three requirements and unverified status. Actual behavioral qualification and migration remain required.

## CAL behavioral recall — source candidate, Game 015

The existing Factory compiler now packages the shared, pinned CAL behavioral lesson, read-only resolver and contextualization skill into each generated ARC source candidate. The single generalized catalog contains no Owner state and provides no authority. The catalog is content-pinned in the reviewed resolver: new revisions require explicit source review and a new content pin, not runtime modification.

Run from the canonical checkout:

```bash
python3 -B 07-runtime-scaffolding/apps/arc-factory/runtime/cal-recall.py --event execution_failure --role prime
python3 -B -m unittest discover -s 07-runtime-scaffolding/apps/arc-factory -p 'test_cal_behavior.py'
python3 -B 07-runtime-scaffolding/apps/arc-factory/release_check.py
```

In a generated ARC source root, the equivalent is `python3 -B runtime/cal-recall.py --event execution_failure --role arc`. Select the observed event and relevant role; ordinary tasks have an explicit no-match response. Invalid or missing catalogs fail visibly. The source manifest covers the resolver, catalog, CLI and skill. The tests exercise role/event recall, changed/unreviewed content refusal, ordinary tasks, two separately generated ARC packages, repeat recall in fresh processes and missing/damaged catalogs. These are offline retrieval and inheritance tests, not LLM steering or real-world outcome evidence. The existing mutable CAL tracker is now a repaired companion source candidate, not another store. The read-only component still never imports or reads private state. Tracker source is packaged, not its state. Native skill loading and live per-instance persistence remain to be independently qualified.

Next: review and pin the candidate, establish approved native contextualization loading for a representative ARC/PRIME profile, then observe an actual related authorized task and independent recall/use after interruption. Collect evidence of changed behavior, not just output from the recall CLI. No production service, permissions, model route, AutoWake or live CAL store is changed.


## CAL local persistence candidate — Game 015

The original tracker is repaired in place. No directory permission changes occur on import or mutation. Root calls require an explicit authorized absolute state file; ordinary account defaults preserve the prior user-local path. Existing list and writer-envelope data are supported without losing original IDs, timestamps or review metadata. State is read from disk under a writer lock, atomically replaced and fsynced; corrupt/unavailable/private-boundary failures are reported without resetting evidence. Local additions stay pending and cannot self-promote into Factory. Existing reviewed records cannot be rewritten locally. The `find` command performs bounded lexical recall, not semantic or causal verification. Source package generation includes the tracker only, never existing state.

Use the actual authorized instance account and its explicitly verified private state path outside the source checkout. Do not select or migrate production paths automatically; first inventory and back up existing state with authorized operator review. CLI examples use non-sensitive fixture labels only; for sensitive local material use a reviewed in-process API inside the authorized profile and never send private details through shared Git, shell arguments or public logs. The caller must enforce instance identity and approved state location. The tracker itself is not a new authorization layer. No simultaneous legacy writer during migration.

Offline regressions exercise envelope/legacy reload, persistence across subprocesses, concurrent writes, corrupt state, permissions and link refusal, unconfirmed disk failures, immutable identity and non-promotion, export refusal, textual-correlation reporting, generated package tracking and targeted recall. Live storage and autonomous use remain UNPROVEN.
