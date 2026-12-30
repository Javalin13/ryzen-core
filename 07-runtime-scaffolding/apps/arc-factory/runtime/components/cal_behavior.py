"""Read-only, versioned shared CAL behavioral recall; no runtime installation or private state."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

CAL_EVENTS = frozenset({"related_task", "execution_failure", "blocked_route",
                        "correction_proposed", "completion_claim", "verified_lesson"})
CAL_ROLES = frozenset({"arc", "prime", "factory", "lux"})
CAL_CATALOG_KEYS = frozenset({"schema_version", "lesson_id", "lesson_version",
                            "classification", "source", "scope", "authority_granted",
                            "live_adoption_verified", "rules", "roles"})
CAL_CLASSIFICATION = "founder_directed_behavior_live_adoption_unverified"
# Reviewed content pin: changing the shared lesson requires a reviewed source revision.
CAL_CONTENT_PINS = {("CAL-2026-12-29-V665L-ADAPTIVE-EXECUTION", 1): "c316829759fc26b9fd67e62433910647de73e1ed2a72d991d1ecfda2ed10eb23"}


def validate_catalog(catalog):
    """Reject malformed or overclaimed shared artifacts before recall or packaging."""
    if not isinstance(catalog, dict) or set(catalog) != CAL_CATALOG_KEYS:
        raise ValueError("invalid CAL catalog fields")
    if type(catalog["schema_version"]) is not int or catalog["schema_version"] != 1:
        raise ValueError("unsupported CAL schema")
    if not isinstance(catalog["lesson_id"], str) or re.fullmatch(r"CAL-[A-Z0-9-]{1,100}", catalog["lesson_id"]) is None:
        raise ValueError("invalid CAL lesson ID")
    if type(catalog["lesson_version"]) is not int or catalog["lesson_version"] < 1:
        raise ValueError("invalid CAL lesson version")
    if (catalog["classification"] != CAL_CLASSIFICATION
            or catalog["scope"] != "shared_generalized_behavior_only"
            or catalog["authority_granted"] is not False
            or catalog["live_adoption_verified"] is not False):
        raise ValueError("CAL behavioral catalog cannot grant authority or claim adoption")
    if not isinstance(catalog["source"], str) or re.fullmatch(
            r"https://github\.com/Javalin13/ryzen-continuity/blob/[0-9a-f]{40}/10-lessons-learned/[A-Za-z0-9.-]+\.md",
            catalog["source"]) is None:
        raise ValueError("CAL source must pin the reviewed continuity record")
    rules, roles = catalog["rules"], catalog["roles"]
    if not isinstance(rules, dict) or set(rules) != CAL_EVENTS:
        raise ValueError("invalid CAL event inventory")
    if not isinstance(roles, dict) or set(roles) != CAL_ROLES:
        raise ValueError("invalid CAL role inventory")
    def valid_text(value):
        return isinstance(value, str) and 0 < len(value.strip()) <= 750 and "\x00" not in value
    for rule in rules.values():
        if not isinstance(rule, dict) or set(rule) != {"action", "evidence"} or not all(
                valid_text(value) for value in rule.values()):
            raise ValueError("invalid CAL action or evidence")
    if not all(valid_text(value) for value in roles.values()):
        raise ValueError("invalid CAL role guidance")
    pin = CAL_CONTENT_PINS.get((catalog["lesson_id"], catalog["lesson_version"]))
    actual = hashlib.sha256(json.dumps(catalog, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":")).encode("utf-8")).hexdigest()
    if pin != actual:
        raise ValueError("CAL behavioral catalog does not match reviewed content pin")
    return catalog


def load_catalog(path):
    """Read only the caller's reviewed source artifact; never consult private runtime state."""
    with Path(path).open("rb") as stream:
        raw = stream.read(32769)
    if len(raw) > 32768:
        raise ValueError("CAL catalog exceeds bound")
    def unique_fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate CAL catalog key")
            result[key] = value
        return result
    return validate_catalog(json.loads(raw, object_pairs_hook=unique_fields))


def recall_behavior(catalog, *, event, role):
    """Return one applicable rule, not a history dump or execution permission."""
    validate_catalog(catalog)
    if not isinstance(role, str) or role not in CAL_ROLES:
        raise ValueError("unknown CAL role")
    if event == "ordinary_task":
        return {"matched": False, "event": event, "authority_granted": False}
    if not isinstance(event, str) or event not in CAL_EVENTS:
        raise ValueError("unknown CAL event")
    rule = catalog["rules"][event]
    return {
        "matched": True, "event": event, "role": role,
        "lesson_id": catalog["lesson_id"], "lesson_version": catalog["lesson_version"],
        "source": catalog["source"], "classification": catalog["classification"],
        "action": rule["action"], "required_evidence": rule["evidence"],
        "role_action": catalog["roles"][role], "authority_granted": False,
        "live_adoption_verified": False
    }


def main(argv=None):
    """Read only the catalog shipped alongside this component; report malformed input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True, choices=sorted(CAL_EVENTS | {"ordinary_task"}))
    parser.add_argument("--role", required=True, choices=sorted(CAL_ROLES))
    args = parser.parse_args(argv)
    try:
        catalog = load_catalog(Path(__file__).resolve().parents[1] / "cal-behavior.json")
        print(json.dumps(recall_behavior(catalog, event=args.event, role=args.role),
                         ensure_ascii=False, sort_keys=True))
    except (OSError, ValueError, UnicodeError) as error:
        print("CAL recall unavailable: " + type(error).__name__, file=sys.stderr)
        return 2
    return 0
