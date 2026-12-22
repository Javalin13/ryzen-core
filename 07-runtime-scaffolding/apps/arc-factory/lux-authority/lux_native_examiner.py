"""Review-only native terminal proof core. No dispatch, Git or signing.

The caller must separately authenticate admission, current canonical Git,
live route/fences, and trusted evidence custody. SQLite records alone do
not defeat a writer with the same UID. Never issue a grant from this proof
alone. The reviewed expected command/arguments/output are trusted inputs,
not values selected from the observed transcript.
"""
from dataclasses import dataclass
import hashlib
import json
import re

MAX_RECORDS = 32
MAX_JSON = 262144
MAX_OUTPUT = 16384
MAX_LINEAGE = 64


class EvidenceRefused(ValueError):
    pass


def need(ok, reason):
    if not ok:
        raise EvidenceRefused(reason)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def nonfinite(_):
    raise EvidenceRefused("nonfinite JSON value")


def parse(raw):
    need(type(raw) is str and 0 < len(raw) <= MAX_JSON, "invalid record size")
    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite)
    except (ValueError, RecursionError, TypeError) as exc:
        raise EvidenceRefused("invalid JSON record") from None


def arguments_sha256(args):
    need(type(args) is dict, "arguments must be a JSON object")
    try:
        encoded = json.dumps(args, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False)
    except (ValueError, TypeError, RecursionError):
        raise EvidenceRefused("invalid arguments") from None
    return sha(encoded)


@dataclass(frozen=True)
class ReviewedProbe:
    marker: str
    command_sha256: str
    arguments_sha256: str
    output: str

    def __post_init__(self):
        need(type(self.marker) is str and re.fullmatch(r"[A-Z0-9_:-]{8,80}", self.marker) is not None,
             "invalid probe marker")
        need(all(type(v) is str and re.fullmatch(r"[a-f0-9]{64}", v) is not None
                 for v in (self.command_sha256, self.arguments_sha256)), "reviewed digest required")
        need(type(self.output) is str and 0 < len(self.output) <= MAX_OUTPUT
             and self.output.splitlines()[0] == self.marker
             and self.output.splitlines().count(self.marker) == 1, "invalid reviewed output")


def lineage(db, child, target):
    """Follow a unique persisted parent chain; refuse cycles or missing rows."""
    need(all(type(s) is str and 0 < len(s) <= 256 for s in (child, target)),
         "invalid session identity")
    seen = set()
    for _ in range(MAX_LINEAGE):
        need(child not in seen, "cyclic session lineage")
        seen.add(child)
        rows = db.execute("SELECT parent_session_id FROM sessions WHERE id=? LIMIT 2", (child,)).fetchall()
        need(len(rows) == 1, "session lineage missing or ambiguous")
        if child == target:
            return
        child = rows[0][0]
        need(type(child) is str and 0 < len(child) <= 256, "target admission not in lineage")
    raise EvidenceRefused("session lineage exceeds review budget")


def verify_terminal(db, target_session_id, reviewed, *, after_message_id=None):
    """Return minimal hashes from one exact successful terminal record.

    Requires an already-open query-only transaction and a target session
    derived by an independent admission examiner. Never opens a database,
    executes a command, modifies state or accepts a signature.
    """
    need(isinstance(reviewed, ReviewedProbe), "reviewed exact probe required")
    need(after_message_id is None or type(after_message_id) is int
         and 0 <= after_message_id < 2**53, "invalid native claim transcript boundary")
    need(db.in_transaction and db.execute("PRAGMA query_only").fetchone() == (1,),
         "query-only snapshot required")
    rows = db.execute("""SELECT id,session_id,tool_call_id,
        CASE WHEN length(content)<=? THEN content END
        FROM messages WHERE role='tool' AND tool_name='terminal'
        AND instr(content,?)>0 ORDER BY id LIMIT ?""",
        (MAX_JSON, reviewed.marker, MAX_RECORDS + 1)).fetchall()
    # A unique, mission-specific marker must identify just one tool result;
    # reject duplicate attempts, even if one claims success.
    need(len(rows) == 1, "terminal probe result not unique")
    msg, sid, call_id, raw_result = rows[0]
    need(type(msg) is int and 0 < msg < 2**53 and type(call_id) is str
         and 0 < len(call_id) <= 256, "invalid tool record identity")
    need(after_message_id is None or msg > after_message_id, "tool result predates native claim")
    result = parse(raw_result)
    need(type(result) is dict and type(result.get("exit_code")) is int
         and result["exit_code"] == 0 and result.get("output") == reviewed.output,
         "terminal outcome differs from exact reviewed probe")
    lineage(db, sid, target_session_id)
    calls = db.execute("""SELECT id, CASE WHEN length(tool_calls)<=? THEN tool_calls END
        FROM messages WHERE session_id=? AND role='assistant' AND id<?
        AND instr(tool_calls,?)>0 ORDER BY id LIMIT ?""",
        (MAX_JSON, sid, msg, call_id, MAX_RECORDS + 1)).fetchall()
    need(0 < len(calls) <= MAX_RECORDS, "originating call search not bounded")
    matches = []
    for (origin_id, raw) in calls:
        data = parse(raw)
        need(type(data) is list and all(type(item) is dict for item in data),
             "invalid assistant calls")
        matches.extend((origin_id, raw, item) for item in data if item.get("id") == call_id)
    need(len(matches) == 1, "originating call not unique")
    origin_id, raw_call, item = matches[0]
    need(type(origin_id) is int and (after_message_id is None or origin_id > after_message_id),
         "originating tool call predates native claim")
    function = item.get("function")
    need(type(function) is dict and function.get("name") == "terminal",
         "originating function differs")
    args = function.get("arguments")
    if type(args) is str:
        args = parse(args)
    need(type(args) is dict and type(args.get("command")) is str
         and sha(args["command"]) == reviewed.command_sha256
         and arguments_sha256(args) == reviewed.arguments_sha256,
         "terminal command or arguments differ")
    return {"tool_message_id": msg, "tool_call_sha256": sha(raw_call),
            "command_sha256": reviewed.command_sha256,
            "tool_result_sha256": sha(raw_result)}

