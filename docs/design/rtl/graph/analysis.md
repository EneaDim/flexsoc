# 🕸️ RTL graph — persistent elaborated Slang AST

## 1. Top-down data contract

`fx graph` is a **design RTL task**, not a lint renderer and not a CDC/RDC
waiver engine. It compiles the selected top with the canonical, validated
`rtl.f` and retains **the complete, original elaborated Slang AST** for reuse.
Slang's official [`--ast-json`](https://www.sv-lang.com/command-line-ref.html)
serializes the post-elaboration design; source information is requested with
`--ast-json-source-info`. A smaller, explicitly conservative JSON index supports
SDC and later connectivity analyses without reparsing SystemVerilog text.

```mermaid
flowchart TD
    RTL[IP top / RTL sources / pinned dependencies] --> FL[fx flist / canonical rtl.f + hashes]
    FL --> GRAPH[GraphTask: validate then run Slang]
    GRAPH --> AST[design/rtl/interfaces/itf/graph/ast.json / unmodified Slang AST]
    AST --> INDEX[analysis.py: event/control roles and symbols]
    INDEX --> CONES[io_cones.py: combinational fan-in/out to first/last FF]
    CONES --> CLOCKS[Transparent and inverted output clock proof]
    CONES --> MIX[Mixed FF and boundary feedthrough: compare clock domains]
    CONES --> USE[Input data sink in the selected elaboration]
    USE --> JSON
    CONES --> JSON[design/rtl/interfaces/itf/graph/graph.json / fingerprints + boundary index]
    MIX --> JSON
    CLOCKS --> JSON
    JSON --> SDC[fx sdc: pin roles / domain candidates / preflight]
    AST --> CDC[CDC / RDC tasks]
    JSON --> CDC
    GRAPH --> LOG[design/rtl/interfaces/itf/graph/slang.log]
    FL --> LINT[fx lint / independent native diagnostics]
```

```mermaid
flowchart LR
    CLI[fx graph] --> API[GraphAPI]
    API --> EX[LocalExecutor]
    EX --> TASK[GraphTask]
    TASK --> SLANG[Slang native process]
    TASK --> RESULT[GraphResult and saved snapshot]
    RESULT --> CLI
```

**Execution contract.** No `--setup`: Filelist and Graph have no authored files
or commands to prepare. `--run` is the only producer and launches Slang once
for its operation. `--validate` is a **read-only check of generated results**,
not Evidence acceptance of authored files. `--summary` and `--show` read
without writing or invoking tools. Graph consumes an existing clean Filelist
snapshot; it does not run Filelist. API invokes the Executor exactly once;
tasks run native tools directly, retaining diagnostics and publishing their
own results. Slang lint may reuse the graph recording logic without launching
another elaboration. No SoC orchestration is involved.

## 2. Reusable evidence

For each selected `reg_iface`, `tlul`, `axi_lite` or `axi`:

| Artifact | Contents |
| --- | --- |
| `<run>/design/rtl/graph/<itf>/ast.json` | Complete native Slang AST, including elaborated hierarchy and source metadata |
| `<run>/design/rtl/graph/<itf>/graph.json` | Index of boundary ports, edge events, directly observed clock sources; hashes of AST, filelist and sources |
| `<run>/design/rtl/graph/<itf>/slang.log` | External-tool stdout, stderr and command for debugging |

`graph.json` distinguishes: **pin direction**, **candidate clock/reset role**,
**clock_sources** for direct symbol-bound accesses and aliases, and **observed edge
controls** with instance paths. It does *not* erase or rewrite the native AST.
The index schema is `flexsoc.rtl.graph.v7`. Earlier v1–v6 indexes become
`STALE` and need re-elaboration because the analysis semantics changed. `PASS` means a valid graph was serialized and the inputs are current;
`STALE` means source/filelist/AST evidence changed. `summary/show` are read-only.
Slang elaboration errors cause a failed `--run`, never a false `PASS`.

## 3. Conservative scope of inference

**Output clocks (R098).** A separate backward traversal recognizes an output
as a clock only when *every* driver on the path is a transparent wire or
single-bit `BitwiseNot` inversion and all paths terminate on the *same*
elaborated top **clock-candidate input**. The graph records the source input,
inversion parity, and role (`forwarded-clock` or `inverted-clock`). Multiple
drivers, mixed clock sources, procedural/FF drivers, unknown operations,
cycles and missing symbols are not silently converted to clocks. The
consumer can construct a reviewed `create_generated_clock` from the
configured source clock without guessing a frequency from a signal name.
This structural proof is not a netlist STA or gate-level clock-propagation
report; final legality must be verified with the target timing engine.

The boundary index follows identities (`Port.internalSymbol`, `NamedValue`,
`Instance.connections`) through nested instances, including direct
`ContinuousAssign` aliases and simple generated scopes. **Slang distinguishes
`Port.addr` from `Port.internalSymbol`; only the latter refers to the signal
seen inside a module.** Edge-triggered process controls are recorded; a
single positive edge is a **clock candidate** while a lone negative edge
without independent reset evidence is **edge-ambiguous**; for multiple event edges,
a signal tested by the *first, simple* procedural guard is a **reset
candidate** while the other edges are clock candidates. Compound guards,
nested branches and multi-edge processes without one unambiguous guard stay
**edge-ambiguous**, never classified according to the order of sensitivity
list entries. Scalar `~rst_n` and `!rst_n` guards are both recognized from
Slang unary expression nodes; vector or compound guards remain ambiguous.
**Candidate is not proof** of reset semantics, clock
polarity, derived/generated clock or asynchronous relationship. The classifier
uses the *complete elaborated process event list*, including signals not bound
to a top-level input; otherwise a reset beside an internally generated clock
could be misclassified as a clock. The index preserves these unresolved internal
events (instance, Slang signal label, edge) for review. Only an explicitly
observed boundary source becomes a boundary clock candidate. These require
ClockConfig, architectural review and later graph/CDC/RDC analyses.

Data-port domain evidence is derived through **directed, elaborated combinational
signal dependencies** across `ContinuousAssign`, compatible procedural
assignments and hierarchical `Port.internalSymbol` connections. An **input**
is followed forward only as far as the first FF that reads it; an **output**
is traced backward only as far as its last driving FF. Sequential outputs are
*frontiers*, not transparent wires. `io_clock_sources` lists all discovered
boundary source clocks, `io_clock_complete` tells whether the entire register
frontier is resolved, and `io_frontier` / `io_register_events` expose the
provenance. An unresolved clock next to a resolved one makes a cone partial,
never a guessed single-domain assignment.

**Mixed FF + feedthrough cones (R099).** A boundary output may depend on both
an internally registered signal and a combinational path from another boundary
input. `io_feedthrough_inputs` lists those inputs. The output can use one
*reviewable* I/O timing reference only when it has at least one resolved FF
source, those FF paths agree on one clock, and **every** feedthrough input has
its own complete, single-clock first-FF frontier matching that clock. The
index records `io_reference_kind=mixed-ff-feedthrough`; CLI `FF proof=MIXED`
explicitly distinguishes this assumption from pure `PROVEN` FF provenance.
A mismatched, unknown or multi-domain input makes the output partial.
A **pure combinational passthrough without any output FF source** remains
unassigned: a capture clock on some other path cannot prove a launch clock
for that output. The rule uses elaborated symbol paths and never pin names.

This is *not* external board timing characterization: the captured FF identifies
an internal receiving clock, not automatically the external launch clock used
by `set_input_delay`. SDC can use it as a visibly labeled **planning assumption**
subject to the interface contract. Clock gating/derived clocks, unsupported
expressions, memories, encrypted blocks, inouts and incompatible clock cones
may remain without an automatically provable timing reference. The task
**does not guess from pin names** or simple signal prefixes; multi-clock
uncertainty stays visible. An output clock remains an *output pin* for SDC;
`create_generated_clock` requires a verified architecture.

This is a **first reusable elaboration artifact**, not a completed CDC/RDC
connectivity engine. Source closure and version pinning remain the responsibility
of `fx flist`; tool availability and exact AST shape must be verified with the
pinned Slang build in the user's WSL environment.

## 4. Commands and lifecycle

```bash
cd ~/github/flexsoc
fx flist --validate --itf reg_iface

fx graph --run --itf reg_iface        # execute Slang via Executor and save both JSONs
fx graph --summary --itf reg_iface    # cached status, read-only
fx graph --validate --itf reg_iface   # concise freshness check, read-only; nonzero if stale/missing
fx graph --show --itf reg_iface       # pins, roles and clock/event evidence
fx graph --show --itf reg_iface --json

# SDC consumes a current Graph. Run Graph explicitly when needed.
fx sdc --run --itf reg_iface              # generate editable SDC from clean Graph
fx sdc --validate --itf reg_iface         # accept SDC after review/edit
fx sdc --show --itf reg_iface

# Lint publishes independent diagnostic Evidence, not Graph.
fx lint --run --itf reg_iface
```

After `fx config --itf reg_iface`, `fx graph --run`, `--summary` and `--show`
use the saved workspace interface unless the invocation supplies `--itf`.
This changes the selected evidence, not the RTL/SoC design intent. See
[central interface selection](../../../config/readme.md).

`fx graph` defaults to `--summary`, following other FlexSoC tasks. Run the
same command for `tlul` and `axi_lite` when those interfaces have clean
filelists. A missing or stale filelist must be repaired explicitly, not
silently regenerated by `fx graph`. No PDK or STA claims are derived from
elaboration success.

## 5. Development and next steps

The implementation is intentionally split into small, documented phases:

- `tasks/design/rtl/graph/graph.py`: lifecycle, Executor dispatch, atomic
  evidence publication, freshness fingerprinting.
- `tasks/design/rtl/graph/analysis.py`: read-only extraction of event/control
  roles and direct boundary identities from Slang JSON.
- `tasks/design/rtl/graph/io_cones.py`: read-only hierarchical combinational
  dependencies, FF frontiers and completeness evidence for data ports.
- `api/design/rtl/graph/api.py`: typed API, Executor injection.
- `interfaces/cli/design/rtl/graph/command.py`: CLI options and rendering.

Any future analysis of clock muxes, reset cones, combinational paths or CDC/RDC
must operate on the saved full AST and publish separate evidence, without
silently changing SDC intent or the current graph index contract. Likewise,
refactoring functional DV, TB structure and models will require separate,
regression-tested changes to preserve the existing working flows.

## Slang AST vs derived graph

**The primary evidence is Slang's `ast.json`**, produced by the native
`--ast-json --ast-json-source-info` options after full elaboration.
`graph.json` is a **FlexSoC-generated index**, not a second AST or a Slang
command. Both are preserved. Refer to Slang's [user manual](https://www.sv-lang.com/user-manual.html)
and [CLI reference](https://www.sv-lang.com/command-line-ref.html).

Slang does not directly label a signal as clock or reset. The index merges
observed event controls and symbol connectivity while keeping the separately
**configured intent** visible in `fx graph --show`. A `PASS` graph indicates
successful elaboration and indexing, not that every domain has been proved.

For future deeper analysis, [`slang-netlist`](https://www.jameswhanlon.com/slang-netlist/user-guide.html)
can report drivers, register clocks and fan-in/fan-out, but it is a **separate
project**, not a built-in option of `slang`. R093 deliberately adds no such
dependency. Complex logic and clock muxes require further CDC/RDC evidence.

## 6. Validation and portability

The R095 regression is **topology-based**, not IP-specific. It tests a
multi-edge process with one *unbound internal clock* and one reset reachable
from a top input, with both possible event orders; compound and nested guards
must not be treated as reset proof. Unresolved events are retained in
`graph.json` for deeper analysis instead of being promoted to an invented
boundary clock. Cached v4 evidence is invalidated by schema v5.

The uploaded 13.2 MB Slang Ethernet AST (57 elaborated instances) served as an
additional real-world regression. With the generic algorithm, `phy_rst_i`
is classified only as a reset candidate, while `phy_gtx_clk_i` and
`phy_gmii_rx_clk_i` remain clock candidates. **No module/port names, Ethernet
patterns or special-case mappings appear in the implementation.**

Neither Slang nor the graph invents clock periods or I/O delay budgets; any
clock/reset names absent from the top must be corrected in the central
configuration before generating SDC. A newer graph index does not rewrite
existing SDC files: run `fx sdc --validate` after updating the graph and
correcting configuration; regenerate explicitly only when desired.

## 7. First-register I/O fan-in/fan-out

```mermaid
flowchart LR
    I[Boundary data input] --> C[Combinational net / child port / expression]
    C --> FF[First sequential capture: clock identity]
    FF --> P[Graph port io_clock_sources + completeness]
    Q[Last sequential launch: clock identity] --> O[Combinational path to boundary output]
    O --> P
    P --> S[SDC: domain planning + explicit external timing assumptions]
```

This analysis is deliberately independent of the IP's naming conventions.
It does not propagate data dependencies *through* a flip-flop, does not make a
clock alias through a logic gate, and retains multiple candidate clocks rather
than selecting the first in source order. The full native `ast.json` is always
kept. Regeneration changes only the derived index schema and causes existing
SDC evidence to become `STALE`; `fx graph --show` and `fx sdc --show` never
rewrite an authored constraint file.

## Elaborated input usage (Graph v8)

The `io_data_sink` field on each **input** reports either `observed` or
`none-observed`. Graph follows elaborated hierarchical and combinational data
connections until an actual sequential reader or an observable top-level
output. A connected child input port *alone* is not an active consumer. This
uses the existing `io_cones.py` dependency graph; SDC never reopens `ast.json`.

`none-observed` is specific to the **selected elaboration** (parameters,
preprocessor defines and top), not a claim that the input is unused in every
RTL configuration. It does not prove that every primitive or timing arc is
modeled: functional lint and physical STA still have their own roles. Inputs
whose only observed use is a clock or reset are instead handled by the
existing control/evidence logic. `fx graph --show` labels an unconsumed data
input with `FF proof = NO SINK`.

For example, an elaboration-time GMII/MII selection may make a PHY clock
input genuinely inactive in one variant and actively drive registers in
another. Graph derives this distinction from live elaborated links, **not**
from Ethernet names or per-IP settings. No RTL modification is required to
represent the inactive boundary fact.

## Graph validation

`fx graph --validate --itf reg_iface` reads the persisted graph and its
input hashes without rerunning Slang or rewriting any artifact. It prints one
status line (`PASS`, `STALE`, or `NOT_RUN`) instead of duplicating the `--show`
view. An invalid JSON index is `STALE`; regenerate with `fx graph --run`.
The command returns a nonzero exit status unless the graph is `PASS`.


## Filelist and graph: explicit post-run acceptance

Neither stage has `--setup`: the Slang invocation is built directly from the
selected IP and RTL sources. Execute the two stages explicitly, in order:

```bash
fx flist --run --itf reg_iface
fx flist --validate --itf reg_iface
fx graph --run --itf reg_iface
fx graph --validate --itf reg_iface
fx flist --summary --itf reg_iface
fx graph --show --itf reg_iface
```

`--run` executes Slang and saves the technical output and log. It does **not**
automatically accept that output. `--validate` is the explicit post-run
acceptance of `rtl.f`/`rtl.f.json`/`slang.log`, or of
`ast.json`/`graph.json`/`slang.log`, using the generic Evidence SHA record.
`--summary` and `--show` never invoke Slang or update hashes. A file produced
but not accepted is `UNVALIDATED`; editing it after acceptance makes it
`STALE`. Graph requires an accepted, fresh filelist and never invokes
Filelist itself. These rules apply to each RTL interface independently.

**CLI exit status:** A successful `fx graph --run` returns exit code 0 with state `GENERATED`; it does not accept Evidence. Run `fx graph --validate` separately to accept generated AST, index and log. Unresolved internal events remain in the saved graph and are diagnostic rather than automatically fatal. Tool failures and invalid inputs return nonzero.

### Shared recorded Graph reader

The `Graph` domain object verifies recorded structural artifacts against the
`Filelist` source closure. Downstream consumers call `inspect()` and consume the
recorded structural result; only GraphTask's explicit run operation elaborates
RTL through Slang. AST/CST extraction and boundary normalization remain shared
with RTL Top generation. SDC and TB use the same clock/reset reconciliation;
neither needs to regenerate the other stage. The recorded Graph schema is
unchanged.
