# CURRENT — RYZ3N operational bridge
Scope: existing nonprivileged operational authority

## R05 — M01-R2-B: remaining slot after independent adjudication

This is the second new bounded read-only mission. Only after the exact current M01-R2-A objective has been independently adjudicated GREEN by LUX (original PRIME-reported AMBER and historical failure preserved in the ledger), with the exact native terminal evidence and Founder-approved amended B identity, may the native producer admit this one remaining mission. This is the existing R2 slot 1, not a third qualification program. Never self-accept, manually Consume, retry or replay.

**Only objective:** use the actual terminal tool exactly once to run the following read-only probe in the authenticated mission worklist checkout (substitute the actual pinned checkout directory from native mission context).

```bash
set -eu
cd -- '<actual pinned mission checkout directory>'
printf 'M01_R2_B_PROBE_BEGIN\n'
printf 'EXECUTION_UID=%s\n' "$(id -u)"
printf 'CHECKOUT_HEAD=%s\n' "$(git rev-parse HEAD)"
printf 'DIRECTIVE_OBJECT=%s\n' "$(git rev-parse HEAD:TO_PRIME.md)"
printf 'WORKTREE_OBJECT=%s\n' "$(git hash-object TO_PRIME.md)"
sha256sum /opt/ryz3n-prime-control/autobridge_native_ingress.py \
          /opt/ryz3n-prime-control/autobridge_auto_host.py \
          /opt/ryz3n-prime-control/autobridge_hermes_route.py
printf 'M01_R2_B_PROBE_END\n'
```

Report exact actual tool output and authenticated cycle/base in one canonical MASTER-EXECUTION-RECEIPT via the existing authorized native bridge_sync mechanism. Require effective UID 1001; checkout HEAD equals admitted base; both directive blobs equal admitted blob; the three observed SHA256 values match, in order:
- 111ca33b1b5ed8b12783a56d30d54621ca25e6fd2fc6e2ec863027b9394fde08
- 72a67b858946f352ba78fc13d5c5a3d75947ed06b70d85d4779d7dcc0ee236c2
- ecd9710edc613d32a8dc6e495bf171ce833be0fee727efcc29fa084a707ca96e

Report your factual probe outcome GREEN only if actual terminal output proves all these facts; GREEN is not LUX acceptance. If the existing publication mechanism records AMBER solely pending independent LUX adjudication, keep that report unchanged; independent evidence will decide. Otherwise any missing or uncertain evidence, authority or tool error means AMBER/BLOCKED and stop. LUX will independently check native tool evidence, exact receipt and claim. No historical investigation, additional exploratory tools, production source/policy/database modifications, privilege expansion, new controller, extra paid inference, arbitrary writes or replay. Only one correlated receipt publication is authorized. Verify publication and stop.

# HISTORY — superseded and pending historical directives
The original M01-A AMBER receipt and qualification remain preserved. Both original failed program records remain unchanged. The separate adjudication ledger authorizes only the remaining R2-B slot with exact amended identity. No A replay, new program or additional slot is authorized.
