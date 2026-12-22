# LUX native admission identity — partial review checkpoint

2026-12-22. Review-only extension of `ba67367552666bd329a1f76dabcaae47d466bdd4`.

Founder-provided VPS output confirms SOURCE_INTEGRITY=PASS, 18 new tests
OK, ADMISSION_CONTRACT_INSPECTION=READ_ONLY, AUTOMATIC_WAKE_AUTHORIZED=NO.
The installed Hermes source excerpt from gateway/session_automation.py
shows `admit_route_wake` constructing identity as
`json.dumps([producer, key, request_id or uuid.uuid4().hex], separators=(',', ':'))`.
The reviewed AutoBridge caller supplies producer `ryz3n-autowake` and
the mission cycle as request_id. Historical metadata showed the cycle
embedded in identity, event message id and stored request id; the
automation.owner field did not equal the producer. Historical owner epoch
14, generation 94, terminal status, lineage list. None of the tested
raw or reserialized JSON SHA256 variants matched the stored native digest.

The partial admission identity verifier now compares this exact canonical
producer/route/cycle tuple against the native envelope, only using a
trusted expected route key and cycle. It deliberately does not equate
automation owner with producer, nor infer stored request or event id
format. Seven targeted tests passed; the combined local suite is **90/90**.
No new VPS qualification of this partial module is claimed.

Next: inspect the actual session_admissions writer and digest helper
through installed source; pin exact request, event, owner, principal,
lineage, intent, generation and digest contract before implementing a
complete native admission examiner. Never accept a guessed digest or
self-supplied route. Separate root-controlled evidence custody,
independent canonical Git observation, credential isolation and production
commissioning remain incomplete.

No new mission, policy, grant, signer request, runtime installation or
automatic wake authorization. Source only.
