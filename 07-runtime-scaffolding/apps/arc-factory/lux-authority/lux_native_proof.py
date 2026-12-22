"""Review-only composition of admission, terminal and canonical receipt proofs.

Pure evidence derivation; no root issuer, Git/DB connection, policy mutation,
signing, scheduling, or dispatch. Inputs must be authenticated and captured
independently by a trusted future examiner. A PRIME-writable transcript
cannot alone establish trustworthy independent evidence.
"""
from dataclasses import dataclass

from autobridge_auto_host import CanaryPolicy
from autobridge_native_ingress import PinnedMission, SignedQualificationPlan
from lux_admission_examiner import ReviewedAdmission, verify_admission_and_terminal
from lux_native_examiner import ReviewedProbe, need
from lux_native_handoff import evidence_document, route_hash
from lux_receipt_examiner import ReceiptObservation, hexstr, verify_current_green_receipt


@dataclass(frozen=True)
class ReviewedEvidence:
    policy: CanaryPolicy
    ordinal: int
    mission: PinnedMission
    receipt_commit: str
    admission: ReviewedAdmission
    probe: ReviewedProbe

    def __post_init__(self):
        p=self.policy
        need(isinstance(p,CanaryPolicy) and isinstance(p.qualification,SignedQualificationPlan)
             and isinstance(self.mission,PinnedMission)
             and isinstance(self.admission,ReviewedAdmission) and isinstance(self.probe,ReviewedProbe)
             and type(self.ordinal) is int and self.ordinal in (0,1)
             and hexstr(self.receipt_commit,40),"exact reviewed signed evidence inputs required")
        need(p.blob==p.qualification.at(0)[0]
             and p.qualification.at(self.ordinal)==(self.mission.blob,self.mission.digest)
             and self.admission.cycle==self.mission.cycle,
             "reviewed mission does not match signed plan slot")
        # This strict canary scope admits no session rotation/rehome; any
        # logical owner other than the pinned session requires new review.
        need(self.admission.route_key==p.route and self.admission.target_session_id==p.session
             and str(self.admission.owner_epoch)==p.runtime_epoch
             and type(p.stop_epoch) is int and p.stop_epoch>=0
             and type(p.native_epoch) is int and p.native_epoch>=0,
             "reviewed route/owner/runtime fence differs")
        # Historical VPS calibration established the completed outcome token.
        # A terminal but failed/aborted turn cannot qualify a fresh GREEN slot.
        need(self.admission.expected_outcome=="completed",
             "reviewed native completion outcome must be completed")


def derive_evidence_summary(db,reviewed,observed):
    """Produce canonical summary from exact proof components, not authority.

    The caller must independently verify a closed durable claim for this
    exact slot, current native fences/route, and the trusted provenance of
    the admission stamp and Git observation. A valid summary is necessary
    but insufficient for issuing a root grant.
    """
    need(isinstance(reviewed,ReviewedEvidence) and isinstance(observed,ReceiptObservation),
         "trusted reviewed evidence and independent Git observations required")
    p,m=reviewed.policy,reviewed.mission
    # Fresh read-only probe reports must equal the exact reviewed terminal
    # output after the canonical publisher's outer whitespace stripping.
    receipt=verify_current_green_receipt(observed,mission=m,
        receipt_commit=reviewed.receipt_commit,expected_body=reviewed.probe.output.strip())
    native=verify_admission_and_terminal(db,reviewed.admission,reviewed.probe)
    fields={"plan_id":p.qualification.identity,"ordinal":reviewed.ordinal,"cycle":m.cycle,
         "base":m.base,"blob":m.blob,"digest":m.digest,"receipt":receipt["receipt"],
         "report_sha256":receipt["report_sha256"],"route_sha256":route_hash(p),
         "runtime_epoch":int(p.runtime_epoch),"stop_epoch":p.stop_epoch,"native_epoch":p.native_epoch,
         "reported_disposition":"GREEN","current_instruction":True}
    return evidence_document(fields,receipt["receipt_blob"],native)
