"""Local multilingual Telegram voice intake for existing authenticated ARC lanes.
No cloud STT, no new credentials, no changes to SOUL or sessions.
The caller must admit the sender before calling transcribe.
"""
import asyncio
import logging
import os
import sys
from pathlib import Path

LOG = logging.getLogger(__name__)
MAX_BYTES = 2 * 1024 * 1024
MAX_SECONDS = 120
STT = Path(__file__).resolve().parents[4] / "stt" if len(Path(__file__).resolve().parents) > 4 else Path("/nonexistent")
WORKER = """import io,sys
from faster_whisper import WhisperModel
model=WhisperModel("base",device="cpu",compute_type="int8",cpu_threads=2,
                   download_root=sys.argv[1],local_files_only=True)
if len(sys.argv)>2 and sys.argv[2]=="probe":
    print("PASS: local model readable by service user")
else:
    data=sys.stdin.buffer.read(2097153)
    if not data or len(data)>2097152: raise ValueError("audio size")
    segments,info=model.transcribe(io.BytesIO(data),language=None,beam_size=3,vad_filter=not (len(sys.argv)>2 and sys.argv[2]=='short'),
                                  condition_on_previous_text=False)
    print(" ".join(s.text.strip() for s in segments).strip())
"""
_LOCK = None

def worker_env():
    return {"PATH":"/usr/bin:/bin","LANG":"C.UTF-8","PYTHONNOUSERSITE":"1",
            "HF_HUB_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1","OMP_NUM_THREADS":"2"}

def allowed(voice):
    size, duration = getattr(voice,"file_size",None), getattr(voice,"duration",None)
    if hasattr(duration,"total_seconds"):
        duration=duration.total_seconds()
    return (type(size) is int and 0<size<=MAX_BYTES
            and isinstance(duration,(int,float)) and 0<duration<=MAX_SECONDS)

async def transcribe_bytes(data, *, short=False):
    """Shared offline STT worker for voice and extracted video audio.
    The caller holds the shared local inference lock.
    """
    if not 0<len(data)<=MAX_BYTES:
        raise ValueError("audio size")
    proc=await asyncio.create_subprocess_exec(
        str(STT/"bin/python"),"-c",WORKER,str(STT/"models"),
        *(["short"] if short else []),
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,env=worker_env(),cwd="/")
    try:
        out,_=await asyncio.wait_for(proc.communicate(bytes(data)),timeout=120)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode!=0:
        raise RuntimeError("local transcription failed")
    transcript=out.decode("utf-8").strip()
    if len(transcript)>12000:
        raise ValueError("oversized transcript")
    return transcript

async def transcribe_extracted_audio(data):
    """Share voice inference serialization; avoid VAD clipping short video speech."""
    global _LOCK
    if _LOCK is None:
        _LOCK=asyncio.Lock()
    await asyncio.wait_for(_LOCK.acquire(),timeout=90)
    try:
        return await transcribe_bytes(data,short=True)
    finally:
        _LOCK.release()

async def transcribe(adapter,msg):
    """Return recognized text or None. Never store raw audio to disk."""
    global _LOCK
    from .message_receipt import typing_progress
    chat=str(msg.chat.id)
    lang=(getattr(msg.from_user,"language_code",None) or "en").lower().split("-")[0]
    failure={"nl":"Ik heb je spraakbericht ontvangen, maar kon het niet verstaan. Probeer een korter bericht (maximaal 2 minuten en 2 MB), of stuur tekst.",
             "fr":"J'ai reçu ton message vocal, mais je n'ai pas pu le transcrire. Essaie un message plus court (2 minutes et 2 Mo maximum), ou envoie du texte.",
             "en":"I received your voice message but couldn't transcribe it. Try a shorter message (up to 2 minutes and 2 MB), or send text."}
    proc=None
    try:
        if not allowed(msg.voice):
            raise ValueError("voice metadata exceeds limits")
        if _LOCK is None:
            _LOCK=asyncio.Lock()
        async with typing_progress(adapter,chat):
            # Bound concurrent local inference. Do not consume API quota.
            await asyncio.wait_for(_LOCK.acquire(),timeout=90)
            try:
                file=await asyncio.wait_for(msg.voice.get_file(),timeout=15)
                data=await asyncio.wait_for(file.download_as_bytearray(),timeout=25)
                if not 0<len(data)<=MAX_BYTES:
                    raise ValueError("voice download size")
                transcript=await transcribe_bytes(data)
                if not transcript:
                    raise ValueError("empty transcript")
                return transcript
            finally:
                _LOCK.release()
    except Exception as exc:
        LOG.warning("Local voice intake failed: %s",type(exc).__name__)
        try:
            await asyncio.wait_for(adapter.send(chat,failure.get(lang,failure["en"])),timeout=5)
        except Exception:
            pass
        return None

def candidates(route,founder):
    pairs=[
        ("            or type(msg.text) is not str or not msg.text.strip()\n",
         "            or (msg.voice is None and (type(msg.text) is not str or not msg.text.strip()))\n"),
        ("        enqueue(adapter, msg)\n",
         "        if msg.voice is not None:\n"
         "            from .voice_intake import transcribe\n"
         "            transcript = await transcribe(adapter, msg)\n"
         "            if transcript is not None:\n"
         "                enqueue(adapter, msg, text_override=transcript)\n"
         "        else:\n"
         "            enqueue(adapter, msg)\n"),
        ("    text = msg.text\n    is_start =",
         "    text = msg.text or ''\n    is_start ="),
        ("    await acknowledge(adapter, msg)\n    if is_start:",
         "    await acknowledge(adapter, msg)\n"
         "    if msg.voice is not None:\n"
         "        from .voice_intake import transcribe\n"
         "        transcript = await transcribe(adapter, msg)\n"
         "        if transcript is None or not authorize(adapter, source):\n"
         "            return\n"
         "        text = transcript\n"
         "    if is_start:"),
    ]
    fpairs=[
        ("def enqueue(adapter,msg):","def enqueue(adapter,msg, *, text_override=None):"),
        ('    text=msg.text\n    if text=="/start" or text.startswith("/start "):',
         '    text=msg.text if text_override is None else text_override\n'
         '    if text_override is None and (text=="/start" or text.startswith("/start ")):')
    ]
    if "voice_intake" in route or "text_override" in founder:
        raise RuntimeError("voice already present; no overwrite")
    for old,new in pairs:
        if route.count(old)!=1: raise RuntimeError("route anchor mismatch: "+old.splitlines()[0])
        route=route.replace(old,new,1)
    # Voice cannot enroll an unknown sender, even if a future client adds a text field.
    old="            if not text.startswith('/start '):"
    if route.count(old)!=1: raise RuntimeError("enrollment anchor mismatch")
    route=route.replace(old,"            if msg.voice is not None or not text.startswith('/start '):",1)
    for old,new in fpairs:
        if founder.count(old)!=1: raise RuntimeError("Founder anchor mismatch")
        founder=founder.replace(old,new,1)
    compile(route,"exclusive_dm.py","exec")
    compile(founder,"founder_conversation.py","exec")
    return route,founder

def self_test():
    from types import SimpleNamespace as N
    assert allowed(N(file_size=1000,duration=10))
    assert not allowed(N(file_size=None,duration=10))
    assert not allowed(N(file_size=MAX_BYTES+1,duration=10))
    assert not allowed(N(file_size=1000,duration=121))
    assert not allowed(N(file_size=1000,duration=0))
    assert not any("KEY" in key or "TOKEN" in key for key in worker_env())
    print("PASS: voice size/duration bounds and offline worker environment")

def install(base,service,backup_root,user):
    import stat,subprocess,tempfile,time
    if os.geteuid()!=0: raise PermissionError("root required")
    base=Path(base)
    stt=base.resolve().parents[3]/"stt"
    route,founder,helper=(base/n for n in ("exclusive_dm.py","founder_conversation.py","voice_intake.py"))
    if helper.exists() or helper.is_symlink(): raise RuntimeError("voice helper exists; no overwrite")
    if not (base/"message_receipt.py").is_file(): raise RuntimeError("receipt patch missing")
    originals={}
    for p in (route,founder):
        s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=0 or s.st_mode&0o022:
            raise PermissionError("unexpected source ownership")
        originals[p]=(p.read_bytes(),s)
    r,f=candidates(originals[route][0].decode(),originals[founder][0].decode())
    source=Path(__file__).read_bytes()
    compile(source,str(helper),"exec")
    subprocess.run(["runuser","-u",user,"--","env","-i",
                    *[k+"="+v for k,v in worker_env().items()],
                    str(stt/"bin/python"),"-c",WORKER,str(stt/"models"),"probe"],
                   check=True,timeout=90,cwd="/")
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
    def atomic(p,data,uid=0,gid=0,mode=0o644):
        fd,tmp=tempfile.mkstemp(dir=p.parent,prefix=".voice-")
        try:
            with os.fdopen(fd,"wb") as out:
                out.write(data);os.fchown(out.fileno(),uid,gid);os.fchmod(out.fileno(),mode)
            os.replace(tmp,p)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
    ready()
    backup=Path(tempfile.mkdtemp(prefix="voice-",dir=backup_root))
    backup.chmod(0o700)
    for p,(data,s) in originals.items(): (backup/p.name).write_bytes(data)
    try:
        run("stop")
        atomic(helper,source)
        for p,value in ((route,r),(founder,f)):
            s=originals[p][1]
            atomic(p,value.encode(),s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode))
        run("start");ready()
    except BaseException:
        subprocess.run(["systemctl","stop",service],check=False)
        for p,(data,s) in originals.items():
            atomic(p,data,s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode))
        helper.unlink(missing_ok=True)
        subprocess.run(["systemctl","start",service],check=False)
        print("Previous receipt-enabled source restored. Backup:",backup)
        raise
    print("PASS: voice intake installed; receipt-enabled gateway active")
    print("Backup:",backup)
    print("Live voice recognition, role separation, text regression and concurrent ingress require validation.")

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install",action="store_true")
    p.add_argument("--base")
    p.add_argument("--service")
    p.add_argument("--backup-root")
    p.add_argument("--user")
    a=p.parse_args()
    self_test()
    if a.install:
        if not all((a.base,a.service,a.backup_root,a.user)): p.error("explicit instance arguments required")
        install(a.base,a.service,a.backup_root,a.user)
