#!/usr/bin/env python3
"""RYZ3N Factory v1.5: offline source generation, never live provisioning."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[3]
STD = ROOT / "12-arc-productization"
def load(p):
    return json.loads(p.read_text(encoding="utf-8"))
def dump(v):
    return json.dumps(v, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
def render(v, fields):
    if isinstance(v, dict):
        return {k:render(x,fields) for k,x in v.items()}
    if isinstance(v, list):
        return [render(x,fields) for x in v]
    if isinstance(v,str):
        match=re.fullmatch(r"\{\{([a-z_]+)\}\}",v)
        if match:
            return fields[match[1]]
        return re.sub(r"\{\{([a-z_]+)\}\}",lambda m:str(fields[m[1]]),v)
    return v

# Package reusable runtime definitions only, not historical privileged installers.
RUNTIME_SYMBOLS = {
    "cal_behavior.py": {"validate_catalog","load_catalog","recall_behavior","main"},
    "session_policy.py": {"requires_new_session","request_prompt_refresh"},
    "channel_identity.py": {"identity","ChannelIdentity","bind_verified_native_owner"},
    "mcp_connection.py": {"prepare_remote_entry","enable_native_hosted"},
    "message_receipt.py": {"receipt_language","acknowledge","typing_progress"},
    "voice_intake.py": {"worker_env","allowed","transcribe_bytes","transcribe_extracted_audio","transcribe"},
    "video_intake.py": {"media","external_url","has_video","download_external","_duration","fragments","allowed",
                        "payload","audio_track","separate_tracks","infer","analyze"},
    "replay_store.py": {"ReplayStore"},
    "supervisory_protocol.py": {"validate_details","canonical","digest","SupervisoryEndpoint","ActivationReports","validate_activation_details","activation_confirmation","send_activation_report","accept_activation_report"},
}

def runtime_source(path):
    import ast
    source=path.read_text(encoding="utf-8")
    tree=ast.parse(source)
    lines=source.splitlines(keepends=True)
    names=set()
    parts=[]
    for node in tree.body:
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            if node.name not in RUNTIME_SYMBOLS[path.name]:
                continue
            names.add(node.name)
        elif not isinstance(node,(ast.Import,ast.ImportFrom,ast.Assign,ast.AnnAssign,ast.Expr)):
            continue
        elif isinstance(node,ast.Expr) and not (isinstance(node.value,ast.Constant) and isinstance(node.value.value,str)):
            raise ValueError("unexpected top-level runtime effect: "+path.name)
        start=min([node.lineno]+[d.lineno for d in getattr(node,"decorator_list",[])])
        part="".join(lines[start-1:node.end_lineno])
        if path.name=="voice_intake.py" and part.startswith("STT ="):
            part='STT = Path(os.environ["RYZ3N_LOCAL_STT_ROOT"]) if os.environ.get("RYZ3N_LOCAL_STT_ROOT") else Path("/nonexistent")\n'
        parts.append(part.rstrip()+"\n")
    if names!=RUNTIME_SYMBOLS[path.name]:
        raise ValueError("runtime symbol inventory differs: "+path.name)
    result="\n".join(parts)
    compile(result,str(path),"exec")
    return result

def build(req):
    Draft202012Validator(load(STD/"ARC-FACTORY-CREATION-REQUEST-SCHEMA.json")).validate(req)
    ident=req.get("requested_arc_id")
    repo=req.get("repository",{}).get("existing_repository")
    if not ident or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}",ident):
        raise ValueError("explicit stable arc_id required")
    if not repo or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo) or any(x in (".","..") for x in repo.split("/")):
        raise ValueError("explicit existing source repository required")
    if req["repository_class"]=="customer_standalone_domain" and req["repository"].get("visibility")!="private":
        raise ValueError("customer source must be declared private; verify externally")
    if req["owner"]["binding_state"]!="pending_first_contact" or any(req.get("side_effect_policy",{}).values()):
        raise ValueError("new source cannot inherit binding or authorize external effects")
    label=req["display_name"]
    owner=req["owner"]
    tier=req["commercial"]["tier"]
    lang=req["language"]
    for s in [label,owner["display_name"],owner["entity_class"],tier,lang["primary"],*lang.get("secondary",[])]:
        if not re.fullmatch(r"[\w .'-]{1,80}",s):
            raise ValueError("use short non-sensitive labels")
    upper=ident.upper().replace("-","_")
    fields=dict(arc_id=ident,arc_id_upper=upper,display_name=label,repository_class=req["repository_class"],authoritative_repository=repo,repository_creation_mode="preexisting_designated",candidate_hostname=None,candidate_hostname_verification="not_applicable",owner_entity_class=owner["entity_class"],owner_display_name=owner["display_name"],primary_language=lang["primary"],commercial_tier=tier)
    m=render(load(STD/"factory-template/FACTORY-BIRTH-MANIFEST.template.json"),fields)
    m["language"]=lang
    Draft202012Validator(load(STD/"ARC-FACTORY-BIRTH-MANIFEST-SCHEMA.json")).validate(m)
    docs={
      "FACTORY-BIRTH-MANIFEST.json":m,
      upper+"_INSTANCE.json":{"arc_id":ident,"display_name":label,"repository_boundary":{"authoritative_repository":repo},"status":"source_candidate","runtime":"not_provisioned","owner_binding":"pending","maturity":{"verified":False,"earned_aura":None}},
      "README.md":f"# {label} ARC\n\nFactory v1.5 source candidate. Owner-general mission; no runtime or earned maturity.\n",
      "REPOSITORY-SOURCE-BOUNDARY.md":f"# Source boundary\n\nDeclared repository: {repo}/arc/. Verify ownership and visibility externally.\n",
      "HERMETIC-SEAL.md":"# Hermetic seal — UNPROVEN\n\nIsolate runtime, credentials, workspace, memory, gateway and restart. Enforce roles before memory or tools; unknown fail closed. No cross-ARC data.\n",
      "access-policy.json":{"arc_id":ident,"default_policy":"deny_unknown_fail_closed","roles":{"founder":{"owner_private_access":False},"owner":{"scope":"own_authorized_domain"}},"cross_arc_private_state_access":False,"repository_autonomy":"not_granted","secrets_in_git_allowed":False},
      "BRAINS/README.md":"# Brains\n\nNone instantiated; grow from authorized needs.\n",
      "governance/COMMERCIAL-ENTITLEMENT.md":f"# Commercial entitlement\n\nDeclared tier: {tier}. Verify agreement externally. No autonomous billing, paid fallback or credit purchase.\n",
      "visual/ARC-VISUAL-IDENTITY.md":"# Visual identity\n\nForm unselected. No earned aura.\n",
      "visual/visual-identity.json":{"arc_id":ident,"founder_owner_approved":False,"current_asset_status":"unselected","maturity_aura":{"earned":False}},
      "onboarding/FIRST-CONTACT.md":"# First contact\n\nPrivately establish or pre-authorize the exact intended Owner transport identity before delivering the ordinary ARC bot link. No separate activation link, pairing or enrollment ritual for ordinary delivery. An armed slot is not identity proof; never bind the first public sender. Close delivery only after persisted verified Owner admission and an actual Owner-aware reply. Unknown identities fail closed; exceptional secure association is separate from normal use. Keep Founder and Owner access distinct. No generic pairing prompt, ID/code relay or screenshots. Before link handover verify actual live admission and scoped operator authority. On first Owner contact deliver a natural reply and automatically report correlated non-private activation evidence to PRIME using the existing authenticated bridge and to the verified Founder conversation. Distinguish channel acceptance from real Owner follow-up; confirm the first verified two-way interaction once. Retry only failed reports without duplicating Owner messages. Reporting failures leave closeout pending but do not block Owner conversation. Follow OWNER-DISCOVERY-AND-DESIRE.md from the first Owner conversation.\n",
      "onboarding/OWNER-DISCOVERY-AND-DESIRE.md":(STD/"factory-template/OWNER-DISCOVERY-AND-DESIRE.template.md").read_text(encoding="utf-8"),
      "runtime/ARC-ECOSYSTEM-BRIEFING.md":(STD/"factory-template/ARC-ECOSYSTEM-BRIEFING.template.md").read_text(encoding="utf-8"),
      "runtime/README.md":"# Runtime\n\nReuse verified shared Hermes adapter: identity, task store, onboarding, capacity telemetry, authenticated bridge, independent gateway. Load onboarding/OWNER-DISCOVERY-AND-DESIRE.md into the effective Owner runtime prompt. Adapter implementation and live tests are separate gates.\n",
      "runtime/profile-spec.json":{"arc_id":ident,"profile":ident,"model_route":"unassigned","gateway":"not_provisioned","required_components":["identity","task_store","onboarding","capacity_telemetry","bridge_consume"],"deployment_allowed":False},
      "bridge/STATE.json":{"arc_id":ident,"authoritative_repository":repo,"bridge_mode":"prime_primary_pre_activation","runtime":"not_provisioned"},
      "bridge/ROUTING.json":{"arc_id":ident,"master":"Javalin13/ryzen-core/TO_PRIME.md","to_arc":f"arc/bridge/TO_{upper}.md","from_arc":f"arc/bridge/FROM_{upper}.md","mode":"prime_primary_pre_activation","future_mode":"arc_primary_operational"},
      "bridge/BRIDGE-ROUTING.md":"# Bridge\n\nAuthenticate control intent; fetch current source; refuse divergence; consume once; return bounded evidence. PRIME supervises.\n",
      f"bridge/TO_{upper}.md":"# Directive\n\nPending verified registration and live provisioning.\n",
      f"bridge/FROM_{upper}.md":"# Receipt\n\nNo live evidence.\n",
      "evidence/README.md":"# Evidence\n\nF0/F1 authority and source; F2 schema/integrity; F3 OMEGA/FACTORY/PRIME; F4 isolated gateway and recovery; F5 real Owner binding; F6 task evidence. Missing evidence UNPROVEN.\n"
    }
    component_root=Path(__file__).resolve().parent
    inventory=load(component_root/"runtime-components.json")
    docs["runtime/runtime-components.json"]=inventory
    docs["runtime/components/__init__.py"]='"""Shared ARC runtime candidates; no provisioning on import."""\n'
    for name in sorted(RUNTIME_SYMBOLS):
        docs["runtime/components/"+name]=runtime_source(component_root/"runtime/components"/name)
    # Immutable shared CAL lesson, not another runtime knowledge store or live adoption.
    from runtime.components.cal_behavior import load_catalog
    catalog=load_catalog(component_root/"runtime/cal-behavior.json")
    docs["runtime/cal-behavior.json"]=catalog
    recall_cli=(component_root/"runtime/cal-recall.py").read_text(encoding="utf-8")
    compile(recall_cli,"cal-recall.py","exec")
    docs["runtime/cal-recall.py"]=recall_cli
    # Same existing tracker source; generated packages never contain its state.
    tracker_source=(component_root/"cal_tracker.py").read_text(encoding="utf-8")
    compile(tracker_source,"cal-tracker.py","exec")
    docs["runtime/cal-tracker.py"]=tracker_source
    docs["runtime/skills/ryz3n-contextualization/SKILL.md"]=(component_root/"skills/ryz3n-contextualization/SKILL.md").read_text(encoding="utf-8")
    profile=docs["runtime/profile-spec.json"]
    profile["cal_behavior"]={"catalog":"runtime/cal-behavior.json",
        "recall_command":"runtime/cal-recall.py","lesson_id":catalog["lesson_id"],
        "lesson_version":catalog["lesson_version"],"scope":catalog["scope"],
        "skill":"runtime/skills/ryz3n-contextualization/SKILL.md",
        "local_tracker":"runtime/cal-tracker.py",
        "local_state":"authorized_instance_private_path_only",
        "local_persistence_live_verified":False,
        "native_hook_verified":False,"live_adoption_verified":False,
        "authority_granted":False}
    docs["runtime/README.md"] += "\nFor a relevant observed event, run python3 -B runtime/cal-recall.py --event execution_failure --role arc from the ARC source root (select the actual event and role). Use the scoped action/evidence in the existing authorized workflow; report missing recall, do not claim adoption. The packaged native contextualization skill is a source candidate; install/load and verify it only through the existing native review route. This is not a new task gate or separate private memory store.\n"
    docs["runtime/README.md"] += "\nThe same CAL tracker is available as runtime/cal-tracker.py. Use only a verified instance-specific private state file outside the source tree (explicit --state). Record observed outcomes locally, find relevant lessons and retrieve by ID after restart; local new entries are pending and cannot self-promote. Never pass private contents to Factory or shared Git. Native execution and instance storage must be independently qualified.\n"
    profile["required_components"] += [c["id"] for c in inventory["components"] if c.get("default_install",True) and c["id"]!="lux_sync"]
    profile["required_components"]=list(dict.fromkeys(profile["required_components"]))
    profile["model_route"]="capability_aware_free_only"
    profile["prime_routing_authority"]="Javalin13/prime-vps-migration/RUNTIME-MODEL-ROUTING.yaml"
    profile["operational_acceptance"]={
        "mandatory_before_link_handover":["authorized_scoped_operator_execution","prime_scoped_host_operation_verified","privileged_change_approval_enforcement_verified","effective_native_admission_store_verified","verified_owner_identity","persisted_owner_binding_or_exact_preauthorization","native_gateway_ready","authenticated_prime_reporting_ready","verified_founder_reporting_ready"],
        "first_owner_contact":{"ordinary_link":True,"natural_reply_required":True,"report_to_prime_automatically":True,"report_to_founder_automatically":True,"independent_reporting_outcomes_required":True,"reporting_failure_does_not_block_owner_chat":True,"first_confirmed_two_way_milestone_required":True,"correlated_durable_nonprivate_receipt":True,"retry_report_without_replaying_conversation":True,"human_receipt_separate_from_transport_acceptance":True,"signed_activation_event_required":True,"ambiguous_founder_send_requires_reconciliation":True},
        "mandatory_before_owner_delivery":["verified_owner_identity","direct_native_channel_access","persisted_owner_binding","actual_owner_reply_delivered","correlated_prime_activation_receipt","founder_activation_confirmation","actual_owner_followup_observed","isolated_roles_and_state","native_conversation","durable_session","authenticated_prime_bridge","recovery"],
        "on_demand_capabilities":["local_voice","video_vision","hosted_connectors","reviewed_mcp","additional_channel_association"],
        "on_demand_failure_does_not_block_chat":True,
        "unknown_billing_blocks_affected_external_call":True,
        "activation_evidence_required":True
    }
    profile["ecosystem_briefing"]={"path":"runtime/ARC-ECOSYSTEM-BRIEFING.md","required_in_effective_runtime_context":True,"roles":["owner","founder"],"runtime_load_verified":False,"cross_arc_private_state_access":False,"specialist_exchange":"existing_bounded_interconnect_and_prime_brain_steward","live_cross_arc_exchange_verified":False}
    profile["ecosystem_briefing"]["update_policy"]={"native_refresh":"sessions refresh-prompts","after_validated_content_change":True,"retain_conversation_history":True,"no_gateway_restart_required":True,"next_turn_verification_required":True,"runtime_refresh_integration_verified":False}
    docs["runtime/README.md"] += "\nAfter an authorized briefing update, verify exact installed bytes and request native profile-local prompt refresh via components/session_policy.py under the existing service identity. Use separately authorized role profiles; retain history, do not restart or clear sessions. A scheduled refresh is not proof of next-turn alignment. No-op when content has not changed.\n"
    docs["runtime/README.md"] += "\nLoad ARC-ECOSYSTEM-BRIEFING.md additively into each effective ARC role context before release; preserve persona and role isolation. Verify effective loading and do not claim unbuilt cross-ARC tools.\n"
    docs["runtime/ARC-EXPERIENCE-CAPABILITIES.md"]=(STD/"factory-template/ARC-EXPERIENCE-CAPABILITIES.template.md").read_text(encoding="utf-8")
    profile["experience_capabilities"]={
        "mandatory_build":["jarvis","obsidian","gamified_ecosystem"],
        "commercial_separation":{"complete_foundation_for_all_tiers":True,"build_conditioned_on_package":False,"entitlement_separate_from_readiness_and_authorization":True,"future_entitlements_policy_based":True,"preserve_identity_memory_on_upgrade":True,"pricing_and_unlock_model":"deferred_founder_decision_after_integrated_acceptance_and_economics","options_under_review":["package_feature_access","full_suite_access","credit_based_unlocks","hybrid"],"new_billing_or_credit_system_authorized":False,"automatic_purchase_or_paid_fallback":False},
        "inherited_by_every_arc":True,"organization_tenant_scoped":True,
        "reuse_existing_architecture":True,"separate_agent_or_truth_store":False,
        "owner_experience":{"identity":"arc","speaker":"arc","delivery":"arc","capabilities_internal":True,"same_principal_and_continuity":True,"separate_capability_persona":False,"mandatory_external_interface":False,"manual_owner_routing_required":False,"truthful_processing_disclosure":True,"live_verified":False},
        "automatic_legacy_install":False,"owner_private_state_shared_by_default":False,
        "new_metered_spend_allowed":False,"gamification_grants_authority":False,
        "contract_path":"runtime/ARC-EXPERIENCE-CAPABILITIES.md",
        "jarvis":{"state":"source_contract_live_integration_pending","owner_opt_in_schedule":True,"scoped_approval":True,"local_execution_first":True,"verified_results":True},
        "obsidian":{"state":"source_contract_live_integration_pending","portable_knowledge":True,"single_authoritative_source":True,"scoped_graph":True,"safe_sync":True},
        "gamified_ecosystem":{"state":"source_contract_live_integration_pending","real_verified_missions":True,"idempotent_xp":True,"tenant_scoped_visualization":True},
        "live_acceptance":{"jarvis":False,"obsidian":False,"gamified_ecosystem":False}
    }
    docs["runtime/README.md"] += "\nLoad ARC-EXPERIENCE-CAPABILITIES.md alongside the existing ecosystem briefing. JARVIS, Obsidian-compatible knowledge and gamification are mandatory Factory build capabilities, not live-certified features. Recover and validate one implementation per function before migration; do not auto-install legacy prototypes.\n"
    profile["included_source_modules"]=sorted(RUNTIME_SYMBOLS)
    profile["shared_host_prerequisites"]={
        "hermes_revision":inventory["pinned_runtime"]["revision"],
        "local_stt_root":"provisioner_supplied_absolute_path",
        "local_stt_model":"base",
        "local_stt_device":"cpu",
        "media_binaries":["ffmpeg","ffprobe"],
        "vision_route":"existing_eligible_nvidia_omni_or_reviewed_free_route",
        "instance_credentials":"separate_protected_runtime_references_only"
    }
    profile["capability_defaults"]={
        "receipt_and_typing":"admitted_transport",
        "voice_intake":"local_offline",
        "video_intake":"local_audio_plus_eligible_vision_on_demand",
        "connections":"native_on_demand_per_principal",
        "channel_continuity":"stable_verified_principal",
        "same_account_new_device":"transparent_no_reenrollment",
        "normal_channel_entry":"existing_public_bot_link_direct_conversation_for_admitted_identity",
        "separate_pairing_link_on_normal_access":False,
        "separate_activation_link_required":False,
        "verified_transport_identity_required":True,
        "public_first_sender_binding_allowed":False,
        "additional_account_link":"verified_identity_association_only_when_needed_outside_normal_access",
        "arc_chat_credential_or_security_question_prompt":False,
        "prime_supervision":"required_authenticated_bidirectional",
        "ryz3n_metered_spend_allowed":False,
        "owner_funded_external_services":"explicit_owner_choice_own_billing_only"
    }
    profile["activation_reporting_integration"]={"source":"runtime/components/supervisory_protocol.py","state":"native_hooks_and_bridge_transport_pending","required_hooks":["trusted_owner_send_success","verified_subsequent_owner_inbound","durable_report_worker","authenticated_arc_bridge_sender","authenticated_prime_bridge_receiver","verified_founder_send_result"],"activation_report_operation":"activation_report"}
    profile["host_operations"]={"default_executor":"prime","use_existing_authorized_host_routes_first":True,"verify_effective_live_service_context":True,"inaccessible_is_not_absent":True,"founder_terminal_only_for_unavoidable_authorized_bootstrap":True,"scoped_operator_execution_required":True,"credential_values_and_private_payload_disclosure_allowed":False,"unrestricted_root_shell_allowed":False,"privileged_change_governance":{"eligible_scope":"full_authorized_vps_administrative_operations","proposal_by":"prime","independent_review_by":"lux","final_authorization_by":"founder","execute_only_exact_reviewed_revision":True,"approval_outside_prime_writable_context":True,"deny_unreviewed_changed_expired_or_replayed_requests":True,"routine_preapproved_operations_autonomous":True,"root_password_sharing_allowed":False,"proposal_receipt_verified_remotely":True,"installation_validation_negative_tests_and_rollback_required":True,"state":"technical_enforcement_pending"},"state":"live_operator_integration_pending"}
    profile["execution_flux"]={"lux":"architecture_executable_solutions_independent_review_quality_assurance","prime":"authorized_execution_deployment_operations_verification_receipts","factory":"inherit_validated_reusable_improvements","founder":"vision_direction_authorization","handoff":"existing_to_prime_from_prime_bridge","pinned_executable_handoff_preferred":True,"remote_receipt_verification_required":True,"full_operational_report_via_bridge_required":True,"founder_telegram_status_required":True,"report_every_cycle_including_noop_or_failure":True,"fetch_authoritative_directive_every_consume":True,"founder_report_relay_allowed":False,"founder_manual_relay_only_when_unavoidable":True,"normal_founder_triggers":{"lux":"Sync","prime":"Consume","arc":"Consume"},"manual_copy_paste_requires_exhausted_authorized_alternatives":True,"privileged_review_governance_preserved":True,"distinguish_source_test_and_deployment":True}
    profile["execution_flux"]["callword_protocol"]={"case_insensitive_exact":True,"execution_trigger":"consume","review_trigger":"sync","normal_directives_via_canonical_bridge":True,"founder_long_instruction_required":False,"founder_progress_relay_required":False,"sync_requires_verified_remote_receipt":True,"publication_failure_signal":"BLOCKED","typing_or_progress_is_execution_evidence":False,"diagnostic_only_consume_is_not_general_dispatch":True,"live_general_dispatch_verified":False}
    docs["bridge/BRIDGE-ROUTING.md"] += "\nNormal Founder callwords (case insensitive): consume for PRIME or an ARC; sync for LUX review. Fetch authoritative source and execute only within existing authorization. Publish a correlated full sanitized receipt to the canonical bridge and independently verify remote readback before replying sync. If publication fails, report BLOCKED with the precise stage. A typing indicator or progress message is not execution evidence. Do not require the Founder to paste directives or relay full reports. A diagnostic-only consume handler is not acceptance of general dispatch. Preserve authorization and review gates; do not bypass them.\n"
    profile["activation_evidence"]="pending_instance_specific_acceptance"
    docs["runtime/README.md"] += "\nShared modules are source candidates, not an active gateway. Set RYZ3N_LOCAL_STT_ROOT to the pre-staged offline speech environment. Use the authenticated PRIME envelope for health, status, capacity, recovery and pinned canon reference. The native adapter, channel binding, queued media, connector isolation and bridge transport need integration and actual acceptance. Historical VIOLET installers are not packaged.\n"
    files={k:(dump(v) if isinstance(v,dict) else v).encode("utf-8") for k,v in docs.items()}
    files["runtime/runtime-source-manifest.json"]=dump({"arc_id":ident,"status":"source_contracts_only_adapter_pending","deployed":False,"files":{k:hashlib.sha256(v).hexdigest() for k,v in sorted(files.items())}}).encode("utf-8")
    return files

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("request",type=Path)
    p.add_argument("output",type=Path,help="new directory; never overwrite")
    a=p.parse_args()
    target=a.output.resolve()
    if target.exists():
        raise SystemExit("refusing existing output; reconcile with existing ARC separately")
    if not target.parent.is_dir():
        raise SystemExit("output parent must exist")
    files=build(load(a.request))
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage=Path(tmp)/"bundle"
        arc=stage/"arc"
        for name,data in files.items():
            path=arc/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
        subprocess.run(["node",str(ROOT/"scripts/validate-arc-factory-package.mjs"),str(arc)],check=True)
        if target.exists():
            raise SystemExit("refusing existing output")
        # Copy into exclusively created directory; never overwrite preexisting source.
        target.mkdir(mode=0o700)
        try:
            shutil.copytree(arc,target/"arc")
        except Exception:
            shutil.rmtree(target)
            raise
    print("SOURCE CANDIDATE ONLY:",target)

if __name__=="__main__":
    main()
