#!/usr/bin/env python3
"""Stage and test exact VIOLET source-only candidate; never modifies installed files.
Run as PRIME within existing authorization. No runtime, Owner data, secrets or network.
"""
import argparse, ast, difflib, hashlib, json, sqlite3, types
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import os

ROOT=Path("/opt/violet/hermes-src")
ADAPTER="plugins/platforms/telegram/exclusive_dm.py"
AUTH="gateway/authz_mixin.py"
INGRESS="gateway/session_ingress_context.py"
EXPECTED={
 ADAPTER:"b232df2f1b73ec4598a0834e8716d0d9e6c1a0a2a9dd27dcbcecabeb8a4bb9fe",
 AUTH:"7da28d2780465e038c6faf3d99302bf183b48883f0e5261bc9879187063db8e0",
}
def digest(s):return hashlib.sha256(s).hexdigest()
def replace_once(s,old,new):
    if s.count(old)!=1:raise ValueError("reviewed anchor missing or ambiguous: "+old)
    return s.replace(old,new,1)
def transform(a,b):
    # Existing _config and nonmultiplexed runtime/registered adapter checks remain intact.
    a=replace_once(a,"source.platform != Platform.TELEGRAM or source.profile != cfg['profile']",
                   "source.platform != Platform.TELEGRAM or source.profile is not None")
    a=replace_once(a,"source.profile = cfg['profile']","source.profile = None")
    b=replace_once(b,"source.platform != Platform.TELEGRAM or source.profile != profile",
                   "source.platform != Platform.TELEGRAM or source.profile is not None")
    return a,b

def extract(source,names,ns):
    tree=ast.parse(source)
    nodes=[]
    for name in names:
        found=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name]
        if len(found)!=1:raise ValueError("function missing or ambiguous: "+name)
        nodes.append(found[0])
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"<candidate functions>","exec"),ns)
    return ns

def check(a,b):
    # Run actual candidate functions, not reimplemented predicates, with synthetic fixtures.
    @dataclass(frozen=True)
    class Grant:
        arc_id:str
        profile:str
        actor:str
        chat:str
        role:str
    P=types.SimpleNamespace(TELEGRAM="telegram")
    cfg={"arc_id":"violet","profile":"violet"}
    state=["bound"]
    def db():
        d=sqlite3.connect(":memory:")
        d.execute("CREATE TABLE enrollment(slot,actor,founder,arc_id,profile,state)")
        d.execute("INSERT INTO enrollment VALUES (1,?,?,?,?,?)",("20","10","violet","violet",state[0]))
        return d
    ns={"Platform":P,"ExclusiveTelegramGrant":Grant,"closing":closing,
        "_database":lambda adapter:db(),"_founder":lambda:"10"}
    extract(a,("_config","_bound","authorize"),ns)
    ns2={"Platform":P,"ExclusiveTelegramGrant":Grant,"SessionSource":object}
    extract(b,("_exclusive_telegram_dm_authorized",),ns2)
    adapter=types.SimpleNamespace(config=types.SimpleNamespace(extra={"exclusive_dm_authority":cfg}))
    runner=types.SimpleNamespace(config=types.SimpleNamespace(multiplex_profiles=False),
          _active_profile_name=lambda:"violet",_uses_exclusive_telegram_dm_authority=lambda:True,
          _config_extra=lambda p:{"exclusive_dm_authority":cfg},
          _authorization_adapter=lambda p,n:adapter)
    adapter.gateway_runner=runner
    adapter.authorize_exclusive_telegram_dm=lambda s,**kw:ns["authorize"](adapter,s,**kw)
    def source(**kw):
        fields=dict(platform=P.TELEGRAM,profile=None,chat_type="dm",is_bot=False,
                    profile_route_rejected=False,user_id="20",chat_id="20",
                    _transport_adapter_ref=lambda:adapter)
        fields.update(kw);return types.SimpleNamespace(**fields)
    def both(s,want,label):
        actual=ns["authorize"](adapter,s)
        ok=ns2["_exclusive_telegram_dm_authorized"](runner,s)
        if bool(actual)!=want or ok!=want:raise AssertionError(label)
        if want and actual!=Grant("violet","violet","20","20","owner"):raise AssertionError("grant")
        print("PASS "+label)
    both(source(),True,"bound Owner standalone")
    both(source(profile="violet"),False,"nonempty configured wire rejected in standalone")
    both(source(profile="other"),False,"foreign wire rejected")
    both(source(user_id="30",chat_id="30"),False,"unknown actor")
    both(source(user_id="10",chat_id="10"),False,"Founder excluded")
    both(source(chat_id="30"),False,"wrong chat")
    both(source(chat_type="group"),False,"group denied")
    both(source(is_bot=True),False,"bot denied")
    both(source(platform="other"),False,"other platform denied")
    both(source(_transport_adapter_ref=lambda:object()),False,"forged adapter ref denied")
    both(source(profile_route_rejected=True),False,"rejected route denied")
    state[0]="revoked";both(source(),False,"revoked Owner denied");state[0]="bound"
    runner.config.multiplex_profiles=True;both(source(),False,"multiplex denied")
    runner.config.multiplex_profiles=False
    runner._active_profile_name=lambda:"other";both(source(),False,"wrong runtime denied")
    runner._active_profile_name=lambda:"violet"
    cfg["arc_id"]="other";both(source(),False,"wrong ARC config denied");cfg["arc_id"]="violet"
    both(source(),True,"restored fixture")
    # Verify the actual handler contains a wire normalization assignment before authorization.
    handlers=[n for n in ast.walk(ast.parse(a)) if isinstance(n,ast.AsyncFunctionDef) and n.name=="handle_update"]
    if len(handlers)!=1:raise AssertionError("native handler missing")
    assignments=[n for n in ast.walk(handlers[0]) if isinstance(n,ast.Assign) and
        any(isinstance(t,ast.Attribute) and isinstance(t.value,ast.Name) and t.value.id=="source" and t.attr=="profile" for t in n.targets)]
    if len(assignments)!=1 or not isinstance(assignments[0].value,ast.Constant) or assignments[0].value.value is not None:raise AssertionError("wire normalization")
    print("PASS native handler source.profile normalization AST")
    print("LIMIT: synthetic function tests only; full native provenance, FIFO, commands and live acceptance not proven.")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args()
    if os.geteuid()==0:raise SystemExit("Run under existing non-root authorization")
    originals={}
    for name,expected in EXPECTED.items():
        raw=(ROOT/name).read_bytes()
        if digest(raw)!=expected:raise SystemExit("BLOCKED: installed source differs: "+name)
        originals[name]=raw.decode()
    native=(ROOT/INGRESS).read_text()
    if native.count("if not multiplex and source.profile:")!=1:raise SystemExit("BLOCKED: native ingress contract changed")
    a,b=transform(originals[ADAPTER],originals[AUTH])
    candidates={ADAPTER:a,AUTH:b}
    for name,s in candidates.items():compile(s,name,"exec")
    check(a,b)
    # No output until all source checks/tests pass; only write to a new caller-owned directory.
    args.out.mkdir(mode=0o700,parents=False,exist_ok=False)
    diff=""
    for name,s in candidates.items():
        diff+="".join(difflib.unified_diff(originals[name].splitlines(True),s.splitlines(True),
                     fromfile="a/"+name,tofile="b/"+name))
    (args.out/"violet-standalone-wire.patch").write_text(diff)
    manifest={"input_sha256":EXPECTED,"candidate_sha256":{n:digest(s.encode()) for n,s in candidates.items()},
              "native_ingress_unchanged_sha256":digest(native.encode()),
              "compile":"PASS","synthetic_candidate_function_tests":"PASS",
              "native_integration_and_live_tests":"PENDING","installation":"NOT PERFORMED"}
    (args.out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print("STAGED "+str(args.out)+"; publish patch, manifest and actual output for LUX review.")
if __name__=="__main__":main()
