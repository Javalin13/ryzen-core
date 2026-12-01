"""Reusable transport receipt and typing; no model call or profile/state change.

The caller MUST have authenticated and admitted the transport event first.
Telegram integration below is an exact-anchor upgrade of the observed VIOLET
exclusive DM and separate Founder lane, not a replacement ingress architecture.
"""
import asyncio
import logging
from collections import OrderedDict
from contextlib import asynccontextmanager

LOG = logging.getLogger(__name__)
MESSAGES = {
    "nl": "Bericht ontvangen — ik ga ermee aan de slag.",
    "en": "Message received — I'm on it.",
    "fr": "Message reçu — je m'en occupe.",
}

# Small deterministic NL/FR/EN detector, never a model request.
# Ambiguous or unsupported languages fall back to the transport locale.
_WORDS = {
    "nl": frozenset("ik jij je jou jouw wij we het een geen niet wel wat hoe waarom vandaag morgen gisteren kan kun kunnen moet moeten mijn ons onze met voor van naar op als dit dat deze die graag dankjewel bedankt goed even verder bericht stuur vertel welke waar ben bent zijn hebben wil heb zou dus ook doen".split()),
    "fr": frozenset("je tu vous nous mon ma mes ton ta tes votre notre les des une un est sont pas avec pour dans sur que qui quoi comment pourquoi aujourd'hui demain hier merci bonjour salut peux peut pouvez voudrais veux faire dis dites raconte quel quelle cette ceci cela bien encore aussi".split()),
    "en": frozenset("i you your we our the a an is are was were not what how why when where today tomorrow yesterday can could would should please tell me my about with for from this that these those thanks thank hello hi good do does did want have has also just".split()),
}
_SHARED = {"je","we","a","un","van","is","on","me","ma","in"}
def receipt_language(msg):
    import re
    fallback = (getattr(msg.from_user,"language_code",None) or "en").lower().split("-")[0]
    if fallback not in MESSAGES: fallback="en"
    text = getattr(msg,"text",None) or getattr(msg,"caption",None) or ""
    if not isinstance(text,str): return fallback
    words = set(re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?", text.casefold()[:4096], re.UNICODE))
    words = {w.replace("’","'") for w in words} - _SHARED
    scores = sorted(((len(words & vocab),lang) for lang,vocab in _WORDS.items()), reverse=True)
    if scores[0][0]>=2 and scores[0][0]>scores[1][0]:
        return scores[0][1]
    return fallback

async def acknowledge(adapter, msg):
    """Bounded, best-effort receipt, only for a caller-admitted message."""
    chat = str(msg.chat.id)
    key = (chat, str(msg.message_id))
    seen = adapter.__dict__.setdefault("_arc_receipt_seen", OrderedDict())
    if key in seen:
        return
    seen[key] = None
    if len(seen) > 4096:
        seen.popitem(last=False)
    language = receipt_language(msg)
    try:
        result = await asyncio.wait_for(
            adapter.send(chat, MESSAGES.get(language, MESSAGES["en"])), timeout=1.8)
        if not result.success:
            LOG.warning("ARC receipt delivery unsuccessful")
    except Exception as exc:
        LOG.warning("ARC receipt delivery unavailable: %s", type(exc).__name__)

@asynccontextmanager
async def typing_progress(adapter, chat):
    """Custom lanes only; native gateway lanes already have typing."""
    async def loop():
        while True:
            try:
                await asyncio.wait_for(adapter.send_typing(chat), timeout=2)
            except Exception as exc:
                LOG.debug("ARC typing unavailable: %s", type(exc).__name__)
            await asyncio.sleep(3)
    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

def candidates(route, founder):
    founder_anchor = "        from .founder_conversation import enqueue\n        enqueue(adapter, msg)"
    owner_anchor = "    if not authorize(adapter, source):\n        return\n    if is_start:"
    lock_anchor = "    async with _LOCK:\n"
    if (route.count(founder_anchor) != 1 or route.count(owner_anchor) != 1
            or founder.count(lock_anchor) != 1 or "message_receipt" in route
            or "message_receipt" in founder):
        raise RuntimeError("Live anchors differ or already upgraded; no files changed")
    route = route.replace(founder_anchor,
        "        from .message_receipt import acknowledge\n"
        "        await acknowledge(adapter, msg)\n" + founder_anchor, 1)
    route = route.replace(owner_anchor,
        "    if not authorize(adapter, source):\n        return\n"
        "    from .message_receipt import acknowledge\n"
        "    await acknowledge(adapter, msg)\n    if is_start:", 1)
    founder = founder.replace(lock_anchor,
        "    from .message_receipt import typing_progress\n"
        "    async with _LOCK, typing_progress(adapter, chat):\n", 1)
    compile(route, "exclusive_dm.py", "exec")
    compile(founder, "founder_conversation.py", "exec")
    return route, founder

async def self_test():
    from types import SimpleNamespace as NS
    class Fake:
        def __init__(self):
            self.sent = []
            self.typing = 0
        async def send(self, chat, text):
            self.sent.append((chat, text))
            return NS(success=True)
        async def send_typing(self, chat):
            self.typing += 1
    for text,expected in (("Violet, wat inspireert jou vandaag?","nl"),
                          ("Bonjour, peux-tu me dire ce que tu vois?","fr"),
                          ("Can you tell me about your day?","en")):
        assert receipt_language(NS(text=text,from_user=NS(language_code="en"))) == expected
    assert receipt_language(NS(text="OK",from_user=NS(language_code="fr")))=="fr"
    adapter = Fake()
    msg = NS(chat=NS(id=42), message_id=5, from_user=NS(language_code="fr-BE"))
    await acknowledge(adapter, msg)
    await acknowledge(adapter, msg)
    assert adapter.sent == [("42", MESSAGES["fr"])]
    msg.message_id = 6
    msg.from_user.language_code = "en"
    await acknowledge(adapter, msg)
    assert adapter.sent[-1] == ("42", MESSAGES["en"])
    async def broken(*args):
        raise OSError("test")
    adapter.send = broken
    msg.message_id = 7
    await acknowledge(adapter, msg)
    async with typing_progress(adapter, "42"):
        await asyncio.sleep(.02)
        assert adapter.typing == 1
    assert adapter.typing == 1
    r, f = candidates(
        "async def handle_update(adapter,msg,source,is_start):\n"
        "    if True:\n        from .founder_conversation import enqueue\n"
        "        enqueue(adapter, msg)\n    if not authorize(adapter, source):\n"
        "        return\n    if is_start:\n        pass\n",
        "async def _conversation(adapter,chat,text):\n    async with _LOCK:\n        pass\n")
    assert r.count("await acknowledge(adapter, msg)") == 2
    assert "async with _LOCK, typing_progress" in f
    try:
        candidates(r, f)
    except RuntimeError:
        pass
    else:
        raise AssertionError("repeated patch should fail closed")
    print("PASS: locale, receipt deduplication, failure tolerance, typing cleanup, anchor guards")

def install(base, service, backup_root):
    """Run as root with an idle gateway. Exact anchors, backup, rollback."""
    import os
    import stat
    import subprocess
    import tempfile
    import time
    from pathlib import Path
    if os.geteuid() != 0:
        raise PermissionError("root required")
    base, backup_root = Path(base), Path(backup_root)
    route, founder = base / "exclusive_dm.py", base / "founder_conversation.py"
    helper = base / "message_receipt.py"
    if helper.exists() or helper.is_symlink():
        raise RuntimeError("Receipt module already exists; no overwrite")
    originals = {}
    for p in (route, founder):
        s = p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
            raise PermissionError("unexpected source ownership or mode")
        originals[p] = (p.read_bytes(), s)
    r, f = candidates(originals[route][0].decode(), originals[founder][0].decode())
    source = Path(__file__).read_bytes()
    compile(source, str(helper), "exec")
    def run(action):
        subprocess.run(["systemctl", action, service], check=True)
    def ready():
        last = None
        for _ in range(25):
            try:
                pid = subprocess.check_output(
                    ["systemctl", "show", service, "-p", "MainPID", "--value"], text=True).strip()
                active = subprocess.run(["systemctl", "is-active", "--quiet", service]).returncode == 0
                if active and int(pid) > 0 and pid == last:
                    return
                last = pid if active else None
            except (ValueError, OSError, subprocess.SubprocessError):
                last = None
            time.sleep(2)
        raise RuntimeError("stable gateway PID not observed")
    def atomic(p, data, uid=0, gid=0, mode=0o644):
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".arc-receipt-")
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
                os.fchown(out.fileno(), uid, gid)
                os.fchmod(out.fileno(), mode)
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    ready()
    backup = Path(tempfile.mkdtemp(prefix="receipt-", dir=backup_root))
    backup.chmod(0o700)
    for p, (data, s) in originals.items():
        (backup / p.name).write_bytes(data)
    try:
        run("stop")
        atomic(helper, source)
        for p, value in ((route, r), (founder, f)):
            s = originals[p][1]
            atomic(p, value.encode(), s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode))
        run("start")
        ready()
    except BaseException:
        subprocess.run(["systemctl", "stop", service], check=False)
        for p, (data, s) in originals.items():
            atomic(p, data, s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode))
        helper.unlink(missing_ok=True)
        subprocess.run(["systemctl", "start", service], check=False)
        print("Previous source restored; verify service separately. Backup:", backup)
        raise
    print("PASS: receipt patch installed; service active with stable PID.")
    print("Backup:", backup)
    print("Live Telegram receipt, language, final reply and replay still require observation.")

def upgrade_live(base, service, backup_root):
    """Upgrade only the two installed helpers. No ingress, profile or SOUL changes.
    Keep video blocked until provider-enforced free-only access is demonstrated.
    """
    import hashlib, os, stat, subprocess, tempfile, time
    from pathlib import Path
    if os.geteuid()!=0: raise PermissionError("root required")
    base=Path(base)
    receipt=base/"message_receipt.py"
    video=base/"video_intake.py"
    expected={receipt:"4fad633cba29d0335dd900ae90253f2e4a1fc69c",
              video:"2f9c1f57a2149ae0f6b30220dd8220729eb9f687"}
    originals={}
    for p,blob in expected.items():
        meta=p.lstat()
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid!=0 or meta.st_mode&0o022:
            raise PermissionError("unexpected installed helper metadata")
        data=p.read_bytes()
        actual=hashlib.sha1(("blob "+str(len(data))+"\0").encode()+data).hexdigest()
        if actual!=blob:
            raise RuntimeError("installed helper differs from reviewed version; no changes: "+p.name)
        originals[p]=(data,meta)
    src=originals[video][0].decode()
    a='def infer(data):\n    key=os.environ.get("NVIDIA_API_KEY")'
    b='    if owner:\n        await say(notice)\n        return None'
    if src.count(a)!=1 or src.count(b)!=1:
        raise RuntimeError("video anchors differ")
    src=src.replace(a,'def infer(data):\n    raise RuntimeError("Video API disabled: zero additional API spend policy")\n    key=os.environ.get("NVIDIA_API_KEY")')
    src=src.replace(b,b+'\n    await say({"nl":"Videoanalyse is voorlopig gepauzeerd om API-kosten te voorkomen.",\n               "fr":"L’analyse vidéo est suspendue pour éviter les frais API.",\n               "en":"Video analysis is paused to prevent API charges."})\n    return None')
    new={receipt:Path(__file__).read_bytes(),video:src.encode()}
    for p,data in new.items(): compile(data,str(p),"exec")
    # Check guard without importing Hermes or contacting the provider.
    import ast
    node=next(n for n in ast.parse(src).body if isinstance(n,ast.FunctionDef) and n.name=="infer")
    assert isinstance(node.body[0],ast.Raise)
    def run(action):
        subprocess.run(["systemctl",action,service],check=True)
    def ready():
        last=None
        for _ in range(30):
            pid=subprocess.check_output(["systemctl","show",service,"-p","MainPID","--value"],text=True).strip()
            active=subprocess.run(["systemctl","is-active","--quiet",service]).returncode==0
            if active and pid.isdecimal() and int(pid)>0 and pid==last: return
            last=pid if active else None
            time.sleep(2)
        raise RuntimeError("gateway readiness not confirmed")
    def atomic(p,data,meta):
        fd,tmp=tempfile.mkstemp(dir=p.parent,prefix=".arc-update-")
        try:
            with os.fdopen(fd,"wb") as out:
                out.write(data);os.fchown(out.fileno(),meta.st_uid,meta.st_gid);os.fchmod(out.fileno(),stat.S_IMODE(meta.st_mode))
            os.replace(tmp,p)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
    ready()
    backup=Path(tempfile.mkdtemp(prefix="receipt-cost-guard-",dir=backup_root))
    backup.chmod(0o700)
    for p,(data,meta) in originals.items(): (backup/p.name).write_bytes(data)
    try:
        run("stop")
        atomic(video,new[video],originals[video][1])
        atomic(receipt,new[receipt],originals[receipt][1])
        run("start");ready()
    except BaseException:
        subprocess.run(["systemctl","stop",service],check=False)
        # Restore receipt if necessary, but do not reopen potentially billable video.
        atomic(video,new[video],originals[video][1])
        atomic(receipt,originals[receipt][0],originals[receipt][1])
        subprocess.run(["systemctl","start",service],check=False)
        print("Receipt rolled back; video guard retained. Verify gateway. Backup:",backup)
        raise
    print("PASS: video external inference blocked; local receipt language upgrade installed")
    print("PASS: gateway active; backup:",backup)
    print("Live language and ordinary chat regression remain to be observed.")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--upgrade-live", action="store_true")
    parser.add_argument("--base")
    parser.add_argument("--service")
    parser.add_argument("--backup-root")
    args = parser.parse_args()
    if not args.self_test and not args.install and not args.upgrade_live:
        parser.error("choose --self-test or --install")
    asyncio.run(self_test())
    if args.upgrade_live:
        if args.install or not all((args.base,args.service,args.backup_root)):
            parser.error("upgrade needs explicit base, service, backup root and no --install")
        upgrade_live(args.base,args.service,args.backup_root)
    if args.install:
        if not all((args.base, args.service, args.backup_root)):
            parser.error("installation needs explicit base, service, backup root")
        install(args.base, args.service, args.backup_root)
