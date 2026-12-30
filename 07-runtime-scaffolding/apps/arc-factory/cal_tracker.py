"""CAL tracker — scoped local causal experience and durable retrieval.

This is the existing R05/M02 tracker, generalized for eligible ARC source
packages. Historical VIOLET mission-specific guidance remains in Git history;
it is not a current task, a universal mission directive, or runtime authority.
Records are local evidence assertions; only independent review can qualify
portable learning. No private state is copied to Factory packages.
"""


import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
import re
import stat
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

# No filesystem work at import. A root caller must explicitly select an authorized
# state file; never implicitly operate on a shared system-wide knowledge base.
_CAL_CONSTRAINTS = {
    "max_entries": 1000,
    "require_verified_cause": True,
    "require_corrective_action": True,
    "require_observed_outcome": True,
    "no_narrative_recaps": True,
    "no_health_demos": True,
    "blocker_reporting_required": True,
    "publish_partial_verified": True,
    "founder_terminal_required": True,
}
_MAX_FILE = 32 * 1024 * 1024
_MAX_TEXT = 16384
_FIELDS = ("entry_id", "timestamp", "verified_cause", "corrective_action",
           "observed_outcome", "reusable_lesson", "lux_review_status",
           "factory_inheritance_eligible", "confidence")
_METADATA = frozenset({"reusable_lesson", "lux_review_status",
                       "factory_inheritance_eligible", "confidence"})


def _now():
    return datetime.now(timezone.utc).isoformat()


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > _MAX_TEXT:
        raise ValueError(f"{label} must be nonempty bounded text")
    return value


def _confidence(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("confidence must be a number")
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("confidence must be within [0,1]")
    return value


def _id(cause, action, outcome):
    # JSON framing prevents concatenation ambiguity. Existing IDs are preserved.
    material = json.dumps([cause, action, outcome], ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(material).hexdigest()[:16]


class CALEntry:
    """One local evidence record. Review fields are metadata, not authority."""
    __slots__ = _FIELDS

    def __init__(self, verified_cause, corrective_action, observed_outcome,
                 reusable_lesson=None, lux_review_status="pending",
                 factory_inheritance_eligible=False, confidence=0.5):
        self.verified_cause = _text(verified_cause, "verified_cause")
        self.corrective_action = _text(corrective_action, "corrective_action")
        self.observed_outcome = _text(observed_outcome, "observed_outcome")
        self.entry_id = _id(self.verified_cause, self.corrective_action, self.observed_outcome)
        self.timestamp = _now()
        self.reusable_lesson = _text(reusable_lesson if reusable_lesson is not None
                                     else f"Lesson_{self.entry_id}", "reusable_lesson")
        self.lux_review_status = _text(lux_review_status, "lux_review_status")
        if type(factory_inheritance_eligible) is not bool:
            raise ValueError("factory_inheritance_eligible must be boolean")
        self.factory_inheritance_eligible = factory_inheritance_eligible
        self.confidence = _confidence(confidence)

    def to_dict(self):
        return {name: getattr(self, name) for name in _FIELDS}

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or set(data) != set(_FIELDS):
            raise ValueError("invalid CAL entry fields; original state retained")
        entry = cls(**{name: data[name] for name in _FIELDS[2:]})
        if not isinstance(data["entry_id"], str) or not re.fullmatch(r"[a-f0-9]{16}", data["entry_id"]):
            raise ValueError("invalid CAL entry ID")
        timestamp = data["timestamp"]
        if not isinstance(timestamp, str) or datetime.fromisoformat(timestamp).tzinfo is None:
            raise ValueError("invalid CAL timestamp")
        entry.entry_id = data["entry_id"]
        entry.timestamp = timestamp
        return entry


def _state_path(state_path=None):
    value = state_path if state_path is not None else os.environ.get("RYZ3N_CAL_KB_PATH")
    if value is None:
        if os.geteuid() == 0:
            raise PermissionError("root requires an explicit authorized --state path")
        value = Path.home() / ".ryz3n" / "cal_kb"
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts or path.name in ("", "."):
        raise ValueError("CAL state must be an absolute file path")
    return path


@contextlib.contextmanager
def _directory(path, *, create=False):
    """Use only the owning account's directory; never chmod a parent."""
    parent = path.parent
    if parent.resolve(strict=False) != parent:
        raise PermissionError("CAL state directory may not traverse symlinks")
    if create:
        # Only create the final dedicated directory; no implicit recursive mkdir.
        parent.mkdir(mode=0o700, exist_ok=True)
    if parent.resolve(strict=True) != parent:
        raise PermissionError("CAL state directory may not traverse symlinks")
    fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o022:
            raise PermissionError("CAL state directory must be owned and not group/other writable")
        yield fd
    finally:
        os.close(fd)


def _private_file(fd):
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) & 0o077):
        raise PermissionError("CAL file must be private, regular, owned and singly linked")


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate CAL JSON key")
        result[key] = value
    return result


def _read(fd, name):
    """Read legacy list or existing writer envelope; never reset corrupt state."""
    try:
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                         dir_fd=fd)
    except FileNotFoundError:
        return {}
    with os.fdopen(handle, "rb") as stream:
        _private_file(stream.fileno())
        raw = stream.read(_MAX_FILE + 1)
    if len(raw) > _MAX_FILE:
        raise ValueError("CAL state exceeds bounded size")
    document = json.loads(raw, object_pairs_hook=_unique_fields)
    if isinstance(document, list):
        records = document
    elif isinstance(document, dict) and set(document) == {"export_timestamp", "total_entries", "entries"}:
        records = document["entries"]
        if (not isinstance(records, list) or type(document["total_entries"]) is not int
                or document["total_entries"] != len(records)):
            raise ValueError("CAL envelope count mismatch")
    else:
        raise ValueError("unsupported CAL state shape; original state retained")
    if len(records) > _CAL_CONSTRAINTS["max_entries"]:
        raise ValueError("too many CAL records")
    result = {}
    for record in records:
        entry = CALEntry.from_dict(record)
        if entry.entry_id in result:
            raise ValueError("duplicate CAL entry ID")
        result[entry.entry_id] = entry
    return result


def _load(state_path=None):
    path = _state_path(state_path)
    try:
        with _directory(path) as fd:
            return _read(fd, path.name)
    except FileNotFoundError:
        # Only a genuinely absent directory/file is empty, not malformed or denied.
        return {}


def _envelope(entries):
    return {"export_timestamp": _now(), "total_entries": len(entries),
            "entries": [entry.to_dict() for entry in entries.values()]}


def _write(fd, name, entries, *, exclusive=False):
    # Atomic replacement after fsync; no partial successful write and no broad chmod.
    payload = (json.dumps(_envelope(entries), indent=2, ensure_ascii=False, allow_nan=False)
               + "\n").encode("utf-8")
    if len(payload) > _MAX_FILE:
        raise ValueError("CAL state exceeds bounded size")
    temporary = ".cal-tmp-" + uuid.uuid4().hex
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if exclusive:
            # Atomically publish to a new export name without overwriting any file.
            os.link(temporary, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
            os.unlink(temporary, dir_fd=fd)
        else:
            os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:
            os.unlink(temporary, dir_fd=fd)
        except FileNotFoundError:
            pass


@contextlib.contextmanager
def _transaction(state_path=None):
    """Serialize cooperating writers; reread current disk state under the lock."""
    path = _state_path(state_path)
    with _directory(path, create=True) as fd:
        lock = os.open(path.name + ".lock",
                       os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                       0o600, dir_fd=fd)
        try:
            _private_file(lock)
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield fd, path.name, _read(fd, path.name)
        finally:
            os.close(lock)


def add_entry(verified_cause, corrective_action, observed_outcome,
              reusable_lesson=None, lux_review_status="pending",
              factory_inheritance_eligible=False, confidence=0.5, *, state_path=None):
    """Durably add a record; exact duplicate preserves the existing timestamp and review."""
    try:
        entry = CALEntry(verified_cause, corrective_action, observed_outcome,
                         reusable_lesson, lux_review_status, factory_inheritance_eligible, confidence)
        # Learning metadata is not authenticated independent approval. New local
        # records must be pending; promotion happens through separate review.
        if entry.factory_inheritance_eligible or entry.lux_review_status != "pending":
            raise ValueError("new local CAL evidence must be pending, not Factory-promoted")
        with _transaction(state_path) as (fd, name, entries):
            triple = (entry.verified_cause, entry.corrective_action, entry.observed_outcome)
            for existing in entries.values():
                if triple == (existing.verified_cause, existing.corrective_action, existing.observed_outcome):
                    return existing, None
            if entry.entry_id in entries:
                raise ValueError("CAL entry ID collision")
            if len(entries) >= _CAL_CONSTRAINTS["max_entries"]:
                raise ValueError("maximum CAL entries reached")
            entries[entry.entry_id] = entry
            _write(fd, name, entries)
        return entry, None
    except (OSError, ValueError, TypeError) as error:
        return None, f"CAL write failed or unconfirmed: {type(error).__name__}: {error}"


def get_entry(entry_id, *, state_path=None):
    return _load(state_path).get(entry_id)


def get_all_entries(*, state_path=None):
    return sorted(_load(state_path).values(),
                  key=lambda e: datetime.fromisoformat(e.timestamp), reverse=True)


def find_entries(query, *, state_path=None, limit=5):
    """Bounded lexical recall in the selected private state, not semantic proof."""
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("CAL search limit must be within 1..10")
    if not isinstance(query, str) or not query.strip() or len(query) > 500:
        raise ValueError("CAL search requires bounded query text")
    words = set(re.findall(r"[^\W_]+", query.casefold()))
    if not words:
        return []
    matches = []
    for entry in get_all_entries(state_path=state_path):
        # Prioritize the actual failure and reusable lesson over generic action/outcome.
        cause = set(re.findall(r"[^\W_]+", entry.verified_cause.casefold()))
        lesson = set(re.findall(r"[^\W_]+", entry.reusable_lesson.casefold()))
        score = 2 * len(words & cause) + len(words & lesson)
        if score:
            matches.append((score, entry))
    matches.sort(key=lambda item: (item[0], datetime.fromisoformat(item[1].timestamp)),
                 reverse=True)
    return [{"entry_id": entry.entry_id, "timestamp": entry.timestamp, "match_score": score,
             "verified_cause": entry.verified_cause[:500], "reusable_lesson": entry.reusable_lesson[:500],
             "lux_review_status": entry.lux_review_status,
             "authority_granted": False} for score, entry in matches[:limit]]


def update_entry(entry_id, *, state_path=None, **updates):
    """Update local lesson metadata only; never alter evidence identity or self-promote."""
    try:
        if not updates or not set(updates) <= _METADATA:
            raise ValueError("CAL update may only change lesson metadata")
        if ("factory_inheritance_eligible" in updates
                and updates["factory_inheritance_eligible"] is not False):
            raise ValueError("local update cannot promote Factory inheritance")
        if "lux_review_status" in updates and updates["lux_review_status"] != "pending":
            raise ValueError("local update cannot claim independent review")
        with _transaction(state_path) as (fd, name, entries):
            if entry_id not in entries:
                return None, "entry not found"
            data = entries[entry_id].to_dict()
            if data["lux_review_status"] != "pending" or data["factory_inheritance_eligible"]:
                raise ValueError("reviewed lesson must be superseded, not edited locally")
            data.update(updates)
            entry = CALEntry.from_dict(data)
            entries[entry_id] = entry
            _write(fd, name, entries)
        return entry, None
    except (OSError, ValueError, TypeError) as error:
        return None, f"CAL update failed or unconfirmed: {type(error).__name__}: {error}"


def remove_entry(entry_id, *, state_path=None):
    """Explicit local removal; preserve all other evidence. Errors are visible."""
    with _transaction(state_path) as (fd, name, entries):
        if entry_id not in entries:
            return False
        del entries[entry_id]
        _write(fd, name, entries)
    return True


def check_constraints(*, state_path=None):
    # Loading validates shape, count, identity, timestamps and required nonempty fields.
    try:
        _load(state_path)
    except (OSError, ValueError, TypeError) as error:
        return [f"CAL state unavailable or invalid: {type(error).__name__}: {error}"]
    return []


def export_cal_kb(export_path=None, *, state_path=None):
    """Explicit private local export, no overwrite and no Factory promotion."""
    try:
        source = _state_path(state_path)
        target = (_state_path(export_path) if export_path is not None
                  else source.with_name(source.name + ".export.json"))
        if source == target or target == source.with_name(source.name + ".lock"):
            raise ValueError("export must not overwrite state or lock")
        entries = _load(source)
        with _directory(target, create=True) as fd:
            _write(fd, target.name, entries, exclusive=True)
        return True, f"Exported {len(entries)} entries to {target}"
    except (OSError, ValueError, TypeError) as error:
        return False, f"Export failed or unconfirmed: {type(error).__name__}: {error}"


def verify_causal_chain(min_entries=3, *, state_path=None):
    """Check textual correlation only, not underlying causality or verification."""
    if type(min_entries) is not int or min_entries < 2:
        raise ValueError("minimum entries must be an integer >= 2")
    entries = list(reversed(get_all_entries(state_path=state_path)))
    if len(entries) < min_entries:
        return False, f"only {len(entries)} entries, need minimum {min_entries}"
    for previous, current in zip(entries, entries[1:]):
        if previous.observed_outcome not in current.corrective_action:
            return False, "causal-chain text correlation missing; independent evidence required"
    return True, f"text correlation present across {len(entries)} entries; actual causality unverified"


def _boolean(text):
    if text.lower() == "true":
        return True
    if text.lower() == "false":
        return False
    raise ValueError("expected true or false")


def main(argv=None):
    parser = argparse.ArgumentParser(description="CAL Tracker (local, durable, no authority)")
    parser.add_argument("--state", help="explicit authorized absolute state file (required for root)")
    parser.add_argument("action", choices=["add", "get", "list", "find", "update", "remove",
                                           "export", "verify", "constraints"])
    parser.add_argument("parameters", nargs="*")
    args = parser.parse_args(argv)
    params = args.parameters
    kw = {"state_path": args.state}
    try:
        if args.action == "add":
            if not 3 <= len(params) <= 7:
                raise ValueError("add requires cause, action, outcome, and optional lesson/status/eligibility/confidence")
            values = list(params)
            if len(values) > 5:
                values[5] = _boolean(values[5])
            if len(values) > 6:
                values[6] = float(values[6])
            entry, error = add_entry(*values, **kw)
            if error:
                raise ValueError(error)
            print(json.dumps(entry.to_dict(), indent=2))
        elif args.action == "get":
            if len(params) != 1:
                raise ValueError("get requires entry ID")
            entry = get_entry(params[0], **kw)
            if entry is None:
                raise ValueError("entry not found")
            print(json.dumps(entry.to_dict(), indent=2))
        elif args.action == "list":
            if params:
                raise ValueError("list takes no parameters")
            entries = get_all_entries(**kw)
            print(f"Total CAL entries: {len(entries)}")
            for entry in entries[:10]:
                print(f"  {entry.entry_id}: {entry.verified_cause[:50]}... ({entry.lux_review_status})")
        elif args.action == "find":
            if len(params) != 1:
                raise ValueError("find requires one bounded query")
            print(json.dumps(find_entries(params[0], **kw), ensure_ascii=False))
        elif args.action == "update":
            if len(params) < 2:
                raise ValueError("update requires entry ID and key=value")
            updates = {}
            for param in params[1:]:
                key, value = param.split("=", 1)
                if key in updates:
                    raise ValueError("duplicate update field")
                updates[key] = (_boolean(value) if key == "factory_inheritance_eligible"
                                else float(value) if key == "confidence" else value)
            entry, error = update_entry(params[0], **kw, **updates)
            if error:
                raise ValueError(error)
            print(json.dumps(entry.to_dict(), indent=2))
        elif args.action == "remove":
            if len(params) != 1:
                raise ValueError("remove requires entry ID")
            if not remove_entry(params[0], **kw):
                raise ValueError("entry not found")
            print("Local CAL entry removed")
        elif args.action == "export":
            if len(params) > 1:
                raise ValueError("export takes at most one absolute path")
            success, message = export_cal_kb(params[0] if params else None, **kw)
            if not success:
                raise ValueError(message)
            print(message)
        elif args.action == "verify":
            if params:
                raise ValueError("verify takes no parameters")
            success, message = verify_causal_chain(**kw)
            print(message)
            return 0 if success else 1
        elif args.action == "constraints":
            if params:
                raise ValueError("constraints takes no parameters")
            violations = check_constraints(**kw)
            if violations:
                raise ValueError("; ".join(violations))
            print("CAL state structure and local constraints valid")
    except (OSError, ValueError, TypeError) as error:
        print(f"CAL operation failed: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
