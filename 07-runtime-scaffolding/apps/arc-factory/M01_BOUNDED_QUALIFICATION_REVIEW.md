# M01 bounded AutoBridge commissioning candidate — 2026-12-20

Base: af854747c239b7069d0957e6f83598d18bfec1ec (the previously observed installed-source baseline, not a merge into main).
This is a construction/review branch only. No activation policy, deployment, mission publication or automatic admission is authorized by this branch.

## Construction
- The existing Hermes launch-profile producer, canonical Git verifier, manual route and shared SQLite claims ledger remain the architecture.
- The active automatic canonical route now requires an immutable ordered plan containing two distinct reviewed directive blobs AND active-task digests, and the native commit-time guard.
- A single persistent qualification program grants at most two claim slots transactionally, with no reset on process restart or replacement of the plan.
- A verified current GREEN report closes transport but does not independently accept the work. The root-owned host policy must convey a separately authenticated LUX decision, correlated to cycle/base/blob/digest and the durable observed-remote-main receipt reference. The second slot is blocked pending acceptance of the first.
- Non-GREEN or stale receipts, independent rejection, stage denial or uncertain dispatch stop the qualification; no replay. Manual behavior remains separately authorized.
- Existing trusted-library compatibility methods are not the scheduled canonical admission route; their separate exposure and reachability still require independent review.
- The policy schema has changed deliberately. A legacy single-directive policy cannot arm this candidate. No policy file is supplied here; no credential or standing permission is created.

## Evidence and remaining gates
The local AutoBridge test suite uses real temporary SQLite and mocked native/Git boundaries; it is not evidence of live autonomous success. Run the exact branch on VPS outside production as prime. Review the source, root-only LUX decision provenance and the policy's route/epoch binding independently. The independent acceptance input is presently a protected host policy, not an implemented autonomous LUX-to-VPS acknowledgement service. Do not equate reported GREEN or a transport receipt with independent acceptance.

Prepare a reversible maintenance transaction for only the new source files and schema migration, preserving existing claim history and verified rollback. Requalify operational writer gate and native integration on the actual host, with automatic policy absent. Explicit Founder approval of exact read-only directives and independently authenticated LUX decisions is required before controlled commissioning. Two separate live cycles must then be independently accepted. A permanent operating policy beyond this bounded acceptance program needs separate specification/review; this branch is not unlimited wake authorization.
