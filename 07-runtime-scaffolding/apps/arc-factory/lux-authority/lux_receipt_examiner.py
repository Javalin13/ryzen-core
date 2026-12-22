"""Review-only canonical receipt proof core; no Git client or grant issuance.

Requires independent, authenticated Git observations. An observed Git
receipt is not proof of actual execution, and a caller-supplied ancestry
assertion is not self-authenticating. Never trust observations or expected
report contents from PRIME's model response.
"""
from dataclasses import dataclass
import hashlib
import re

from master_alignment_guard import Snapshot, _valid_snapshot
from autobridge_native_ingress import PinnedMission
from lux_native_examiner import need, sha

MAX_REPORT = 131072
MAX_BRIDGE = 16 * 1024 * 1024
HEADING = "## MASTER-EXECUTION-RECEIPT "


def git_blob(raw):
    need(type(raw) is bytes and 0 < len(raw) <= MAX_BRIDGE, "invalid bridge bytes")
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def hexstr(value, length):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{%d}" % length, value) is not None


def report_digest(disposition, body):
    """Match the pinned master_bridge publisher: SHA256(status + LF + body)."""
    need(disposition in ("GREEN", "AMBER", "RED", "BLOCKED"), "invalid disposition")
    need(type(body) is str and bool(body) and body == body.strip()
         and len(body.encode("utf-8")) <= MAX_REPORT
         and not any(ord(ch)<32 and ch not in "\n\r\t" for ch in body)
         and re.search(r"(?im)^## MASTER-EXECUTION-RECEIPT ",body) is None,
         "invalid reviewed report body")
    return sha(disposition+"\n"+body)


@dataclass(frozen=True)
class ReceiptObservation:
    before: Snapshot
    after: Snapshot
    directive: bytes
    receipt: bytes
    base_directive_blob: str
    base_ancestor_verified: bool


def verify_report_block(raw, *, mission, disposition, expected_body):
    """Check one unique exact last appended block and recompute report hash.

    Non-GREEN use is historical calibration only. For a signed current
    qualification use verify_current_green_receipt, which refuses AMBER.
    """
    need(isinstance(mission,PinnedMission) and hexstr(mission.base,40)
         and hexstr(mission.blob,40) and hexstr(mission.digest,64)
         and type(mission.cycle) is str and re.fullmatch(r"mission-[a-f0-9]{32}",mission.cycle),
         "invalid pinned mission")
    need(type(raw) is bytes and 0 < len(raw) <= MAX_BRIDGE, "invalid receipt bytes")
    digest=report_digest(disposition,expected_body)
    text=raw.decode("utf-8",errors="strict")
    marker=HEADING+mission.base+" "+mission.cycle
    # Match the canonical publisher header at a line boundary. A duplicate
    # heading, trailing additional report, or divergent body fails closed.
    lines=text.splitlines()
    need(lines.count(marker)==1 and text.count(marker+"\n")==1,
         "receipt marker not unique")
    pos=text.find(marker+"\n")
    need(pos==0 or text[pos-1]=="\n","receipt marker not at line boundary")
    expected=(marker+"\n\nConsumed commit: "+mission.base+
        "\nConsumed TO_PRIME blob: "+mission.blob+"\nDisposition: "+disposition+
        "\nReport SHA256: "+digest+"\n\n"+expected_body+"\n")
    need(text[pos:]==expected,"canonical trailing report differs")
    return digest


def verify_current_green_receipt(observed, *, mission, receipt_commit, expected_body):
    """Bind canonical current Git bytes to the exact GREEN reviewed report.

    Before/after snapshots, base ancestry and base object identity must
    originate from an independent canonical Git examiner, not the message
    or a PRIME-supplied assertion. This pure function cannot authenticate
    that observer, open policy, sign a grant, or prove native execution.
    """
    need(isinstance(observed,ReceiptObservation)
         and isinstance(observed.before,Snapshot) and isinstance(observed.after,Snapshot)
         and _valid_snapshot(observed.before) and _valid_snapshot(observed.after)
         and observed.before==observed.after,"canonical remote observation changed")
    need(isinstance(mission,PinnedMission) and hexstr(receipt_commit,40)
         and observed.before.head==receipt_commit and mission.base!=receipt_commit,
         "current receipt head differs")
    blobs=dict(observed.before.blobs)
    need(observed.base_ancestor_verified is True and observed.base_directive_blob==mission.blob
         and blobs["TO_PRIME.md"]==mission.blob and git_blob(observed.directive)==mission.blob,
         "current or pinned base directive differs")
    receipt_blob=git_blob(observed.receipt)
    need(blobs["FROM_PRIME.md"]==receipt_blob,"canonical receipt blob differs")
    digest=verify_report_block(observed.receipt,mission=mission,disposition="GREEN",
                               expected_body=expected_body)
    return {"receipt":receipt_commit,"receipt_blob":receipt_blob,
            "report_sha256":digest,"reported_disposition":"GREEN","current_instruction":True}
