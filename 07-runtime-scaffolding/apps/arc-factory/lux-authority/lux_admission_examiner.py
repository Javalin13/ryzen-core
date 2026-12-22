"""Partial review-only admission verifier: exact native automation identity.

The installed Hermes source observed on 2026-12-22 constructs identity as
json.dumps([producer,key,request_id], separators=(',',':')). The expected
route key and mission come from a trusted native authority observer, not the
record under examination. This proves an identity binding only; it does not
verify the native request digest, admission writer, or evidence custody.
"""
import json
import re
from lux_native_examiner import need, parse, sha


def reviewed_automation_identity(route_key, cycle):
    need(type(route_key) is str and 0 < len(route_key) <= 1024,
         "reviewed route key required")
    need(type(cycle) is str and re.fullmatch(r"mission-[a-f0-9]{32}",cycle) is not None,
         "exact reviewed cycle required")
    return json.dumps(["ryz3n-autowake",route_key,cycle],separators=(",",":"))


def verify_automation_identity(raw_payload, *, route_key, cycle):
    """Match the exact installed producer identity; emit only its digest.

    No admission or production authority is established. The caller must
    separately authenticate the native admission, payload digest, current
    route/fences, terminal evidence and canonical receipt.
    """
    payload=parse(raw_payload)
    need(type(payload) is dict,"invalid admission payload")
    native=payload.get("native_text_v1")
    need(type(native) is dict,"native envelope required")
    automation=native.get("automation")
    need(type(automation) is dict,"native automation identity required")
    expected=reviewed_automation_identity(route_key,cycle)
    need(type(automation.get("identity")) is str and automation["identity"]==expected,
         "native automation identity differs")
    return sha(expected)
