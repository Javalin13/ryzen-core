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
      "onboarding/FIRST-CONTACT.md":"# First contact\n\nPreauthorize intended sender privately, atomic expiring claim, Founder excluded. Unknown fail closed. No generic pairing prompt, ID/code relay or screenshots. After secure binding, follow OWNER-DISCOVERY-AND-DESIRE.md from the first conversation.\n",
      "onboarding/OWNER-DISCOVERY-AND-DESIRE.md":(STD/"factory-template/OWNER-DISCOVERY-AND-DESIRE.template.md").read_text(encoding="utf-8"),
      "runtime/README.md":"# Runtime\n\nReuse verified shared Hermes adapter: identity, task store, onboarding, capacity telemetry, authenticated bridge, independent gateway. Load onboarding/OWNER-DISCOVERY-AND-DESIRE.md into the effective Owner runtime prompt. Adapter implementation and live tests are separate gates.\n",
      "runtime/profile-spec.json":{"arc_id":ident,"profile":ident,"model_route":"unassigned","gateway":"not_provisioned","required_components":["identity","task_store","onboarding","capacity_telemetry","bridge_consume"],"deployment_allowed":False},
      "bridge/STATE.json":{"arc_id":ident,"authoritative_repository":repo,"bridge_mode":"prime_primary_pre_activation","runtime":"not_provisioned"},
      "bridge/ROUTING.json":{"arc_id":ident,"master":"Javalin13/ryzen-core/TO_PRIME.md","to_arc":f"arc/bridge/TO_{upper}.md","from_arc":f"arc/bridge/FROM_{upper}.md","mode":"prime_primary_pre_activation","future_mode":"arc_primary_operational"},
      "bridge/BRIDGE-ROUTING.md":"# Bridge\n\nAuthenticate control intent; fetch current source; refuse divergence; consume once; return bounded evidence. PRIME supervises.\n",
      f"bridge/TO_{upper}.md":"# Directive\n\nPending verified registration and live provisioning.\n",
      f"bridge/FROM_{upper}.md":"# Receipt\n\nNo live evidence.\n",
      "evidence/README.md":"# Evidence\n\nF0/F1 authority and source; F2 schema/integrity; F3 OMEGA/FACTORY/PRIME; F4 isolated gateway and recovery; F5 real Owner binding; F6 task evidence. Missing evidence UNPROVEN.\n"
    }
    # Package generic runtime candidates, not instance-specific installers or private state.
    component_root=Path(__file__).resolve().parent
    docs["runtime/runtime-components.json"]=load(component_root/"runtime-components.json")
    docs["runtime/components/session_policy.py"]=(component_root/"runtime/components/session_policy.py").read_text(encoding="utf-8")
    docs["runtime/components/mcp_connection.py"]=(component_root/"runtime/components/mcp_connection.py").read_text(encoding="utf-8")
    docs["runtime/components/channel_identity.py"]=(component_root/"runtime/components/channel_identity.py").read_text(encoding="utf-8")
    docs["runtime/components/message_receipt.py"]=(component_root/"runtime/components/message_receipt.py").read_text(encoding="utf-8")
    docs["runtime/components/voice_intake.py"]=(component_root/"runtime/components/voice_intake.py").read_text(encoding="utf-8")
    docs["runtime/components/video_intake.py"]=(component_root/"runtime/components/video_intake.py").read_text(encoding="utf-8")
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
