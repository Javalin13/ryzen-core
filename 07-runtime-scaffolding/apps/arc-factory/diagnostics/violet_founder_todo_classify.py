#!/usr/bin/env python3
"""One-time VIOLET Founder synthetic todo diagnostic. No raw content output."""
import json
import os
import pwd
import sqlite3
from pathlib import Path

MARKER = "RYZ3N-AUTO-VAL-001"
TITLE = "RYZ3N Autonomy Validation"
DB = Path("/var/lib/violet/founder-conversation/state.db")
NAMES = ("todo_list", "todo")


def decode(value):
    return json.loads(value) if isinstance(value, str) else value


def operation(args):
    if not isinstance(args, dict):
        return "unclassified"
    if "todos" not in args or args["todos"] is None:
        return "read"
    if not isinstance(args["todos"], list):
        return "invalid"
    if args.get("merge") is True:
        return "merge"
    return "empty_replace" if not args["todos"] else "replace"


def classify(calls, call_id):
    if not isinstance(calls, list) or not call_id:
        return "unclassified"
    for call in calls:
        if not isinstance(call, dict) or call.get("id") != call_id:
            continue
        fn = call.get("function") or {}
        args = decode(fn.get("arguments"))
        if fn.get("name") in NAMES:
            return operation(args)
        if fn.get("name") == "tool_call" and isinstance(args, dict):
            inner = args.get("calls")
            if isinstance(inner, list):
                matches = [x for x in inner if isinstance(x, dict) and x.get("name") in NAMES]
                if len(inner) == 1 and len(matches) == 1:
                    return operation(decode(matches[0].get("arguments")))
    return "unclassified"


def inspect(con):
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only=ON")
    rows = con.execute("""
        SELECT id, session_id, tool_call_id, content FROM messages
        WHERE role='tool' AND tool_name IN ('todo_list','todo')
          AND (instr(content,?)>0 OR instr(content,?)>0)
        ORDER BY id DESC LIMIT 20
    """, (MARKER, TITLE)).fetchall()
    initial = []
    for row in rows:
        result = decode(row["content"])
        if result.get("revision") == 1 and len(result.get("todos", [])) == 4:
            initial.append(row)
    if len(initial) != 1:
        raise ValueError("fixture not unique")
    first = initial[0]
    follow = con.execute("""
        SELECT id, session_id, tool_call_id, content FROM messages
        WHERE session_id=? AND id>? AND role='tool'
          AND tool_name IN ('todo_list','todo')
        ORDER BY id LIMIT 1
    """, (first["session_id"], first["id"])).fetchone()
    if follow is None:
        raise ValueError("follow-up missing")
    result = decode(follow["content"])
    if result.get("revision") != 2 or result.get("todos") != []:
        raise ValueError("follow-up does not match fixture")
    for row in (first, follow):
        prior = con.execute("""
            SELECT tool_calls FROM messages
            WHERE session_id=? AND id<? AND role='assistant'
            ORDER BY id DESC LIMIT 1
        """, (row["session_id"], row["id"])).fetchone()
        op = classify(decode(prior["tool_calls"]), row["tool_call_id"]) if prior else "unclassified"
        data = decode(row["content"])
        print("revision=%d items=%d operation=%s" % (data["revision"], len(data["todos"]), op))
    print("READ_ONLY_CLASSIFICATION_COMPLETE")


def selftest():
    assert operation({}) == "read"
    assert operation({"todos": []}) == "empty_replace"
    assert operation({"todos": [], "merge": True}) == "merge"
    assert operation({"todos": [{"id": "test"}]}) == "replace"
    call = {"id": "x", "function": {"name": "todo_list", "arguments": "{}"}}
    assert classify([call], "x") == "read"
    assert classify([call], "other") == "unclassified"
    print("CLASSIFIER_SELFTEST_PASS")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    elif sys.argv[1:]:
        raise SystemExit("BLOCKED: unsupported arguments")
    else:
        try:
            if os.geteuid() != pwd.getpwnam("violet").pw_uid or os.geteuid() == 0:
                raise PermissionError()
            if DB.resolve() != DB or not DB.is_file() or DB.stat().st_uid != os.geteuid():
                raise PermissionError()
            with sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as con:
                inspect(con)
        except Exception as exc:
            print("BLOCKED:", type(exc).__name__)
            raise SystemExit(1)
