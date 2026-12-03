"""Private Founder lane, using the existing native Hermes CLI in a separate profile."""
import asyncio
import logging
import os
import subprocess
import signal
from pathlib import Path

HOME=Path("/var/lib/violet/founder-conversation")
_LOCK=None
_TASKS=set()
LOG=logging.getLogger(__name__)

async def _reply(text):
    key=os.environ.get("NVIDIA_API_KEY")
    if not key:
        raise RuntimeError("model credential unavailable")
    if not HOME.is_dir():
        raise RuntimeError("Founder profile unavailable")
    # No inherited Owner profile, Telegram credential, bridge key, or private chat in argv.
    env={"HOME":str(HOME),"HERMES_HOME":str(HOME),"PATH":"/opt/violet/hermes/bin:/usr/bin:/bin",
         "NVIDIA_API_KEY":key,"LANG":"C.UTF-8","PYTHONNOUSERSITE":"1","HERMES_SHARED_AUTH_DIR":str(HOME/"shared"),"HERMES_OPTIONAL_MCPS":'/opt/violet/reviewed-mcp-catalog'}
    prompt="Bericht van de geverifieerde Founder in zijn afzonderlijke gesprek:\\n"+text
    args=["/opt/violet/hermes/bin/hermes","chat","--query-file","-","--oneshot","-Q","-t","todo,ryz3n_supervision,connections"]
    marker=HOME/".founder-session-started"
    if marker.exists():
        args+=["--resume","latest"]
    async def invoke(argv):
        # Preserve the native CLI, but let the owning asyncio task cancel it.
        # Shield spawn and pipe draining so cancellation cannot orphan the child.
        spawn=asyncio.create_task(asyncio.create_subprocess_exec(
            *argv,cwd=HOME,env=env,stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,
            start_new_session=True))
        process=None
        exchange=None
        try:
            process=await asyncio.shield(spawn)
            exchange=asyncio.create_task(process.communicate(prompt.encode("utf-8")))
            stdout,stderr=await asyncio.shield(exchange)
        except asyncio.CancelledError:
            async def cleanup():
                child=process if process is not None else await spawn
                try:
                    os.killpg(child.pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass
                if exchange is None:
                    await child.communicate()
                else:
                    await exchange
                await child.wait()
            closing=asyncio.create_task(cleanup())
            while not closing.done():
                try:
                    await asyncio.shield(closing)
                except asyncio.CancelledError:
                    continue
            closing.result()
            raise
        return subprocess.CompletedProcess(argv,process.returncode,
                                           stdout.decode("utf-8",errors="replace"),
                                           stderr.decode("utf-8",errors="replace"))
    result=await invoke(args)
    if (result.returncode!=0 and "--resume" in args
            and "Resume retains gateway session policy; creation overrides are unsupported on resume." in result.stderr
            and "--toolsets" in result.stderr):
        # Hermes freezes tools on session creation. Refusal occurs before the query is sent.
        # Start a new session under the new policy without deleting the old transcript.
        LOG.info("Founder session policy migration: retained old history; creating new tool-enabled session")
        result=await invoke(args[:-2])
    if result.returncode!=0 or not result.stdout.strip():
        err=result.stderr.lower()
        category=next((label for needle,label in (
            ("resume retains gateway session policy","resume_policy"),
            ("no previous cli session","resume_missing"),
            ("unknown toolset","toolset_unknown"),
            ("gateway connection/read failed","gateway_connection"),
            ("permission denied","permission"),
            ("rate limit","provider_rate_limit"),
            ("unauthorized","provider_authorization"),
            ("unrecognized arguments","cli_arguments"),
            ("credentials or agent init failed","agent_init"),
        ) if needle in err),"unclassified")
        LOG.warning("Founder native inference failed (exit=%s category=%s)",result.returncode,category)
        raise RuntimeError("native conversation unavailable")
    marker.touch(mode=0o600,exist_ok=True)
    answer=result.stdout.strip()
    for secret in (key,os.environ.get("TELEGRAM_BOT_TOKEN")):
        if secret:
            answer=answer.replace(secret,"[REDACTED]")
    return answer

async def _conversation(adapter,chat,text,*,media_msg=None):
    global _LOCK
    if _LOCK is None:
        _LOCK=asyncio.Lock()
    from .message_receipt import typing_progress
    async with _LOCK, typing_progress(adapter, chat):
        if media_msg is not None:
            from .video_intake import analyze
            text=await analyze(adapter,media_msg,show_typing=False)
            if text is None: return
        try:
            answer=await _reply(text)
        except Exception as exc:
            LOG.warning("Founder conversation error: %s",type(exc).__name__)
            answer="Ik kon mijn native gesprek nu niet voltooien. PRIME kan mijn runtime controleren; je bericht is niet als antwoord verwerkt."
        try:
            result=await adapter.send(chat,answer)
            if not result.success:
                LOG.warning("Founder response delivery unsuccessful")
        except Exception as exc:
            LOG.warning("Founder delivery error: %s",type(exc).__name__)


async def _stop_founder_tasks(adapter, chat, tasks):
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    await adapter.send(chat, "De lopende opdrachten zijn gestopt.")

def enqueue(adapter,msg, *, text_override=None):
    # The caller is the exact private Telegram sender already verified against tester.id.
    text=msg.text if text_override is None else text_override
    if text_override is None and text.strip() == "/stop":
        tasks = tuple(t for t in _TASKS if not t.done())
        for task in tasks:
            task.cancel()
        asyncio.create_task(
            _stop_founder_tasks(adapter, str(msg.chat.id), tasks)
        )
        return

    if text_override is None and (text=="/start" or text.startswith("/start ")):
        text="Begroet mij natuurlijk als je Founder."
    task=asyncio.create_task(_conversation(adapter,str(msg.chat.id),text))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


async def enqueue_video(adapter,msg):
    # Same previously admitted Founder lane and task lifecycle; no additional agent.
    from collections import OrderedDict
    from .message_receipt import receipt_language
    key=(str(msg.chat.id),str(msg.message_id))
    seen=adapter.__dict__.setdefault("_arc_video_seen",OrderedDict())
    if key in seen: return
    if len(_TASKS)>=4:
        lang=receipt_language(msg)
        notice={"nl":"Ik heb nog video's of berichten in verwerking. Stuur deze video opnieuw zodra die klaar zijn.",
                "fr":"Je traite encore d'autres messages. Renvoie cette vidéo lorsqu'ils sont terminés.",
                "en":"I'm still processing other messages. Please resend this video when they're done."}
        try:
            await asyncio.wait_for(adapter.send(key[0],notice.get(lang,notice["en"])),timeout=2)
        except Exception:
            pass
        return
    seen[key]=None
    if len(seen)>4096: seen.popitem(last=False)
    task=asyncio.create_task(_conversation(adapter,key[0],None,media_msg=msg))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
