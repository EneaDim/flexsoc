# 🛡️ Qualification — scoped L1 and L2 attestation

Qualification checks existing results and attests a **specific snapshot**.
The [qualification levels](levels.md) define the L1–L5 engineering boundaries;
this guide specifies the implemented L1/L2 IP policies.
It does not run tests, generate Trace, save a package, or perform any hidden
prerequisite stage. L1 and L2 support `--itf reg_iface|tlul|axi_lite|all` (default: `all`). L1 checks common functional evidence; the selected interface defines release scope, not an additional model execution.

## 1. Workflow

```bash
fx mtest --run
fx trace --run
fx qualify --level L1 --run
fx qualify --summary
fx qualify --show
fx qualify --show --json
```

Run `fx spec --validate`, `fx model --validate` and `fx mtest --validate`
when authored inputs have changed. `fx qualify --run` never implicitly accepts
them. `--summary` and `--show` inspect the stored decision without writing. An absent
decision is NOT_RUN; malformed or unsealed qualified decisions are INVALID.
`--run` evaluates mandatory gates and returns nonzero for FAILED while retaining
a diagnostic report. Missing optional stages during development are not global errors.

## 2. Required L1 gates

| Gate | Requirement |
|---|---|
| Config | Accepted, CLEAN, VERIFIED settings |
| Spec | Four authored documents, accepted and current |
| Model | Reference-model inputs accepted and current |
| Model Tests acceptance | Current accepted test/scenario revision |
| Model Tests execution | Recorded, CLEAN, VERIFIED run with actual PASS cases |
| Trace | Recorded, CLEAN, VERIFIED report from current inputs/results |
| L1 coverage | Every L1-allocated Testplan item mapped to passing cases; no unplanned requirements or unmapped executed cases |

L2–L5 allocations are not asserted as L1 PASS. Missing links, missing results,
failed/not-run required cases, stale fingerprints, and invalid seals prevent a
new qualified decision. L1 publication includes only the closure of the required
accepted/recorded Evidence and their records/seals, not unrelated files in the
specification or model directories. A failed evaluation produces a diagnostic report;
it must not be described as a valid qualified release.

## 3. Required L2 gates

```bash
fx qualify --run --level L1 --itf axi_lite
# Run and accept the required RTL verification stages explicitly first.
fx trace --run --level L2 --itf axi_lite
fx trace --show --level L2 --itf axi_lite
fx formal --run --scope csr --itf axi_lite
fx formal --summary --scope csr --itf axi_lite --require-eligible
fx qualify --run --level L2 --itf axi_lite
fx qualify --show --level L2 --itf axi_lite
fx package --save --level L2 --itf axi_lite
```

| Gate | Requirement |
|---|---|
| L1 | Current attestation for the exact same interface selection |
| RTL / CSR | Accepted core and applicable CSR inputs; current RTL and Python CSR generation |
| RTL Top / Filelist / Graph | Current sealed closure for every selected interface |
| SDC | Accepted current structural constraints and execution without errors; not STA signoff |
| Lint | Successful current Slang execution; warning priority counts remain visible |
| CDC / RDC | Current verified analysis and engineering closure PASS or PASS_REVIEWED |
| FORMAL | Current ELIGIBLE CSR register-core, transport and top-connectivity proof/cover inventory, with pinned provenance |
| RTL Tests / Trace | Current sealed Trace L2 per selected interface, all authored scenarios pass with actual positive check counts; every functional L2 allocation has passing RTL tests; L1 items with RTL allocations also pass; explicit native gate allocations are evaluated separately |
| Coverage | Current verified measured coverage across the entire authored scenario inventory; no numerical threshold is invented |

Authored functional IP properties are optional; their proof outcomes are not
L2 gates or release results. The accepted formal sources remain part of the
proof snapshot. An IP without CSR banks has no eligible CSR inventory and
requires a separately defined qualification policy. The L2 policy identifier
is `flexsoc-l2-v4`; previous L2 decisions require explicit requalification.
L1 policy and all other L2 gates are unchanged. For the new policy, explicitly
record Trace L2 after the RTL executions for each selected interface. Existing
current CSR FORMAL Evidence remains reusable because this change does not
modify the FORMAL backend or Task; regenerate it only if its own inputs,
source inventory, tools or proof implementation changed.

Unselected interfaces are outside scope. An all-interface release requires all
three (three independent Trace L2 reports); a single-interface release does not consume other interface results.
No automatic approvals, proof executions or waiver decisions occur during
qualification. Missing allocations block L2. Explicit `qualification_gates`
from sealed L2 Trace are resolved after the existing gates have been evaluated;
all those gates remain mandatory for every selected interface regardless of
allocation. Per-Testplan outcomes preserve `PASS_REVIEWED` and cannot turn
an open or failed gate into PASS. The allocation contract is covered by the
Trace source dependencies and qualification policy fingerprint. This policy does not certify physical timing, full standards
compliance, or compliance of unrelated tools such as waveform viewers.

## 4. Where qualification is stored

```text
RUN/.flexsoc/qualification/L1/
  qualification.json
  qualification.sha256
```

For a single interface the path is `RUN/.flexsoc/qualification/L1/<interface>/qualification.json` (and its seal). L2 uses the same layout under `L2/`. Independent scopes have independent attestations.

The schema-2 JSON stores interface scope, external dependency fingerprints (L2), and the policy, decision, gate checks, issues, and file hashes
for the qualified snapshot. Only L1 input and gate Evidence (Config, Spec,
Model, Model Tests, Trace) is included; independent RTL and SDC Evidence
does not invalidate L1 or enter an L1 package. Its SHA-256 seal protects the
report against accidental change; it is **not a digital identity signature
or external certification**. Qualification does not create a ZIP or directory
package.

## 5. How to read --summary and --show

| Decision | Meaning | Next step |
|---|---|---|
| `QUALIFIED` | All selected gates passed and the current snapshot matches the sealed attestation | Save or inspect the release |
| `FAILED` | The last gate evaluation failed; specific gate failures are stored | Fix the issues, rerun the affected stages and Qualify |
| `STALE` | A previously qualified snapshot no longer matches workspace files | Inspect modified sources, accept, rerun tests/Trace and Qualify |
| `INVALID` | Stored qualified attestation failed integrity/validity verification | Investigate the report and seal; do not trust or save it |

`--summary` displays the current decision and level. `--show` displays each
last-evaluated gate and explains any stale or invalid snapshot; `--json`
contains the same fields (`status`, `level`, `checks`, `issues`, `report`).
For example, after editing an imported model:

```text
FlexSoC Qualification
Qualification      STALE
Level              L1
Current snapshot   STALE
Issue              qualified source snapshot is STALE
```

These are **read-only diagnostics**, not a new qualification decision. The
stored report/seal stay byte-for-byte unchanged. A successfully formatted
read-only view exits normally, even when it describes `STALE` or `INVALID`;
`fx qualify --run` still returns nonzero when selected gates fail. A missing or
unreadable qualification report remains an invocation error.

## 6. Recover from a changed model after package load

```bash
fx model --summary       # STALE after editing
fx qualify --show         # STALE; original sealed report is unchanged
fx model --validate
fx mtest --validate
fx mtest --run
fx trace --run
fx qualify --level L1 --run
fx qualify --show         # QUALIFIED if every L1 gate passes
```

A qualified directory release is created separately with `fx package --save`.
See [Package](../package/readme.md) and [Stage Reference](../../stages/readme.md).

L2 source identities are resolved against the selected workspace and project
roots before hash verification. The original workspace is provenance, not a
fallback location. A new path alone does not require rerunning RTL producers.
Formal results retain the producer fingerprint; if it changes, inspection must
reconstruct the same sealed harness, ordered source list, SBY job and obligation
inventory before reusing the proof. Other dependency and executable hashes remain
mandatory. `--run` seals a new decision only when every gate passes. It does not
execute proof engines, regenerate RTL, or rewrite old native results.

Current policy checks the current Trace observation contract. Existing sealed
releases may retain historical integrity even if a revised Trace inventory or
policy implementation prevents a current attestation. Refresh only the required
current observations and qualification explicitly; do not waive mandatory gates.
See the [Qualification agent profile](../../../agents/core/qualify/profile.md).

### Policy and attestation ownership

`L1Policy` and `L2Policy` evaluate recorded gates and inventories, without
executing producers. `Qualification` verifies the stored decision and its
snapshot; only QualifyTask publishes a new decision and seal. Package reads
the verified attestation directly. A changed policy source fingerprint can
make an existing L2 attestation stale; regenerate an explicit qualification
only after the required recorded inputs are current. Historical package
integrity is independent of current qualification eligibility.
