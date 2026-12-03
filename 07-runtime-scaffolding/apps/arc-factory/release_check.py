#!/usr/bin/env python3
"""One offline Factory release preflight; no actual ARC, API or account is created."""
import hashlib
import importlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from factory import build, ROOT, RUNTIME_SYMBOLS

def require(value, message):
    if not value:
        raise RuntimeError(message)

def main():
    req={
        "schema_version":"1.1","request_id":"offline-release-check",
        "requester_role":"founder","authorization_state":"explicit",
        "display_name":"Offline Fixture","requested_arc_id":"offline-fixture",
        "repository_class":"ryz3n_owned_product_domain",
        "repository":{"existing_repository":"example/offline-fixture","visibility":"private"},
        "owner":{"entity_class":"person","display_name":"Fixture Owner","binding_state":"pending_first_contact"},
        "language":{"primary":"nl","secondary":["fr","en"]},"commercial":{"tier":"standard"},
        "source_intent":{"business_or_domain_label":"Offline fixture"},
        "onboarding":{"activation_mode":"armed_first_eligible_inbound_auto_bind","screenshot_required":False,
                      "pairing_code_required":False,"candidate_id_handoff_required":False,"pid_or_pre_id_required":False}
    }
    files=build(req)
    require(files==build(req),"nondeterministic generated package")
    manifest=json.loads(files["runtime/runtime-source-manifest.json"])
    require(manifest["deployed"] is False,"source incorrectly marked deployed")
    require(manifest["files"]=={k:hashlib.sha256(v).hexdigest() for k,v in files.items()
        if k!="runtime/runtime-source-manifest.json"},"manifest hash mismatch")
    cfg=json.loads(files["runtime/profile-spec.json"])
    briefing=files["runtime/ARC-ECOSYSTEM-BRIEFING.md"].decode()
    orientation=cfg["ecosystem_briefing"]
    require(orientation["required_in_effective_runtime_context"] is True and orientation["runtime_load_verified"] is False and orientation["live_cross_arc_exchange_verified"] is False and orientation["cross_arc_private_state_access"] is False,"ecosystem briefing policy drift")
    require(set(orientation["roles"])=={"owner","founder"} and orientation["path"]=="runtime/ARC-ECOSYSTEM-BRIEFING.md","role briefing inheritance missing")
    for term in ("Creator → RYZ3N → ARCs → Brains → Agents → Execution","BRAIN STEWARD","correlation_id","explicit scoped integration contract","Normal Brain communication does not traverse","never share private conversations","Serve the verified Owner directly, not through the Founder","without separate Founder approval for every Brain","PRIME is not a mandatory intermediary for every task"):
        require(term in briefing,"missing canonical ecosystem invariant: "+term)
    require("ARC-ECOSYSTEM-BRIEFING.md" in files["runtime/README.md"].decode(),"effective briefing loading requirement missing")
    refresh=orientation["update_policy"]
    require(refresh["native_refresh"]=="sessions refresh-prompts" and all(refresh[k] is True for k in ("after_validated_content_change","retain_conversation_history","no_gateway_restart_required","next_turn_verification_required")) and refresh["runtime_refresh_integration_verified"] is False,"native refresh policy drift")
    experience=cfg["experience_capabilities"]
    require(experience["mandatory_build"]==["jarvis","obsidian","gamified_ecosystem"],"mandatory experience capabilities drift")
    require(all(experience[k] is True for k in ("inherited_by_every_arc","organization_tenant_scoped","reuse_existing_architecture")),"experience inheritance drift")
    require(not any(experience[k] for k in ("separate_agent_or_truth_store","automatic_legacy_install","owner_private_state_shared_by_default","new_metered_spend_allowed","gamification_grants_authority")),"experience boundaries drift")
    require(set(experience["live_acceptance"])==set(experience["mandatory_build"]) and not any(experience["live_acceptance"].values()),"unverified experience marked live")
    for capability in experience["mandatory_build"]:
        require(experience[capability]["state"]=="source_contract_live_integration_pending" and all(v is True for k,v in experience[capability].items() if k!="state"),"experience contract drift: "+capability)
    commercial=experience["commercial_separation"]
    require(all(commercial[k] is True for k in ("complete_foundation_for_all_tiers","entitlement_separate_from_readiness_and_authorization","future_entitlements_policy_based","preserve_identity_memory_on_upgrade")),"commercial architecture separation drift")
    require(not any(commercial[k] for k in ("build_conditioned_on_package","new_billing_or_credit_system_authorized","automatic_purchase_or_paid_fallback")),"premature commercial restriction or spend authorization")
    require(commercial["pricing_and_unlock_model"]=="deferred_founder_decision_after_integrated_acceptance_and_economics" and set(commercial["options_under_review"])=={"package_feature_access","full_suite_access","credit_based_unlocks","hybrid"},"premature commercial model selection")
    owner_experience=experience["owner_experience"]
    require(all(owner_experience[k]=="arc" for k in ("identity","speaker","delivery")),"ARC must be the sole ordinary Owner-facing identity")
    require(all(owner_experience[k] is True for k in ("capabilities_internal","same_principal_and_continuity","truthful_processing_disclosure")),"ARC experience integration drift")
    require(not any(owner_experience[k] for k in ("separate_capability_persona","mandatory_external_interface","manual_owner_routing_required","live_verified")),"fragmented or unverified ARC experience")
    experience_doc=files[experience["contract_path"]].decode()
    require("The ARC is the sole ordinary Owner-facing identity" in experience_doc and "JARVIS is technology the ARC uses" in briefing,"single ARC identity requirement missing")
    for invariant in ("JARVIS","Obsidian","Gamified ecosystem","Acceptance:","Consolidation order","Factory"):
        require(invariant in experience_doc,"experience contract missing: "+invariant)
    require("ARC-EXPERIENCE-CAPABILITIES.md" in briefing and "ARC-EXPERIENCE-CAPABILITIES.md" in files["runtime/README.md"].decode(),"effective experience context missing")
    defaults=cfg["capability_defaults"]
    require(not defaults["ryz3n_metered_spend_allowed"] and not defaults["separate_pairing_link_on_normal_access"],"wrong access/cost defaults")
    require(defaults["owner_funded_external_services"]=="explicit_owner_choice_own_billing_only","wrong payer policy")
    require(defaults["separate_activation_link_required"] is False and defaults["verified_transport_identity_required"] is True and defaults["public_first_sender_binding_allowed"] is False,"unsafe or frictional delivery policy")
    first=json.loads(files["FACTORY-BIRTH-MANIFEST.json"])["first_contact_activation"]
    require(first["separate_activation_link_required"] is False and first["verified_transport_identity_required"] is True and first["public_first_sender_binding_allowed"] is False and first["actual_owner_reply_required_for_delivery"] is True,"birth manifest delivery policy drift")
    require({"persisted_owner_binding","actual_owner_reply_delivered"}.issubset(cfg["operational_acceptance"]["mandatory_before_owner_delivery"]),"delivery evidence gate omitted")
    flux=cfg["execution_flux"]
    require(flux["lux"]=="architecture_executable_solutions_independent_review_quality_assurance" and flux["prime"]=="authorized_execution_deployment_operations_verification_receipts" and flux["factory"]=="inherit_validated_reusable_improvements" and flux["founder"]=="vision_direction_authorization" and flux["handoff"]=="existing_to_prime_from_prime_bridge","execution flux role drift")
    require(all(flux.get(k) is True for k in ("pinned_executable_handoff_preferred","remote_receipt_verification_required","founder_manual_relay_only_when_unavoidable","privileged_review_governance_preserved","distinguish_source_test_and_deployment")),"execution flux contract drift")
    require(flux["normal_founder_triggers"]=={"lux":"Sync","prime":"Consume","arc":"Consume"} and flux["manual_copy_paste_requires_exhausted_authorized_alternatives"] is True,"Founder relay contract drift")
    require(flux["full_operational_report_via_bridge_required"] is True and flux["founder_report_relay_allowed"] is False,"full bridge reporting contract drift")
    require(all(flux.get(k) is True for k in ("founder_telegram_status_required","report_every_cycle_including_noop_or_failure","fetch_authoritative_directive_every_consume")),"dual reporting and fresh consumption contract drift")
    callwords=flux["callword_protocol"]
    require((callwords["execution_trigger"],callwords["review_trigger"],callwords["publication_failure_signal"])==("consume","sync","BLOCKED"),"callword protocol drift")
    require(all(callwords[k] is True for k in ("case_insensitive_exact","normal_directives_via_canonical_bridge","sync_requires_verified_remote_receipt","diagnostic_only_consume_is_not_general_dispatch")),"callword evidence or routing drift")
    require(all(callwords[k] is False for k in ("founder_long_instruction_required","founder_progress_relay_required","typing_or_progress_is_execution_evidence","live_general_dispatch_verified")),"manual relay or unverified live dispatch claimed")
    require("Normal Founder callwords (case insensitive): consume" in files["bridge/BRIDGE-ROUTING.md"].decode(),"callword inheritance missing")
    host=cfg["host_operations"]
    require(host["default_executor"]=="prime" and all(host[k] is True for k in ("use_existing_authorized_host_routes_first","verify_effective_live_service_context","inaccessible_is_not_absent","founder_terminal_only_for_unavoidable_authorized_bootstrap","scoped_operator_execution_required")) and host["credential_values_and_private_payload_disclosure_allowed"] is False and host["unrestricted_root_shell_allowed"] is False,"PRIME-first scoped VPS operation contract drift")
    governance=host["privileged_change_governance"]
    require(governance["eligible_scope"]=="full_authorized_vps_administrative_operations" and (governance["proposal_by"],governance["independent_review_by"],governance["final_authorization_by"])==("prime","lux","founder"),"privileged governance role drift")
    require(all(governance.get(k) is True for k in ("execute_only_exact_reviewed_revision","approval_outside_prime_writable_context","deny_unreviewed_changed_expired_or_replayed_requests","routine_preapproved_operations_autonomous","proposal_receipt_verified_remotely","installation_validation_negative_tests_and_rollback_required")) and governance["root_password_sharing_allowed"] is False,"privileged review enforcement contract drift")
    require(governance["state"]=="technical_enforcement_pending","unverified privilege enforcement marked ready")
    acceptance=cfg["operational_acceptance"]
    require({"authorized_scoped_operator_execution","prime_scoped_host_operation_verified","privileged_change_approval_enforcement_verified","effective_native_admission_store_verified","persisted_owner_binding_or_exact_preauthorization","authenticated_prime_reporting_ready","verified_founder_reporting_ready"}.issubset(acceptance["mandatory_before_link_handover"]),"pre-link readiness gate omitted")
    first_contact=acceptance["first_owner_contact"]
    require(all(first_contact.values()) and all(first_contact.get(k) is True for k in ("report_to_prime_automatically","report_to_founder_automatically","independent_reporting_outcomes_required","reporting_failure_does_not_block_owner_chat","first_confirmed_two_way_milestone_required","retry_report_without_replaying_conversation","human_receipt_separate_from_transport_acceptance")),"dual activation reporting contract omitted")
    require({"correlated_prime_activation_receipt","founder_activation_confirmation","actual_owner_followup_observed"}.issubset(acceptance["mandatory_before_owner_delivery"]),"dual activation closeout evidence omitted")
    from jsonschema.exceptions import ValidationError
    for flag,bad in (("separate_activation_link_required",True),("verified_transport_identity_required",False),("public_first_sender_binding_allowed",True)):
        bad_req={**req,"onboarding":{**req["onboarding"],flag:bad}}
        try:
            build(bad_req)
        except ValidationError:
            pass
        else:
            raise RuntimeError("contradictory onboarding accepted: "+flag)
    require("seamless_owner_handoff" in cfg["required_components"],"continuity omitted")
    require("authenticated_supervisory_transport" in cfg["required_components"],"PRIME omitted")
    require(cfg["deployment_allowed"] is False,"unverified deployment")
    with tempfile.TemporaryDirectory(prefix="factory-offline-") as tmp:
        root=Path(tmp); arc=root/"arc"
        for name,data in files.items():
            p=arc/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        subprocess.run(["node",str(ROOT/"scripts/validate-arc-factory-package.mjs"),str(arc)],check=True)
        sys.path.insert(0,str(arc/"runtime"))
        for name in RUNTIME_SYMBOLS:
            mod=importlib.import_module("components."+name[:-3])
            require(all(hasattr(mod,n) for n in RUNTIME_SYMBOLS[name]),"missing reusable symbol")
            require(not any(x.startswith("install") for x in vars(mod)),"instance installer leaked")
        from components.session_policy import request_prompt_refresh
        from types import SimpleNamespace
        fixture_home=root/"refresh-profile"
        fixture_home.mkdir()
        fixture_cli=root/"hermes"
        fixture_cli.write_text("fixture, never executed")
        calls=[]
        def fake_refresh(args, **kw):
            calls.append((args,kw))
            return SimpleNamespace(returncode=0)
        require(request_prompt_refresh(fixture_cli,fixture_home,previous_digest="a"*64,approved_digest="a"*64,runner=fake_refresh)=="unchanged" and not calls,"unchanged refresh invoked")
        if os.geteuid()!=0:
            require(request_prompt_refresh(fixture_cli,fixture_home,previous_digest="a"*64,approved_digest="b"*64,runner=fake_refresh)=="refresh_requested","refresh not requested")
            require(calls[0][0]==[str(fixture_cli),"sessions","refresh-prompts"] and calls[0][1]["env"]["HERMES_HOME"]==str(fixture_home),"wrong refresh scope")
            require(request_prompt_refresh(fixture_cli,fixture_home,previous_digest="a"*64,approved_digest="b"*64,runner=lambda *a,**k:SimpleNamespace(returncode=1))=="blocked","refresh failure not reported")
        else:
            try: request_prompt_refresh(fixture_cli,fixture_home,previous_digest="a"*64,approved_digest="b"*64,runner=fake_refresh)
            except PermissionError: pass
            else: raise RuntimeError("root refresh accepted")
        from components.channel_identity import ChannelIdentity, bind_verified_native_owner
        from components.supervisory_protocol import SupervisoryEndpoint, ActivationReports, activation_confirmation, send_activation_report, accept_activation_report
        from components.mcp_connection import enable_native_hosted
        from components.message_receipt import receipt_language
        from components.video_intake import payload
        import sqlite3
        from types import SimpleNamespace as N
        with sqlite3.connect(":memory:") as db:
            reg=ChannelIdentity(db)
            reg.seed("telegram","fixture-owner","p-owner","owner")
            reg.seed("telegram","fixture-founder","p-founder","founder")
            require(reg.resolve("telegram","fixture-owner")==("p-owner","owner"),"ordinary verified Owner access requires invitation")
            require(reg.resolve("telegram","fixture-founder")==("p-founder","founder"),"Founder role drift")
            require(reg.resolve("telegram","fixture-unknown") is None,"unknown public sender admitted")
            invite=reg.issue(("telegram","fixture-owner"),("telegram","fixture-secondary"))
            require(not reg.claim(("telegram","fixture-other"),invite),"wrong actor accepted")
            require(reg.claim(("telegram","fixture-secondary"),invite),"verified alias failed")
            require(reg.resolve("telegram","fixture-secondary")==reg.resolve("telegram","fixture-owner"),"principal continuity lost")
            require(not reg.claim(("telegram","fixture-secondary"),invite),"replay accepted")
        with sqlite3.connect(":memory:") as native:
            native.execute("CREATE TABLE enrollment(slot INTEGER PRIMARY KEY CHECK(slot=1), actor TEXT NOT NULL, founder TEXT NOT NULL, expires INTEGER NOT NULL, arc_id TEXT NOT NULL, profile TEXT NOT NULL, state TEXT NOT NULL)")
            require(bind_verified_native_owner(native,"101","202","fixture","fixture")=="bound","native initial binding failed")
            require(bind_verified_native_owner(native,"101","202","fixture","fixture")=="already_bound","native binding not idempotent")
            for actor,founder,profile in (("202","202","fixture"),("303","202","fixture"),("101","202","other")):
                try: bind_verified_native_owner(native,actor,founder,"fixture",profile)
                except PermissionError: pass
                else: raise RuntimeError("conflicting native binding accepted")
            require(native.execute("SELECT COUNT(*) FROM enrollment WHERE actor=\u0027101\u0027 AND state=\u0027bound\u0027").fetchone()[0]==1,"native binding changed")
        with sqlite3.connect(":memory:") as wrong:
            try: bind_verified_native_owner(wrong,"101","202","fixture","fixture")
            except ValueError: pass
            else: raise RuntimeError("wrong native schema accepted")
        state_root=root/"supervisory-state"
        state_root.mkdir(mode=0o700)
        for role in ("prime","arc"):
            (state_root/role).mkdir(mode=0o700)
        p=SupervisoryEndpoint(state_path=state_root/"prime"/"state.sqlite3",arc="fixture",profile="fixture",role="prime",signing_key=b"a"*32,peer_key=b"b"*32)
        a=SupervisoryEndpoint(state_path=state_root/"arc"/"state.sqlite3",arc="fixture",profile="fixture",role="arc",signing_key=b"b"*32,peer_key=b"a"*32)
        req=p.new_request("capacity");rid=a.accept_request(req)
        require(p.accept_reply(a.acknowledge(rid))=="acknowledged","PRIME ack failed")
        require(p.accept_reply(a.complete(rid,"ok",{"disk_free_bytes":1,"memory_available_kib":2}))=="completed","PRIME result failed")
        try: a.accept_request(req)
        except ValueError: pass
        else: raise RuntimeError("PRIME replay accepted")
        import asyncio
        ledger=ActivationReports(state_root/"arc"/"activation.sqlite3")
        try: ledger.record("two_way_confirmed")
        except ValueError: pass
        else: raise RuntimeError("premature two-way activation accepted")
        event=ledger.record("channel_accepted")
        require(event==ledger.record("channel_accepted"),"activation event not idempotent")
        report={"event_id":event,"stage":"channel_accepted"}
        try: p.new_request("activation_report",details=report)
        except PermissionError: pass
        else: raise RuntimeError("wrong activation report direction accepted")
        try: a.new_request("activation_report",details={**report,"text":"private"})
        except ValueError: pass
        else: raise RuntimeError("private activation payload accepted")
        def exchange(request): return accept_activation_report(p,request)
        attempts=[]
        async def prime_send(details):
            attempts.append(("prime",details["stage"]))
            return send_activation_report(a,details,exchange)
        async def founder_send(details):
            attempts.append(("founder",details["stage"]))
            require("private" not in activation_confirmation("fixture",details),"private Founder payload")
            return "not_sent" if attempts.count(("founder","channel_accepted"))==1 else "accepted"
        states=asyncio.run(ledger.drain(prime_send,founder_send))
        require(states[("channel_accepted","prime")]=="sent" and states[("channel_accepted","founder")]=="pending","independent report status failed")
        states=asyncio.run(ledger.drain(prime_send,founder_send))
        require(states[("channel_accepted","founder")]=="sent" and attempts.count(("prime","channel_accepted"))==1,"report retry duplicated successful route")
        require(send_activation_report(a,report,exchange)=="accepted","same event retry rejected")
        conflicting={**report,"event_id":"f"*32 if event!="f"*32 else "e"*32}
        try: send_activation_report(a,conflicting,exchange)
        except ValueError: pass
        else: raise RuntimeError("conflicting activation milestone accepted")
        tampered=a.new_request("activation_report",details=report)
        tampered["details"]={"event_id":event,"stage":"two_way_confirmed"}
        try: accept_activation_report(p,tampered)
        except ValueError: pass
        else: raise RuntimeError("tampered activation event accepted")
        try: ledger.record("first_task_completed")
        except ValueError: pass
        else: raise RuntimeError("premature first task milestone accepted")
        try: ledger.record("two_way_confirmed")
        except PermissionError: pass
        else: raise RuntimeError("undisclosed person-linked milestone recorded")
        ledger.record("two_way_confirmed", reporting_disclosed=True)
        states=asyncio.run(ledger.drain(prime_send,founder_send))
        require(all(v=="sent" for v in states.values()),"dual activation closeout failed")
        try: ledger.record("first_task_completed")
        except PermissionError: pass
        else: raise RuntimeError("undisclosed first task milestone recorded")
        task=ledger.record("first_task_completed", reporting_disclosed=True)
        require(task==ledger.record("first_task_completed", reporting_disclosed=True),"first task milestone not idempotent")
        states=asyncio.run(ledger.drain(prime_send,founder_send))
        require(all(v=="sent" for v in states.values()),"first task dual reporting failed")
        require(len(states)==6,"missing activation destination")
        with sqlite3.connect(p.path) as received:
            require(received.execute("SELECT COUNT(*) FROM received_activation_events").fetchone()[0]==3,"PRIME duplicate event stored")
        restored=ActivationReports(state_root/"arc"/"restored.sqlite3")
        try: restored.restore_confirmed_channel(event,prime_verified=True,founder_verified=False)
        except PermissionError: pass
        else: raise RuntimeError("unverified old delivery restored")
        require(restored.restore_confirmed_channel(event,prime_verified=True,founder_verified=True)==event,"prior event restoration failed")
        require(restored.restore_confirmed_channel(event,prime_verified=True,founder_verified=True)==event,"prior event restoration not idempotent")
        require(restored.status()=={("channel_accepted","prime"):"sent",("channel_accepted","founder"):"sent"},"prior dual receipt would be replayed")
        uncertain=ActivationReports(state_root/"arc"/"uncertain.sqlite3")
        uncertain.record("channel_accepted")
        async def ambiguous(details): raise TimeoutError("unknown delivery")
        async def confirmed(details): return "accepted"
        states=asyncio.run(uncertain.drain(confirmed,ambiguous))
        require(states[("channel_accepted","founder")]=="uncertain","ambiguous Founder delivery retried blindly")
        require(asyncio.run(uncertain.drain(confirmed,confirmed))[("channel_accepted","founder")]=="uncertain","uncertain notification replayed")
        interrupted=ActivationReports(state_root/"arc"/"interrupted.sqlite3")
        interrupted.record("channel_accepted")
        with sqlite3.connect(interrupted.path) as recovery_db:
            recovery_db.execute("UPDATE activation_outbox SET state=\x27sending\x27")
        interrupted.recover_interrupted()
        require(interrupted.status()=={("channel_accepted","prime"):"pending",("channel_accepted","founder"):"uncertain"},"crash recovery unsafe")
        config={"platform_toolsets":{"telegram":["todo","no_mcp"]},"agent":{"disabled_toolsets":["connections","terminal"]}}
        chosen=enable_native_hosted(config,"telegram")
        require("connections" in chosen["platform_toolsets"]["telegram"] and "terminal" in chosen["agent"]["disabled_toolsets"],"connector scope changed")
        require(receipt_language(N(text="Bonjour comment allez vous",from_user=N(language_code="en")))=="fr","local receipt language failed")
        require(payload(bytes.fromhex("000000186674797069736f6d"),has_audio=False)["mm_processor_kwargs"]["use_audio_in_video"] is False,"video audio not disabled")
    print("PASS: deterministic package, schema, manifest, shared imports, direct access defaults, identity continuity, native admission transaction, signed PRIME exchange, activation report dedupe and independent delivery, replay, MCP scope and media request")
    print("OFFLINE SOURCE ACCEPTANCE ONLY; live provisioning, billing and Owner authorization are separate.")

if __name__=="__main__":
    main()
