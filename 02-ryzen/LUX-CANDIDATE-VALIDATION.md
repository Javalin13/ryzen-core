# LUX VIOLET Founder CLI candidate — 2026-12-03

Exact source handoff: 18da6515a6a1dcf7e14cca5f0152eabe82110f7c, 02-ryzen/founder_conversation.py, 5642 bytes, Git blob 3ed226c0957c08570066e115601af537288fd6ac, SHA256 abe9d1224fa0e618c62f3d0b7a93109f590b4a0dc93f935f7d0dffcee248a75f. LUX independently reconstructed exact bytes and matched both hashes.

Candidate d62740b9c3ef0c750bda6d5e250099280c73e541, same path, 7143 bytes, Git blob 3356a4460790d35d565286e3febfaac57010acef, SHA256 43044622bd99307b0c391102986f34f5b160bb031e383a43299ed732e6bc8bbf. Local tested bytes match remote blob. Removes fixed 180s deadline, replaces blocking thread/subprocess.run with asyncio native subprocess, shielded spawn/communicate and cancellation process-group kill/reap. Retains native CLI arguments, separate Founder HOME, session marker, exact migration guard, sanitized categorical failure and string answer. No Owner state touched.

LUX actually ran python -m py_compile candidate.py and python test_candidate.py in a local isolated Linux container, loading the candidate module with synthetic adapter/typing hooks and replacing only CLI executable with real local Python subprocesses. Results:

- PASS actual candidate success reaches adapter and writes marker.
- PASS nonzero exit remains failure, no success marker.
- PASS productive child completes (0.25s synthetic, not a >180s live turn).
- PASS actual cancellation kills/reaps live child and releases lock; no false answer.
- PASS next turn reaches adapter after cancellation.
- PASS exact pre-query migration guard retained.
- All spawned test children exited.

Limitations: not VPS, not real provider or Telegram, not Owner acceptance; real native stop/cancellation routing, service identity, actual configured native provider limits and child lifecycle on host still require validation. No guarantee for processes escaping the new session/process group, remote already executed effects or repeated cancellation during external service termination. Source candidate is not yet a deployed fix. Do not retry uncertain actions. Verify exact pre/post bytes, protected backup, compile, scoped activation authority, service lifecycle and rollback before any deployment; restore original verified bytes and previous service state if activation fails. No broad permission grants. Do not imply this Founder-lane change repairs Owner ingress independently.
