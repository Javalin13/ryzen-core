# RYZ3N ARC Direct First-Contact Activation Standard

Status: **CANONICAL — Founder directive 2026-09-12**

Related canonical role standard: `ARC-ROLE-TAXONOMY-AND-ENTITLEMENT-LIMIT-MESSAGING-STANDARD.md`

## Current Founder clarification — 2026-12-02

For all new ARC deliveries and normal access, the Owner receives only the ordinary ARC channel link. Before delivery, the trusted provisioner must privately establish or pre-authorize the exact intended Owner transport identity using independently verified protected evidence. **Eligible** in the existing `armed_first_eligible_inbound_auto_bind` contract means specifically verified and authorized for that Owner slot, not merely the first non-Founder or first public sender. An armed slot, timestamp, display name, message text or public link alone is not proof of identity. Unknown or ambiguous senders fail closed. No separate activation/deep-link invitation, pairing code, screenshot, manual ID entry or enrollment ritual is required for ordinary delivery. Existing verified bindings and same-account access across devices remain intact. Exceptional account association or recovery is separate and must use existing trusted authorization; when no verified association exists, escalate the minimum necessary private verification rather than weakening admission. No secrets or transport identifiers in Git.

F5 delivery closes only after verified persisted Owner admission AND an actual delivered Owner-aware reply through the ordinary channel; a healthy process, metadata edit, or Founder-only conversation is insufficient. Verify unknown-sender denial and Founder exclusion. Preserve earlier records and lifecycle meaning; this clarification governs interpretation of every historical 'first eligible' and one-click reference below.

## 2026-12-02 — ordinary-link delivery and automatic PRIME closeout

**Universal dual activation confirmation — Founder decision, 2026-12-02.** Every ARC must automatically confirm its first successful real Owner interaction to BOTH PRIME (existing authenticated supervisory bridge, correlated durable non-private receipt and acknowledgement) and the Founder (the ARC's existing independently verified Founder conversation, brief operational confirmation). This is an activation/handover milestone, not forwarding or monitoring the Owner's private conversations. Report distinct stages: Owner admission verified, actual native reply or authorized welcome accepted by the channel, actual Owner-originated follow-up observed (if any), and both confirmation outcomes. A welcome accepted by Telegram is not proof the Owner has read it or that a two-way conversation works; report that distinction and send a single milestone update on first confirmed two-way conversation. No private message text, account details, personal identifiers, credentials or Owner task content in either confirmation. Use stable event correlation, independent delivery state per destination and durable deduplication/retry of the failed report only; never replay the Owner welcome/reply to retry a report. A failed supervisor or Founder notification must not prevent ordinary Owner conversation. If a reporting route is missing, record an explicit reporting blocker and leave Factory activation closeout pending, not falsely GREEN. Before handing over an ordinary link, verify both reporting routes are ready. No new channel or architecture, no broad privileges, no additional paid calls. These are source acceptance requirements until real native delivery and both confirmations are demonstrated.


Founder delivery experience: send one ordinary Telegram bot link; the intended Owner opens it and sends a normal message (or Telegram's native Start); the ARC immediately responds naturally and reports activation to PRIME automatically. No separate invitation, code, ID relay, screenshot, manual Founder terminal loop or customer-facing operational narration. Establish exact verified transport identity privately during provisioning using an authorized trusted association. If identity cannot be verified, resolve that prerequisite privately before handing over the link; never accept an arbitrary first public sender.

One idempotent provisioning transaction must verify actual operator authority, effective native gateway/configuration, protected live admission store, exact Owner binding or exact preauthorization, Founder exclusion, ready native conversation route, and authenticated PRIME reporting route BEFORE declaring the ordinary link ready to share. Use the existing service identity and narrowly scoped administrator operation; no general private-data access or broad permissions. Back up the real admission store, refuse conflicts and verify the actual gate, not a JSON registry or substitute /tmp database. On real first Owner contact, automatically process and deliver a natural reply, record durable non-identifying ingress/admission/reply-delivery evidence and send a correlated activation outcome to PRIME through the existing authenticated supervisory transport (durable acknowledgement/retry without replaying the conversation). PRIME updates the existing Factory/OMEGA lifecycle only from correlated evidence; transport acceptance is distinct from human receipt. If first reply fails, report a specific fault and preserve state; do not make a healthy process or synthetic test GREEN. Full production acceptance remains dependent on actual Owner-side confirmation, not mere status metadata. No extra architecture, paid provider or duplicate runtime. The shared helper is an offline source candidate; integrate it with actual authorized host provisioning and authenticated reporting before claiming automated delivery.

## 1. Purpose

ARCs must be directly usable by the intended Owner on the **first real contact**. The human onboarding flow must not depend on screenshots, pairing-code relays, candidate IDs, PIDs, manual chat-ID handling, or Founder copy-paste approval steps.

This standard applies to:

- future Factory-created ARCs;
- NARC / Narek Owner activation;
- VONDA / Laetitia Owner activation;
- Cargo / Maria Owner activation (business title may remain co-founder metadata);
- any later Owner first-contact activation unless a stronger role-specific identity method is explicitly required.

John / Jan is always the canonical `founder`. Every non-Founder human granted an ARC is canonically an `owner`. Business titles do not replace these authorization roles.

## 2. Canonical rule

When an Owner slot has been explicitly authorized and armed by the Founder / Factory, the **first eligible inbound sender** to that ARC is atomically bound to `owner` and can continue directly into the ARC's normal first-contact onboarding in the same interaction.

The client-facing flow is therefore:

```text
Founder / Factory authorizes Owner slot
        ↓
ARC activation state = ARMED
        ↓
intended Owner sends first real message
        ↓
runtime resolves actual sender internally
        ↓
first eligible sender is atomically bound as owner
        ↓
activation state closes immediately
        ↓
ARC responds as the Owner and starts onboarding
```

There is **no human-visible pre-ID step** between first contact and normal use.

## 3. Explicitly removed from the normal human workflow

The following are not valid normal onboarding requirements:

- screenshots for identity approval;
- pairing-code handoff to the Founder;
- candidate-key handoff;
- PID / pre-ID exchange;
- Telegram chat-ID or user-ID copy/paste;
- Founder manually choosing a pending candidate after the expected Owner has contacted the ARC;
- PRIME waiting for a screenshot before the ARC can function;
- client-facing narration of runtime identity/binding mechanics.

Runtime-private numeric identities may still exist internally because the transport requires them. They are **implementation details only** and must never become an onboarding task for the Owner or Founder.

### 3A. Hermes/default transport pairing precedence rule

A generic transport/runtime pairing middleware must **not** intercept an explicitly armed ARC Owner-activation flow before the ARC can perform its authorized atomic Owner claim.

For an ARC with an armed, unbound Owner slot:

```text
real inbound
→ Founder/already-bound-role exclusion
→ ARC armed-owner atomic claim gate
→ same-turn Owner onboarding
```

must take precedence over any generic Hermes/default unknown-user pairing prompt that would ask the human for a code or operator approval.

This does **not** authorize global disabling of access control. Unauthorized, unarmed or ambiguous users remain fail-closed. The requirement is only that the pre-authorized armed Owner path is handled by the ARC's own bounded atomic-claim contract before any human-visible generic pairing ritual.

**Hard release rule:** if an armed intended-Owner path emits a human-visible Hermes/default pairing prompt or pairing code, that ARC is RED for Owner first-contact regardless of source migration, unit-test or process-health status. Release remains blocked until the live ingress path is corrected and reverified.

## 4. Activation safety model

Direct activation does **not** mean that any random sender can permanently claim an ARC at any time.

An Owner may auto-bind only when all of the following are true:

1. the specific Owner slot was explicitly authorized in the ARC / Factory state;
2. a runtime-private activation record is currently `armed`;
3. the Owner slot is still unbound;
4. the sender is not the Founder identity or another already-bound role;
5. the inbound is a real transport-originated user message;
6. the runtime can resolve a single sender identity from its own isolated profile state;
7. an atomic claim can be completed without a race or conflicting claim.

On success, the runtime must:

- write the Owner binding in runtime-private state (0600 or equivalent);
- mark the activation record `consumed` / `closed` in the same bounded transition;
- continue immediately into the Owner's first-contact onboarding;
- preserve ARC-private namespaces and all Founder/Owner separation rules.

If the runtime cannot complete the claim unambiguously, it must fail closed **without exposing IDs and without asking the user for screenshots or pairing codes**. The Founder/PRIME may re-arm or repair the runtime, but the human-facing product must remain ID-free.

## 5. Race / ambiguity rule

The activation transition must be atomic.

- Exactly one eligible sender may consume an armed Owner slot.
- Multiple simultaneous claims must not create multiple bindings.
- A losing or ambiguous sender remains unbound and receives a neutral access-unavailable response.
- The runtime must never fall back to a mutable "latest candidate wins" model.

## 6. Founder exclusion

The canonical `founder` role is separate from `owner`.

The Founder identity that is already known to the ARC must be explicitly excluded from consuming an armed Owner slot. Founder testing therefore cannot accidentally become Owner binding.

Where Founder operational powers are needed, they are capabilities of the `founder` role; they are not a replacement role such as `founder_operator` or `founder_test` in the canonical model.

For a migrated ARC where Founder identity is known only from legacy pending state, the one-time migration may convert that known identity into a runtime-private exclusion record. The legacy pending record is then archived/deleted. No personal identifier is committed to Git.

## 7. Current ARC migration requirements

### NARC

- Remove the normal dependency on `pending_candidates/` + operator `bind-narc-owner.py` for first Owner activation.
- Keep the Founder identity excluded from the Owner claim.
- When Narek sends the first eligible inbound while the NARC Owner claim is armed, bind that sender atomically as `owner`, then continue directly into the French red/blue-pill first-contact flow.
- No screenshot, pairing code, candidate key, PID, chat-ID relay, or manual candidate approval.
- The live Telegram ingress path must not let generic Hermes pairing middleware pre-empt the armed NARC Owner claim. Any owner-facing pairing prompt/code on the armed Narek path is a hard RED release failure.

### VONDA

- Remove `laetitia_pending_candidate.json` + manual operator approval from the normal first-contact flow.
- Normalize Laetitia's canonical authorization role to `owner` rather than legacy `primary_user`.
- When Laetitia sends the first eligible inbound while the VONDA Owner claim is armed, atomically create/update the protected Owner binding and continue directly into VONDA onboarding.
- Founder identity remains excluded.
- Generic transport pairing must not pre-empt the armed VONDA Owner claim.

### Cargo

- John / Jan's existing Cargo identity binding must be preserved but its canonical role must be `founder`, never `owner`.
- Maria's canonical ARC role is `owner`; her Cargo Connect business title may remain co-founder metadata.
- Remove per-candidate manual approval from Maria's first-contact activation.
- When Maria's Owner slot is explicitly armed and unbound, the first eligible non-Founder inbound atomically binds `owner` and becomes functional immediately.
- Do not use a permanently open claim window.
- Generic transport pairing must not pre-empt the armed Cargo Owner claim.

## 8. Factory inheritance

Every newly created ARC must inherit a first-contact activation contract at birth.

Required Factory truth:

```yaml
roles:
  founder: founder
  non_founder_arc_user: owner
  business_titles_are_metadata: true

first_contact_activation:
  mode: armed_first_eligible_inbound_auto_bind
  target_role: owner
  manual_pairing_code_required: false
  screenshot_required: false
  candidate_id_handoff_required: false
  pid_or_pre_id_required: false
  runtime_private_identity_allowed: true
  atomic_claim_required: true
  founder_excluded: true
  close_after_successful_claim: true
  generic_pairing_middleware_may_preempt_armed_owner_claim: false
  owner_facing_pairing_prompt_is_release_failure: true
  ambiguity_policy: fail_closed_without_id_handoff
```

The Factory must create the Owner-specific activation state and the ARC must be runtime-ready **before** the intended Owner is invited to contact it.

## 9. PRIME / OMEGA responsibility

PRIME and OMEGA oversee the health of activation but are not normal manual pairing clerks.

They may:

- arm an explicitly authorized Owner slot;
- verify runtime readiness;
- repair activation-state drift;
- verify ingress ordering between generic runtime access control and ARC Owner-claim logic;
- verify the resulting binding and lifecycle evidence;
- escalate ambiguity or runtime faults.

They must not require the Founder to shuttle screenshots, pairing codes, candidate IDs, PIDs, chat IDs, or user IDs between the Owner and the runtime.

## 10. Privacy / Git rule

No transport identifier, pairing secret, activation token, candidate ID, chat ID, user ID, or Owner-private identity record belongs in Git.

Git stores only the **policy, schema, code and non-identifying lifecycle evidence**. Runtime-private identity and activation state remain outside source control.

Pairing codes observed during incidents are ephemeral/sensitive evidence and must not be copied into Git reports; record only that a human-visible pairing prompt/code occurred and when, without the code itself.

## 11. Maturity and commercial effect

Direct first-contact activation is infrastructure ergonomics only.

It does not:

- promote ARC maturity or aura;
- bypass commercial entitlement;
- bypass child/minor safety gates;
- grant cross-ARC access;
- grant billing authority;
- alter Owner-private namespace protections.

## 12. Acceptance test

An ARC passes this standard when a pre-authorized intended Owner can:

1. receive the ARC contact/link;
2. send one real first message;
3. be internally bound as `owner` without any screenshot/code/PID exchange;
4. receive the correct Owner-aware onboarding response immediately;
5. continue normal work on the next turn;
6. remain isolated from Founder and other ARC-private namespaces;
7. never see a generic Hermes/default pairing prompt or pairing code on the armed Owner activation path.

John / Jan must continue to resolve as `founder` throughout this process.

That is the required product experience for current and future ARCs.
