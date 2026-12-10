# 🔍 FORMAL — CSR access and authored IP/SoC properties

FORMAL is an independent RTL verification stage. Its required L2 contract is
CSR accessibility and connectivity for the generated IP, not a proof of the
functional algorithm or certification of arbitrary SoC integration. Authored
IP or SoC property verification is optional and explicitly selected with
`--scope ip` (the established authored-property selector).
It consumes clean per-interface
Filelist Evidence and, for CSR, generated current RegGen RTL. It does not run
upstream producers, functional scenarios, CDC/RDC, qualification or packaging.
The architecture is CLI → FormalAPI → LocalExecutor → FormalTask → FormalResult
→ CLI rendering. `FormalTask.run()` dispatches setup, validation, read-only
inspection, or explicit proof execution. `execute_proofs()` prepares selected
jobs and the task calls its SBY backend directly. There is no separate executor,
implicit upstream execution, or producer in the renderer.

## Lifecycle

```bash
fx doctor --show
# Explicitly prepare the appropriate CSR, RTL and filelist inputs first.
fx formal --setup --isolated
# Review the generated defaults in formal.json; no edits needed for CSR.
# Author verification sources only if you want optional IP properties.
fx formal --validate --isolated
fx formal --run --scope csr --itf all --isolated
fx formal --summary --scope csr --itf all --require-eligible --isolated
fx formal --show --json --scope csr --itf all --isolated
# Optional authored IP/SoC checks (not required for L2):
fx formal --run --scope ip --itf reg_iface --isolated
```

| Action | Required inputs | Writes | Meaning |
|---|---|---|---|
| `--setup` | Config | Owned config and source folders | No proof; preserves existing files unless `--force` replaces formal.json |
| `--validate` | Valid formal.json and authored sources | Accepted Evidence | Acceptance, not a syntax/elaboration or proof PASS |
| `--run` | Current acceptance, clean filelist, relevant CSR RTL, available tools (pinned by default) | New immutable attempts and latest target/mode Evidence | Actual proof/search outcome |
| `--summary` / `--show` | Config; recorded results optional | No technical files | Saved outcomes, freshness, integrity, and details |
| `--require-eligible` (view modifier) | Current successful prove and cover for every selected target | None | Read-only technical acceptance gate, exit 1 if not eligible |

Default action is summary and default scope is `csr`. Use `--scope ip` for
optional authored checks or `--scope all` for both. With existing saved CLI
preferences, explicitly select `--scope csr` or use `--isolated`. An IP with no
CSR bank has no eligible CSR targets under this L2 policy. `--mode all` runs
prove then cover; `--mode bmc`
performs only bounded checking. `--target csr_core_<bank>` selects common register-core properties;
`--target csr_<bank>` selects bank transport;
`--target csr_top` selects actual top connectivity; `--target ip` selects
user properties when there is no explicit IP target plan; otherwise use an authored `ip_<name>`
from `formal.json`. For IP workspaces, `--itf all` selects the three qualified
interfaces. For SoC workspaces, it selects generated interface tops, including
AXI Full. SoC and AXI Full authored targets use the same backend; generated
IP CSR proof plans are not extended to SoC. Use an authored `ip_top` harness
for a bounded subsystem such as a memory adapter instead of assuming that an
entire CPU or fabric is proven. Explicit `--isolated` prevents saved preferences changing a script.
Run exit 0 means the selected mode completed its objective; exit 1 denotes
failure, inconclusive, missing obligations or tools; invalid Click options
exit 2. Read-only views of historical failures return 0 if readable, except
when `--require-eligible` is requested. That modifier requires `--mode all`
(the default). It is not a proof producer.

## Source ownership

```
RUN/dv/rtl/formal/
  formal.json
  vip/          # property checkers
  tb/           # explicit bind files
  harness/      # optional authored top
  assumptions/  # authored environmental constraints
  cover/        # optional explicit reachability goals
  results/<interface>/<target>/<mode>/runs/<run-id>/
```

The setup action writes the default configuration into the selected workspace.
The ordinary CSR flow does not need a fixture configuration or authored HDL.
Single and Ethernet rely on the generated defaults; the reference runner
preserves that scaffold when no authored replacement exists. Multi retains
its explicit optional IP proof plan as an authored example, not a CSR/L2
requirement.
The file is accepted by `--validate` and fixes proof budgets and the CSR
response contract; edit it only when these settings or optional IP objectives
need to change. The default config is `{"schema_version":1,"depth":32,"timeout_s":120,
"response_cycles":12,"ip_top":null,"ip_targets":{}}`. `ip_top` can select an authored harness
or leaf instead of the generated interface top; the author must provide its
reset/clock model. Formal-only sources are never added to functional RTL or
simulation filelists. Inline named assertions are detected, but new assertions
should be placed in the formal source set; inline OpenTitan macros can be dummy
under the normal RTL frontend and are not accepted as silently proven.

### Authored IP proof plan

Without `ip_targets` (or with an empty object), the single `ip` target consumes
all authored FORMAL sources, as before. An explicit nonempty `ip_targets` object
partitions the verification source set into named objectives, all using the
same actual interface top (`ip_top` can still select one explicit authored top).
For example:

```json
{
  "schema_version": 1,
  "depth": 32,
  "timeout_s": 120,
  "response_cycles": 12,
  "ip_top": null,
  "ip_targets": {
    "ip_frontend": {
      "sources": ["vip/frontend.sv", "tb/frontend_bind.sv"],
      "cover_depth": 192,
      "timeout_s": 300
    },
    "ip_datapath": {
      "sources": ["vip/datapath.sv", "tb/datapath_bind.sv"]
    }
  }
}
```

Names must start with `ip_`; source paths are relative to `dv/rtl/formal/` and
must be existing authored HDL files. Every authored `.sv`/`.svh` file must be
allocated to at least one group, so a group cannot silently drop a checker
source. Shared harness, assumptions and headers must be explicitly listed in
each group that needs them; groups do not infer environmental contracts. Files
retain the canonical checker-before-bind ordering. Functional RTL, parameters,
selected interface, clock/reset environment and filelist are unchanged. Inline
core obligations remain in the model. This is property-set decomposition on
one real integrated DUT, not a local replacement, blackbox, abstract FIFO,
or proof of equivalence. A solver may reduce unrelated property cones, but
partitioning does not guarantee convergence. All groups are required by the
optional full IP acceptance gate, not by L2. Old unplanned `ip` attempts stay on disk but are excluded
from the current plan; they cannot satisfy a new target. Changes to the plan
require explicit `--validate` and fresh attempts.

Optional group `depth`, `cover_depth` and `timeout_s` override the common
budgets (cover-specific depth overrides group depth). Explicit CLI `--depth`
and `--timeout` take precedence. `--scope ip` runs all planned IP targets;
`--target ip_frontend` selects just that objective. The Multi reference fixture
uses four existing checker/bind pairs with the integrated top unchanged.
The two difficult cover objectives use a trial 192-step, 300-second budget;
this is a search bound, not a reachability guarantee.

## CSR contract (automatic, no IP-specific code)

FORMAL is L2 formal property verification (FPV): a single actual RTL DUT
is checked against independent, specification-derived obligations. It is not
RTL-to-model equivalence, a reference DUT, a miter or an EQY operation.
RegGen's pinned parser supplies flattened register offsets, field widths,
reset values and access policies; it does not supply proof outcomes. RegGen
boolean and integer reset representations are normalized to width-checked
unsigned integer values before rendering; unspecified values remain `None`.
Templates never interpret raw HJSON or infer reset values from the DUT. The task
creates three proof objectives with separate native results:

| Target | Actual RTL | Properties |
|---|---|---|
| `csr_core_<bank>` | Generated register core | Address decode, ready/error, unmapped access, read mux, field enables/data, HW connections and one-step state transitions |
| `csr_<bank>` | Generated bus wrapper and common core | Legal transaction transport, no duplicate access, direction/address/data, response code/data/deadline |
| `csr_top` | Generated IP top | Actual external bus, clock/reset and register-to-core connections; successful access cover |

The core harness has symbolic request address, data and HW updates and
full-word strobes. It derives expected field behavior from authored HJSON
metadata, not a primitive's DUT `SwAccess` or `RESVAL` parameters. The
one-step sampled properties check storage update and reset, including software
versus hardware priority, without constructing a second implementation.
Internal field and decoder observations are tied to the existing RegGen
naming contract. The core supports RW, RO, WO, RW1C, R0W1C, RW1S, RW0C and
RC for the supported register layout; external storage checks are limited to
boundary wiring/enable/data (including external write strobes), not the behavior of downstream storage. Constant
read-only fields use their declared value. Unspecified reset values are not
invented. Per-access covers demonstrate that each legal operation is reachable.

The transport harness selects a symbolic legal aligned full-word operation,
holds one outstanding transaction and accepts responses immediately. Address
and direction are derived from the same registered choice instead of being
independent state. AXI-Lite AW and W are held independently and may start on
different cycles; TL-UL checks opcode/source/size. These are limited legal
access properties, not full bus certification (no arbitrary outstanding
concurrency, response backpressure, partial writes, or every illegal access).
The master-state invariants are assertions, not assumptions on DUT outputs.

`csr_top` binds to the generated real IP top, checking both ends of each
link; its naming convention is specific to FlexSoC-generated wrappers.
Arbitrary external IP/SoC integration uses explicit authored bindings and
harnesses; it is not automatically inferred from an arbitrary hierarchy.
Each selected interface has its own proof and Evidence; core proofs currently
run per selected interface to preserve the filelist and acceptance snapshot.
No formal proof, validation or other stage is run implicitly.

Automatic CSR support requires a synchronous register-only 32-bit RegGen
block. Hardware write-enable strobes (`hwqe`) are checked against the decoded
access and hardware update inputs, including the registered aggregate for
internal storage with software-writable fields. External storage (`hwext`)
read-enable strobes (`hwre`) are checked against the decoded read transaction;
this proves the register-core signal, not the downstream FIFO side effect.
Windows, cross-clock fields, shadowing, regwen, MuBi, internal QE aggregates
without software write-enable fields and unsupported field policies are rejected explicitly; no unverified policy is silently
reported as proven. Do not equate this supported scope with complete CSR
semantic coverage, proof of the DSP/Ethernet algorithm or CDC/RDC sign-off.

## Authored properties and backend

Use named native SystemVerilog immediate `assert`, `assume`, `cover` and
explicit bind files, or concurrent SVA actually supported by the frontend.
For example:

```systemverilog
always @(posedge clk_i) begin
  if (rst_ni) begin
    Ready_A: assert (!pending_q || ready_o);
    Ready_C: cover (pending_q);
  end
end
```

Authored FORMAL checkers no longer use OpenTitan assertion macros. There is
no FORMAL macro activation, no `undef` of built-in macros and no change to
production `prim_assert.sv` or vendored RTL. Existing authored FORMAL checkers
using macros must be migrated explicitly before validation. Inline RTL macro
obligations are inventoried and must not silently count as proven when the
frontend disables them. The real backend, not a source translator, determines
whether concurrent SVA is supported. Fixture temporal properties retain their
sampled safety objectives using authored history monitors.

The default startup-only environment uses initialized monitor state, not a
net-state read in `initial`. A reset (or declared `reset_group`) stays active
until each associated clock has sampled reset once, then stays released.
Independent reset groups stay independent. No fairness, frequency or physical
CDC model is implied. For repeated reset episodes, custom environmental
protocol constraints or another clock/reset contract, use an authored `ip_top`
harness. Assumptions constrain only the legal environment.

Each named declaration must appear as an actual native obligation. The Task
selects the generated and authored declaration sources; the SBY backend
reconciles native property and assumption observations against a single
source snapshot. Exact native source spans resolve the declaration label and
location even when lowering renames a property to a witness cell. Distinct
source declarations with the same leaf name are checked individually. A
missing or ambiguous source association cannot satisfy a known declaration.
Native hierarchy, source span and trace are retained; `authored_label` and
`declared_source` identify the source declaration without inventing an
instance path. Companion-cover reachability still requires matching native
instance hierarchy, and is not a general vacuity theorem. The backend does
not infer the expected number of instances of an arbitrary authored bind.
The native regression runs each CSR interface/profile and authored-IP scope
independently, so a failed CSR job does not suppress other interface or IP
observations. The missing-bind negative control also tests equal labels in
separate source files.

## Toolchain policy and diagnostic execution

Backend candidate uses the existing locked Yosys 0.69 / SBY 0.69 / Bitwuzla
0.9.1, with GNU timeout as an outer guard. The Task chooses the strategy from
the target and mode; there is no automatic engine fallback or CLI solver switch.
Single-clock AXI-Lite bank transport `prove` uses `abc pdr` (unbounded safety);
all other `prove`, all `bmc` and all `cover` use `smtbmc bitwuzla`. PDR is not
used for multiclock jobs, BMC or cover. Depth is a requested SBY option for
PDR, not a bounded-proof claim. PDR counterexample reconstruction explicitly
uses `aigsmt bitwuzla` in the same SBY job; SBY otherwise defaults to Yices.
Both `yosys-abc` and `yosys-witness` must be executable alongside the resolved
Yosys installation. SBY receives their exact paths via `--abc` and `--witness`.
The observed ABC version and witness help banner, paths and SHA-256 hashes are
recorded; these are companions, not independently version-pinned tools. A
missing companion or failed identification blocks PDR. A refutation must
retain a reachable native trace; witness conversion errors are not PASS or
FAILED properties. No undefined-bit replacement or other DUT rewriting
is introduced. The native SBY timeout is the primary resource budget. Actual
binary versions, hashes, native status database, source model, traces and
logs are retained when produced. Full SVA, unbounded liveness, complete
vacuity analysis, and hard-kill of every possible orphan solver process are
not asserted as qualified capabilities. Real pinned-tool tests are mandatory.
Yosys and SBY are ISC-licensed, Bitwuzla MIT; no new proprietary license.

Doctor remains responsible for reporting installation conformity. FORMAL
checks observed executable versions and probes `help read_slang` before
starting SBY. It tries the built-in frontend first and then `-m slang` if
needed. An external plugin is not pinned by the current lock, so it is only
usable in diagnostic mode. Missing tools, unknown pinned versions and an
unavailable frontend always prevent execution. Version mismatch prevents
execution by default. To investigate a known non-pinned installation without
changing the lock or upgrading tools, explicitly use:

```bash
fx doctor --show
yosys -V
sby --version
yosys -Q -T -p 'help read_slang'
# If built-in read_slang is absent:
yosys -Q -T -m slang -p 'help read_slang'
fx formal --run --scope csr --itf all --allow-unpinned --isolated
fx formal --run --scope ip --itf all --allow-unpinned --isolated
```

`--allow-unpinned` is run-only. It permits actual proof attempts on known
mismatched versions; it neither installs a tool nor overrides a proof failure.
Even if all objectives are proven or covered, an attempt using this option
is `DIAGNOSTIC` and not eligible for acceptance. This also applies if the
observed versions happen to match. A fresh strict run is required for
eligibility. Actual compatibility with older versions is determined by the
real proof tests, not by the version probe alone.

Every attempt records `preflight.log`, observed binary paths/hashes/version
output, pin status, frontend and execution policy. If invoked, SBY's command,
`job.sby`, `sources.f`, `tool.log`, native status/model/database and available traces are
retained. A refusal or execution failure records a specific diagnostic and
`diagnostic.txt`; a generic `NOT_RUN` is not a successful proof. Native
unsupported concurrent-SVA diagnostics are distinguished from other errors.
A native PASS token without the property database is not sufficient.

The four Jinja templates own the generated inputs:

| Template | Responsibility |
|---|---|
| `formal.sv.j2` | Startup reset environment, CSR top connections or authored IP includes |
| `csr_bank.sv.j2` | Independent register-core and bank transport property groups, including reachability |
| `sby.sby.j2` | Complete SBY options, engine and Yosys script for all proof modes |
| `sources.f.j2` | Ordered source and include paths |

The task supplies metadata and budgets; it does not assemble HDL or SBY syntax.
One generated `formal.sv`, `job.sby` and `sources.f` are sufficient per attempt.
Native proof artifacts and the latest sealed result are kept for reproducibility.

The Yosys script uses `read_slang --top <module> -F ../../sources.f` from
SBY's `engine/src` directory. Absolute RTL and include paths are recorded in
`sources.f`, using Slang's command-file quoting rules rather than Yosys script
quoting. This preserves literal paths (including spaces) at this backend
boundary; other stages may have their own path constraints. Paths containing
command-file comments, environment substitutions, control characters, list
separators or glob patterns are rejected rather than expanded. Both generated
script inputs and the generated HDL are sealed with the attempt outputs. On native failure, `diagnostic.txt`
also retains the available error excerpt from the native logs.

## Result and qualification boundary

`PROVEN` requires a conclusive native prove PASS and an elaborated obligation.
`FAILED` requires an actual reachable counterexample (not an induction trace).
`UNKNOWN` includes BMC PASS (bounded_status PASS), induction not established,
and bounded cover not reached. `TIMEOUT` identifies exhausted budgets;
`COVERED` requires a native trace; `NOT_RUN` identifies missing/unsupported
obligations or execution failure. `VACUOUS` is reserved for conclusive vacuity
evidence; bounded unreached cover is not such evidence. Same-hierarchy `_A`
assertions and `_C` companion cover witnesses on identical clean snapshots
provide limited trigger reachability, not exhaustive semantic vacuity analysis.

JSON counts are property-attempt counts, not counts of unique authored labels.
Native hierarchy, status, trace and source locations are retained. Results and
accepted source Evidence are separate; historical attempts are kept, latest
per mode is shown. Changed or tampered outputs must not qualify a current run.
External RTL/RegGen/template/toolchain input hashes are checked by FORMAL views
because generic Evidence is run-local. Jobs use exact input paths and hashes;
replay requires the same source revision and tools, not a self-contained export.
The `flexsoc.formal.v2` view separates three concepts:

| Dimension | Meaning |
|---|---|
| Property outcomes | Native proof, bounded search or reachability result, with source and trace when available |
| Technical acceptance | `ELIGIBLE` only for current, complete, strict pinned prove/cover pairs for every selected target |
| Qualification | `NOT_EVALUATED`: FORMAL does not issue L2 attestations |

Per-target acceptance also checks clean upstream Filelist and, for CSR,
current CSR generation Evidence, exact dependency and executable hashes,
identical prove/cover snapshots and current authored acceptance. The model
snapshot includes the generated harness hash, top, clock mode, frontend and
exact source/config/template/lock dependencies. Shared native tools must match;
a PDR proof additionally records the ABC and witness companions while its
SMT cover does not consume those executables. Both attempts must be current and use the exact
strategy assigned to the objective. Their distinct engine provenance is not a
reason to reject otherwise identical model snapshots. IP assertions
additionally require their named companion reachability witnesses. Missing
planned targets appear in the acceptance view, not as implicit successes.
Historical records without the new provenance cannot satisfy the gate.
The gate checks the selected scope only. L2 consumes `--scope csr` prove/cover
for every selected interface; use `--scope all --itf all` only to inspect the
full optional inventory. IP attempts are not included in L2 or required to
pass. Authored source acceptance still covers the complete FORMAL source set;
changes to those inputs conservatively invalidate existing proof Evidence.
Neither a bounded PASS nor an accepted source file substitutes for a proof.
This is a technical input to the independent scoped L2 policy. See [Qualification](../../../core/qualify/readme.md). Native backend error excerpts are exposed in the result and detailed CLI view; original logs remain authoritative.

```bash
fx formal --summary --scope csr --itf all --isolated
fx formal --show --scope ip --itf reg_iface --isolated
fx formal --summary --scope csr --itf all --require-eligible --isolated
```

Summary displays property counts, native job outcomes, Evidence, observed
versions and pin policy, requested depth, timeout and measured job elapsed
seconds, and acceptance issues for each target. Elapsed job times do not
include every cost of the full workflow. Show adds
native property source locations, companion cover status, trace paths,
assumptions and the attempt directory. Missing native locations are shown
as unavailable, not fabricated. JSON retains full native details.

## Tests

```bash
python3 -m pytest -v tests/unit/dv/rtl/formal tests/e2e/ip/l2/formal
python3 -m pytest -v -rs --require-eda tests/unit/dv/rtl/formal tests/e2e/ip/l2/formal
# Explicit diagnostic test mode on a known non-pinned installation:
FLEXSOC_FORMAL_DIAGNOSTIC=1 python3 -m pytest -v -rs --require-eda \
    tests/unit/dv/rtl/formal tests/e2e/ip/l2/formal
```

The strict suite requires real pinned tools. It exercises true/false properties,
native named properties and bind elaboration, a raw concurrent assertion (must fail explicitly if not
supported), CSR and top access across Single/Multi/Ethernet and all transports,
and two small authored IP examples (Single and Ethernet). The integrated Multi
functional IP plan remains available for explicit `--scope ip` execution,
but is not part of the ordinary CSR/L2 regression. Its previous inconclusive
proofs and timeouts are not reclassified. A timeout, missing required cover
or inconclusive result fails any selected proof acceptance test. The PDR integration tests exercise a real positive proof and a real
reachable counterexample; AXI-Lite CSR E2E checks the mixed-engine acceptance
through the public lifecycle. The
CSR suite additionally exercises isolated real RTL mutations of decoder, reset,
W1C and response code; a reachable counterexample is required, not a tool error.
The positive proof, bounded search, cover witness, negative counterexample
and unbound-label checks must execute the real backend. A concurrent SVA
case may be unsupported only when its native error explicitly identifies the
limitation, not for arbitrary NOT_RUN. The environment variable above is
read by the test harness only; the production CLI always requires explicit
`--allow-unpinned` for diagnostic execution. Diagnostic tests assert that the
acceptance gate refuses the resulting proofs. `--require-eda` prevents
missing prerequisites from being treated as an acceptable test run.
