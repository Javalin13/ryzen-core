"""Offline byte-level receipt tests (no Git/network or production authority)."""
from dataclasses import replace
import unittest

from autobridge_native_ingress import PinnedMission
from master_alignment_guard import Snapshot
from lux_native_examiner import EvidenceRefused
from lux_receipt_examiner import (ReceiptObservation, git_blob, report_digest,
                                  verify_current_green_receipt, verify_report_block)

DIRECTIVE=b"reviewed fixture directive\n"
BASE="1"*40
HEAD="2"*40
MISSION=PinnedMission("3"*64,BASE,git_blob(DIRECTIVE),"mission-"+"4"*32)
BODY="REVIEWED_FIXTURE_PROBE_BEGIN\nRESULT=PASS\nREVIEWED_FIXTURE_PROBE_END"


def receipt(m=MISSION,body=BODY,disposition="GREEN"):
    return ("# Historical receipts\n\n## MASTER-EXECUTION-RECEIPT "+m.base+" "+m.cycle+
        "\n\nConsumed commit: "+m.base+"\nConsumed TO_PRIME blob: "+m.blob+
        "\nDisposition: "+disposition+"\nReport SHA256: "+report_digest(disposition,body)+
        "\n\n"+body+"\n").encode()


def observation(raw=None):
    raw=receipt() if raw is None else raw
    snap=Snapshot(HEAD,(("TO_PRIME.md",MISSION.blob),("FROM_PRIME.md",git_blob(raw))))
    return ReceiptObservation(snap,snap,DIRECTIVE,raw,MISSION.blob,True)


class ReceiptProofTests(unittest.TestCase):
    def verify(self,obs=None,mission=MISSION,head=HEAD,body=BODY):
        return verify_current_green_receipt(observation() if obs is None else obs,
                    mission=mission,receipt_commit=head,expected_body=body)

    def test_exact_green_receipt(self):
        proof=self.verify()
        self.assertEqual(proof,{"receipt":HEAD,"receipt_blob":git_blob(receipt()),
            "report_sha256":report_digest("GREEN",BODY),"reported_disposition":"GREEN",
            "current_instruction":True})

    def test_recomputed_report_digest_matches_known_r2_b_publisher(self):
        # The existing pinned historical verifier contains the exact R2-B
        # report body and published AMBER hash. Historical compatibility
        # cannot satisfy the production-only GREEN verifier.
        import finalize_m01_r2_b as historical
        # The canonical receipt has one blank line before the file hashes.
        # The older verifier filtered empty lines; byte-exact verification must not.
        actual_body="\n".join(historical.PROBE[:5]+[""]+historical.PROBE[5:])
        self.assertEqual(report_digest("AMBER",actual_body),historical.REPORT)
        self.assertNotEqual(report_digest("AMBER","\n".join(historical.PROBE)),historical.REPORT)

    def test_head_advances_during_observation(self):
        obs=observation()
        with self.assertRaises(EvidenceRefused):
            self.verify(replace(obs,after=replace(obs.after,head="5"*40)))

    def test_stale_receipt_head(self):
        with self.assertRaises(EvidenceRefused): self.verify(head="5"*40)

    def test_base_ancestry_required(self):
        with self.assertRaises(EvidenceRefused): self.verify(replace(observation(),base_ancestor_verified=False))

    def test_base_directive_required(self):
        with self.assertRaises(EvidenceRefused): self.verify(replace(observation(),base_directive_blob="5"*40))

    def test_current_directive_bytes_required(self):
        with self.assertRaises(EvidenceRefused): self.verify(replace(observation(),directive=b"changed"))

    def test_receipt_object_bytes_required(self):
        with self.assertRaises(EvidenceRefused): self.verify(replace(observation(),receipt=receipt()+b"changed"))

    def test_changed_body_with_recomputed_hash(self):
        with self.assertRaises(EvidenceRefused): self.verify(observation(receipt(body="unreviewed")))

    def test_forged_hash(self):
        raw=receipt().replace(report_digest("GREEN",BODY).encode(),("0"*64).encode())
        with self.assertRaises(EvidenceRefused): self.verify(observation(raw))

    def test_amber_never_green(self):
        with self.assertRaises(EvidenceRefused): self.verify(observation(receipt(disposition="AMBER")))

    def test_duplicate_receipt(self):
        with self.assertRaises(EvidenceRefused): self.verify(observation(receipt()+receipt()))

    def test_additional_trailing_text(self):
        with self.assertRaises(EvidenceRefused): self.verify(observation(receipt()+b"unreviewed trailing text\n"))

    def test_reserved_heading_in_reviewed_report(self):
        with self.assertRaises(EvidenceRefused): report_digest("GREEN","OK\n## MASTER-EXECUTION-RECEIPT fake")

    def test_historical_block_can_be_checked_but_not_accepted(self):
        raw=receipt(disposition="AMBER")
        self.assertEqual(verify_report_block(raw,mission=MISSION,disposition="AMBER",expected_body=BODY),
                         report_digest("AMBER",BODY))
        with self.assertRaises(EvidenceRefused): self.verify(observation(raw))
