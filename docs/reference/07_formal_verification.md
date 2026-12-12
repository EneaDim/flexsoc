<a name="07--formal-verification"></a>

# 🔬 07 — Formal verification

[📚 Documentation](../readme.md) · [📖 Reference index](readme.md)

*Property-based verification · L2*

**🎯 At a glance.** Use explicit assumptions and properties to investigate design behavior with a native formal backend.

**🎓 Learning objectives.** Distinguish bounded exploration, proof, cover and inconclusive outcomes; inspect the actual property inventory and backend diagnostics.

Formal verification checks properties against a mathematical transition model of
an actual elaborated RTL design. In FlexSoC, the generated CSR integration
contract is the formal contribution required by L2. Optional authored IP and
SoC properties cover independently specified functional or protocol obligations.
Neither scope is a replacement for functional simulation, structural CDC/RDC,
timing analysis or netlist equivalence.

## 🧭 In this chapter

- [🧠 1. Engineering foundations](#1-engineering-foundations)
- [🎯 2. Scope and prerequisites](#2-scope-and-prerequisites)
- [⚙️ 3. Configuration and authored sources](#3-configuration-and-authored-sources)
- [💻 4. CLI and lifecycle](#4-cli-and-lifecycle)
- [📋 5. Generated CSR obligations](#5-generated-csr-obligations)
- [✍️ 6. Authored property semantics and elaboration](#6-authored-property-semantics-and-elaboration)
- [⚙️ 7. Native backend, provenance and execution](#7-native-backend-provenance-and-execution)
- [🧪 8. Practical authored checker example](#8-practical-authored-checker-example)
- [📊 9. Results, Evidence and eligibility](#9-results-evidence-and-eligibility)
- [🩺 10. Troubleshooting and limitations](#10-troubleshooting-and-limitations)
- [🔗 11. References](#11-references)

---

## 🎯 Choose the right formal question

| Investigation | What to distinguish |
| --- | --- |
| Bounded exploration | Behavior checked within the selected bound; not an unbounded proof. |
| Proof | Whether the property is established under the modeled assumptions. |
| Cover | Whether the target behavior is reachable under the modeled constraints. |
| Counterexample | A violating trace to inspect against the actual property and assumptions. |

The native backend outcome and FlexSoC's normalized result must be interpreted together. See the detailed outcome contract below.

<a name="1-engineering-foundations"></a>

## 🧠 1. Engineering foundations

A sequential model contains a state vector `s`, input vector `u`, transition
relation `T(s,u,s_next)` and initial-state constraint `I(s)`. An assumption
`A(s,u)` restricts the legal environment. An assertion `P(s,u)` specifies the
safety obligation; a cover `C(s,u)` requests a witness of reachability. An
assumption is not an assertion about an output produced by the DUT. Review it
against the external interface specification: restricting inputs until a
failure disappears does not establish a correct implementation.

```mermaid
flowchart LR
    INIT[Initial state and reset] --> M[Elaborated transition model]
    DUT[Actual RTL] --> M
    A[Legal environment assumptions] --> M
    M --> P[Safety assertion]
    M --> C[Reachability cover]
    P --> OUT[Proof or counterexample]
    C --> W[Witness or inconclusive search]
```

Bounded model checking asks whether a legal trace of the requested depth
contains a state violating the property. If a counterexample exists, inspect
its inputs and state history. If none is found, the result covers only the
explored bound. K-induction additionally attempts to establish an inductive
step: if the property holds over the induction hypothesis, it must hold for
its successor. A failed induction step need not be reachable from reset.

Property-directed reachability (PDR/IC3) instead constructs inductive clauses
that exclude bad states. Neither technique guarantees termination within an
arbitrary budget. Cover search has a different purpose: it requests an actual
reachable witness, for example a legal access to a particular CSR field.

| Mode | Question | Positive observation | What it does not establish |
|---|---|---|---|
| `bmc` | Can a violation be reached within the requested bound? | No counterexample within the explored bound (`UNKNOWN` with bounded PASS) | Unbounded proof |
| `prove` | Is the safety property invariant under the modeled assumptions? | `PROVEN` from conclusive native proof | Correctness outside the modeled environment |
| `cover` | Can the requested event be reached? | `COVERED` with a native witness | Universal correctness or unreachable-event proof when search expires |
| `all` | Are both safety and reachability objectives established? | Separate prove and cover records | Automatic L2 qualification |

A companion cover is useful for detecting a property whose triggering condition
was never reached. In this implementation `_A` assertion names and `_C` cover
names must refer to the same native instance and matching model snapshot. A
witness demonstrates only the stated cover condition, not a general theorem
of non-vacuity. Use a cover that expresses the intended trigger, not an
unrelated always-true condition.

<a name="2-scope-and-prerequisites"></a>

## 🎯 2. Scope and prerequisites

The selected workspace must have a current Config and Filelist. Generated CSR
proofs also require current RegGen RTL and the actual generated interface top.
The authored verification source set is separate from the functional RTL
source list; its checker/bind/harness modules are included only in proof jobs.

The [RTL design](04_rtl_design.md) chapter describes the source closure and
[Structural verification](05_structural_verification.md) covers CDC/RDC.
Formal never runs these upstream producers implicitly.

```mermaid
flowchart TD
    CFG[Config and accepted formal sources] --> PLAN[Formal target plan]
    RTL[Current Filelist] --> PLAN
    CSR[Current CSR RTL and register metadata] --> PLAN
    PLAN --> CORE[Register core]
    PLAN --> TRAN[Bank transport]
    PLAN --> TOP[Top connectivity]
    PLAN --> IP[Optional authored IP targets]
    CORE --> P[Prove and cover]
    TRAN --> P
    TOP --> P
    IP --> O[Separate optional eligibility]
    P --> E[Technical CSR eligibility]
    E --> L2[Independent L2 policy]
```

<a name="3-configuration-and-authored-sources"></a>

## ⚙️ 3. Configuration and authored sources

`fx formal --setup` creates `formal.json` and source directories, preserving
existing authored files. Repeating setup does not erase the accepted input
inventory or accept new edits. `--force` replaces only `formal.json` during
setup. Review the defaults and validate after an edit; native tools are not
launched by formal validation. The default configuration from `config.py` is:

```json
{
  "schema_version": 1,
  "depth": 32,
  "timeout_s": 120,
  "response_cycles": 12,
  "ip_top": null,
  "ip_targets": {}
}
```

| Field | Type and default | Meaning and constraints |
|---|---|---|
| `schema_version` | Integer, `1` | Required supported schema; other versions are rejected |
| `depth` | Positive integer, `32` | Requested SBY search/induction depth in model steps; not an elapsed-time limit |
| `timeout_s` | Positive integer, `120` | Seconds per native proof job; not a whole-flow timeout |
| `response_cycles` | Positive integer, `12` | Bound used in generated legal CSR response obligations; not a bus frequency |
| `ip_top` | Identifier or `null` | Explicit authored proof top; null selects the interface top |
| `ip_targets` | Mapping, `{}` | Optional named source groups; empty selects the single `ip` target |

Unknown fields, Boolean values in integer fields, invalid identifiers and
nonpositive budgets are rejected. The configuration and authored `.sv` and
`.svh` files are fingerprinted under `dv/rtl/formal/accepted`. The `ip_targets`
field may be omitted and then defaults to an empty mapping. The files live in:

```text
RUN/dv/rtl/formal/
  formal.json
  vip/          # property checker modules
  tb/           # explicit bind files
  harness/      # optional authored proof top
  assumptions/  # authored legal environment constraints
  cover/        # explicit reachability goals
  results/<interface>/<target>/<mode>/
    summary.json
    runs/<run-id>/
```

### Named authored targets

Without `ip_targets` (or with an empty object), the single `ip` target consumes
all authored FORMAL sources. An explicit nonempty `ip_targets` object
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
selected interface, clock/reset environment and filelist are unchanged.

Inline
core obligations remain in the model. This is property-set decomposition on
one real integrated DUT, not a local replacement, blackbox, abstract FIFO,
or proof of equivalence. A solver may reduce unrelated property cones, but
partitioning does not guarantee convergence. All groups are required by the
optional full IP acceptance gate, not by L2. Attempts outside the selected target plan remain historical; they cannot satisfy a current target. Changes to the plan
require explicit `--validate` and fresh attempts.

Optional group `depth`, `cover_depth` and `timeout_s` override the common
budgets (cover-specific depth overrides group depth). Explicit CLI `--depth`
and `--timeout` take precedence. `--scope ip` runs all planned IP targets;
`--target ip_frontend` selects just that objective. A 192-step, 300-second cover budget is a search bound, not a reachability guarantee.

<a name="4-cli-and-lifecycle"></a>

## 💻 4. CLI and lifecycle

Select the project workspace in the shell or with `--ws PATH` for one command.
The public workflow keeps configuration and proof execution separate:

```bash
fx config --itf tlul
fx formal --setup
cat "$FLEXSOC_WS/dv/rtl/formal/formal.json"
# Edit formal.json and optional verification HDL if needed.
fx formal --validate
fx formal --run --scope csr --itf tlul --mode all
fx formal --summary --scope csr --itf tlul --require-eligible
fx formal --show
fx formal --report
fx formal --view
```

| Option | Semantics |
|---|---|
| `--setup` | Create the formal configuration and authored folders, not results |
| `--validate` | Parse settings and inventory native property declarations, then publish accepted SHA-256 hashes |
| `--run` | Prepare and execute selected targets/modes, retaining independent attempts |
| `--summary` | Default read-only view of the latest records |
| `--show` | Detailed read-only view including native property locations, traces and diagnostics |
| `--itf` | `reg_iface`, `tlul`, `axi_lite`, `axi`, `all`; default all. Select generated interface tops in scope |
| `--scope` | `csr` (default), `ip`, `all`; CSR is required for L2, authored properties are separate |
| `--target` | One target identifier: `csr_core_<bank>`, `csr_<bank>`, `csr_top`, `ip` or an explicit `ip_<name>` |
| `--mode` | `bmc`, `prove`, `cover`, `all`; default all runs prove and cover |
| `--depth` | Positive integer run-only override of the selected job depth |
| `--timeout` | Positive integer run-only override of seconds per job |
| `--force` | Setup-only replacement of formal.json, not proof artifacts |
| `--allow-unpinned` | Run-only diagnostic execution; never eligible for strict acceptance |
| `--require-eligible` / `--no-require-eligible` | Read-only acceptance check, mode all only; disabled by default |
| `--project-root` | Repository root containing the locked libraries/templates; default enclosing FlexSoC checkout, otherwise current directory |
| `--ws` | Explicit workspace for the command |
| `--plain`, `--rich`, `--json` | Presentation only; JSON exposes native details |
| `--report`, `--view`, `--report-output` | Offline report generation, optional browser opening and independent report destination |
| `--isolated`, `--all`, `--log`, `-h`, `--help` | Shared context, read-only view controls, transcript and help; see [Workspace](../03_workspace.md) |

Setup and validate operate on the whole authored source set. Do not pass an
explicit interface, target, scope or mode to these actions. Existing CLI
preferences may select later runs and views; `--isolated` prevents preference
inheritance and persistence. The unfiltered interface scope is the supported
IP interfaces or existing SoC tops.

Generated CSR proof plans are IP-only and
do not support AXI Full. A SoC/AXI Full property job uses an authored `ip` scope
and explicit harness or bind contract. An IP without CSR banks has no eligible
CSR target under the generated L2 policy.

The CLI returns 0 when a requested run completes its selected objective. An
incomplete or failed proof execution returns 1; incompatible options return
2. Read-only views remain readable even for failed proofs. Require eligibility
when a result is intended as a gate, not simply as a historical report.

<a name="5-generated-csr-obligations"></a>

## 📋 5. Generated CSR obligations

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
independent state.

AXI-Lite AW and W are held independently and may start on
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

<a name="6-authored-property-semantics-and-elaboration"></a>

## ✍️ 6. Authored property semantics and elaboration

Use named native SystemVerilog immediate `assert`, `assume`, `cover` and
explicit bind files, or concurrent SVA actually supported by the frontend.
The complete checker and bind example in Section 8 demonstrates this contract.

Authored FORMAL checkers use named native SystemVerilog properties, not OpenTitan assertion macros. There is
no FORMAL macro activation, no `undef` of built-in macros and no change to
production `prim_assert.sv` or vendored RTL. Validation rejects assertion macros in the authored FORMAL source set.

Inline RTL macro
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
A missing bind is not evidence that the asserted behavior is correct. A source declaration must resolve to an actual native obligation.

<a name="7-native-backend-provenance-and-execution"></a>

## ⚙️ 7. Native backend, provenance and execution

The backend uses the locked Yosys 0.69 / SBY 0.69 / Bitwuzla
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
FAILED properties.

No undefined-bit replacement or other DUT rewriting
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
usable in diagnostic mode.

Missing tools, unknown pinned versions and an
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

```mermaid
flowchart TD
    C[Accepted formal configuration] --> P[Target and mode plan]
    F[Verified Filelist and register metadata] --> P
    A[Authored checker and bind files] --> P
    P --> H[Render harness and sources.f]
    H --> S[Render job.sby]
    S --> T[Toolchain preflight]
    T --> Y[Yosys read_slang]
    Y --> E{Proof engine}
    E -->|CSR AXI-Lite transport prove| ABC[ABC PDR]
    E -->|Other supported modes| SMT[SMT BMC or induction]
    ABC --> N[Native status and witnesses]
    SMT --> N
    N --> R[Reconcile named declarations]
    R --> V[Record exact dependencies and result]
```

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

<a name="8-practical-authored-checker-example"></a>

## 🧪 8. Practical authored checker example

This standalone IP demonstrates a safety assertion and a companion cover. It
is a small proof-design exercise, not a claim that the complete FlexSoC
qualification lifecycle is established. Use a new workspace and the installed
native tools described in [Installation](../01_installation.md).

```bash
export FLEXSOC_WS="$HOME/flexsoc-workspaces/formal_tiny"
fx config --init --name tiny
```

In `.fx/settings.json`, set `csr_banks` to an empty object and configure the
single clock/reset domain (preserve the remaining Config fields):

```json
{
  "csr_banks": {},
  "clock_domains": [
    {"name": "main", "clock": "clk_i", "reset": "rst_ni", "reset_polarity": "active_low"}
  ]
}
```

```bash
fx config --validate
fx rtl --setup
```

Author `design/rtl/core/tiny_core.sv` with the following module. Reset holds the
output low; every later clock sets it high.

```systemverilog
module tiny_core(input logic clk_i, rst_ni, output logic q_o);
    always_ff @(posedge clk_i or negedge rst_ni)
        if (!rst_ni) q_o <= 1'b0;
        else q_o <= 1'b1;
endmodule
```

```bash
fx rtl --validate
fx rtl --top --itf reg_iface
fx flist --setup --itf reg_iface
fx flist --validate
fx formal --setup
```

Author `dv/rtl/formal/vip/check.sv`. The history bit is initialized; on the
first active edge after reset the old register state is still visible to a
sampled immediate assertion, so the assertion must not require the new value
before that edge's update. On subsequent active edges the property requires
`q_o` to be high. The companion cover requests a reached active history
condition with high output.

```systemverilog
module tiny_check(input logic clk_i, rst_ni, q_o);
    logic past_valid = 1'b0;
    always @(posedge clk_i) begin
        past_valid <= rst_ni;
        if (rst_ni) begin
            Check_A: assert (!past_valid || q_o);
            Check_C: cover (past_valid && q_o);
        end
    end
endmodule
```

Author `dv/rtl/formal/tb/bind.sv` to attach that checker to the actual DUT:

```systemverilog
bind tiny_core tiny_check u_check(.clk_i(clk_i), .rst_ni(rst_ni), .q_o(q_o));
```

```bash
fx formal --validate
fx formal --run --scope ip --itf reg_iface --mode all
fx formal --show --scope ip --itf reg_iface
fx formal --summary --scope ip --itf reg_iface --mode all --require-eligible
```

Inspect the property and cover status, hierarchy, source position and native
witness. A conclusive run should establish the assertion and reach the stated
cover; native execution is required to establish the actual outcome.

For a
negative control in a disposable copy, invert the output term in `Check_A`,
validate the edited checker and run again. A meaningful negative result must
contain a reachable counterexample, not just a compiler error. Restore the
correct checker, validate again and produce fresh proof and cover results.

<a name="9-results-evidence-and-eligibility"></a>

## 📊 9. Results, Evidence and eligibility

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
SMT cover does not consume those executables.

Both attempts must be current and use the exact
strategy assigned to the objective. Their distinct engine provenance is not a
reason to reject otherwise identical model snapshots. IP assertions
additionally require their named companion reachability witnesses. Missing
planned targets appear in the acceptance view, not as implicit successes.

Records without the required provenance cannot satisfy the gate.
The gate checks the selected scope only. L2 consumes `--scope csr` prove/cover
for every selected interface; use `--scope all --itf all` only to inspect the
full optional inventory. IP attempts are not included in L2 or required to
pass. Authored source acceptance still covers the complete FORMAL source set;
changes to those inputs conservatively invalidate existing proof Evidence.

Neither a bounded PASS nor an accepted source file substitutes for a proof.
This is a technical input to the independent scoped L2 policy. See [Qualification](12_trace_qualification_release_and_reporting.md#qualification). Native backend error excerpts are exposed in the result and detailed CLI view; original logs remain authoritative.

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

<a name="10-troubleshooting-and-limitations"></a>

## 🩺 10. Troubleshooting and limitations

| Observation | Engineering action |
|---|---|
| `AUTHORED_INPUTS_NOT_CURRENT` | Review the modified formal source set and run `fx formal --validate`; then rerun the selected objectives. |
| Stale Filelist or CSR RTL | Correct the authored RTL/CSR sources and explicitly revalidate/regenerate their outputs before proving again. |
| Missing property or unbound checker | Compare the expected declarations with native source spans, hierarchy and bind connectivity. Do not count source labels as proofs. |
| `UNKNOWN` or `TIMEOUT` | Inspect native induction/cover logs, assumptions and selected target. A deeper search is an experiment, not a guarantee of proof. |
| `FAILED` | Follow the reachable counterexample trace. Check both RTL and the specification-derived property. |
| `COMPANION_REACHABILITY_OPEN` | Confirm same-hierarchy `_A`/`_C` association and that the actual trigger is reachable under the stated assumptions. |
| `SNAPSHOT_MISMATCH` | Ensure prove and cover consume identical current model inputs; rerun both modes. |
| `PINNED_PROVENANCE_REQUIRED` | Repair tool versions/frontend or missing companions. Diagnostic execution cannot satisfy strict eligibility. |

Formal property verification is not a full verification of all possible
algorithms or bus operations. Each result depends on the modeled reset,
clock and environment assumptions and on the supported frontend semantics.
A multiclock logical model does not model analog metastability, and a legal
CSR transaction proof does not establish physical setup/hold closure.

<a name="11-references"></a>

## 🔗 11. References

These upstream descriptions supplement the installed toolchain lock and the
actual generated proof artifacts; they do not extend the qualified scope.

- [SBY file format, modes and engine selection](https://yosyshq.readthedocs.io/projects/sby/en/stable/reference.html).
- [Native Verilog formal statements and sampled semantics](https://yosyshq.readthedocs.io/projects/sby/en/latest/verilog.html).
- [Companion cover and vacuity methodology](https://yosyshq.readthedocs.io/projects/ap120/en/latest/).
- [Bitwuzla SMT solver documentation](https://bitwuzla.github.io/docs/index.html).
- [Berkeley ABC](https://github.com/berkeley-abc/abc).

---

## 🎓 Check your understanding

1. What is the difference between a bounded PASS and a proof?
2. How can an over-restrictive assumption make a property result misleading?

**➡️ Continue:** [Next reference chapter](08_technology_and_synthesis.md).
