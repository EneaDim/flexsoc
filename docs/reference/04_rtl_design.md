<a name="rtl-design-register-integration-and-structural-elaboration"></a>

# 🏗️ RTL design, register integration and structural elaboration

[📚 Documentation](../readme.md) · [📖 Reference index](readme.md)

*Digital hardware design · L2*

**🎯 At a glance.** Move from functional behavior to a concrete RTL structure, source closure and timing intent.

**🎓 Learning objectives.** Connect register descriptions, authored RTL, generated interface collateral, Filelist, Graph and SDC without confusing generation with verification.

This chapter owns the public `csr`, `fsm`, `rtl`, `flist`, `graph` and `sdc`
commands. Start with a configured [workspace](../03_workspace.md). Read the
[Specification](02_specification.md) and [Model](03_model_and_model_tests.md)
chapters to establish the behavioral contract before selecting hardware.

## 🧭 In this chapter

- [📘 1. From numerical behavior to hardware](#1-from-numerical-behavior-to-hardware)
- [📋 2. CSR: one hardware/software register contract](#2-csr-one-hardwaresoftware-register-contract)
- [🔁 3. FSM: explicit transition specification](#3-fsm-explicit-transition-specification)
- [🏗️ 4. RTL core and bus-specific top](#4-rtl-core-and-bus-specific-top)
- [✍️ 5. Filelist: authoritative source closure](#5-filelist-authoritative-source-closure)
- [🕸️ 6. Graph: reusable elaborated structure](#6-graph-reusable-elaborated-structure)
- [⏱️ 7. SDC: editable timing intent](#7-sdc-editable-timing-intent)
- [🩺 8. Shared CLI behavior and diagnosis](#8-shared-cli-behavior-and-diagnosis)
- [🔗 9. Technical references](#9-technical-references)
- [✍️ Authored IP structure: Single, Multi and Ethernet](#authored-ip-structure-single-multi-and-ethernet)
- [🧪 Worked project: generated FSM controller](#worked-project-generated-fsm-controller)

---

<a name="1-from-numerical-behavior-to-hardware"></a>

## 📘 1. From numerical behavior to hardware

A mathematical operation does not determine its implementation. Decide the
word widths, storage, clock boundaries, pipeline latency, initiation interval,
reset values and resource sharing. A folded N-tap FIR can use one multiplier
and accumulator over N successive cycles rather than N parallel multipliers;
this reduces arithmetic concurrency, not necessarily total silicon area. Its
control must prevent accepting a new sample before the resources are available.

The model may operate atomically, while the RTL must preserve ordering and
observable state under backpressure. Area and maximum frequency require mapped
and physical measurements, not estimates from the RTL structure alone.

```mermaid
flowchart LR
    SPEC[Requirements and numerical model] --> CORE[Authored functional core]
    HJSON[Authored register banks] --> REG[Generated register RTL]
    FSM[Optional state machine specification] --> CORE
    CORE --> TOP[Selected interface top]
    REG --> TOP
    TOP --> FL[Resolved filelist]
    FL --> G[Elaborated graph]
    G --> SDC[Editable constraints]
    FL --> LINT[Lint]
    G --> DV[Structural and functional verification]
    SDC --> ASIC[Technology mapping and timing]
```

Separate combinational next-state logic from sequential updates; use explicit
signed extension before multiplication or addition, sized constants and
intentional truncation at the fixed-point boundary. Reset registers and
control state according to the specification, not merely to silence a linter.

For synchronous ready/valid transfers, data is accepted on an active edge
with both signals asserted; a stalled producer must preserve its offered
transaction until it is accepted when the protocol requires that behavior.
Distinguish acceptance, internal completion and delivery.

<a name="2-csr-one-hardwaresoftware-register-contract"></a>

## 📋 2. CSR: one hardware/software register contract

## 🧭 Design artifact map

| Artifact | Question it answers |
| --- | --- |
| CSR / FSM | What is the authored register or state-transition contract? |
| RTL and interface top | What hardware implements the contract? |
| Filelist | Which sources and ordering define the design closure? |
| Graph | What structure is observed after elaboration? |
| SDC | What timing intent is declared for downstream analysis? |

Generate and inspect each artifact through its owning operation; none is a substitute for verification.

<a name="csr"></a>

Register addresses are offsets within a bank. The SoC integrator assigns each
instance's base address later. HJSON describes register width, offsets, field
bits, software/hardware access, reset values and update semantics. A status
field driven by hardware must not be interpreted as software configuration.
Write-one-to-clear events are not ordinary read-modify-write registers; a
read value written back may clear unrelated events.

```mermaid
flowchart TD
    H[Bank HJSON] --> A[Structural validation]
    H --> R[RegGen parser and generators]
    R --> RTL[Register package and core]
    R --> SW[C offsets and driver]
    R --> DOC[Register Markdown and SystemRDL]
    R --> PY[Python register map]
    CFG[Config bank and clock bindings] --> PY
    RTL --> TOP[Interface integration]
    PY --> TB[Protocol-independent DV access]
```

### Authored inputs and configuration

`design/rtl/csr/<block>.hjson` is authored. The file stem must match `name`.
Without explicit `csr_banks`, setup creates the default bank using Config
`name` (or preserves an existing inventory). With `csr_banks`, the configured
block names must match the complete HJSON inventory. An explicitly empty bank
mapping means a CSR-free core; skip CSR operations in that design. Bank names,
clock domains and external bus prefixes are independent. See the [Config
schema](../03_workspace.md) for all binding fields.

The scaffold contains RegGen metadata (`human_name`, descriptions, `cip_id`,
revision information, `clocking`, `bus_interfaces`), `regwidth` and an empty
`registers` list. Keep the local register clock/reset `clk_i`/`rst_ni` and
internal `reg_iface` device interface for the generated integration contract.
The following register list illustrates a configuration and status bit:

```hjson
registers: [
  { name: "CTRL", desc: "Configuration", swaccess: "rw", hwaccess: "hro",
    fields: [{ bits: "0", name: "ENABLE", desc: "Enable", resval: "0" }] }
  { name: "STATUS", desc: "Hardware status", swaccess: "ro", hwaccess: "hwo",
    fields: [{ bits: "0", name: "BUSY", desc: "Busy", resval: "0" }] }
]
```

`bits` selects a bit or range; reset values must fit the declared field.
Declare reserved holes, field access (`rw`, `ro`, `rw1c`, etc.), hardware
updates and strobes (`hwext`, `hwqe`, `hwre`) deliberately. Full HJSON register
semantics, multireg and window rules belong to the vendored RegGen schema,
not a second FlexSoC parser. Structural validation rejects duplicate keys,
incorrect bank identity, non-list/non-mapping registers and nonpositive
`regwidth` (default 32 if absent). C and Python generators support 32-bit
maps only. Structural acceptance does not run RegGen.

### CLI and operation sequence

From the repository root with `FLEXSOC_WS` selected:

```bash
fx csr --setup
# Complete each HJSON bank in design/rtl/csr/ before acceptance.
fx csr --validate
fx csr --rtl
fx csr --sw
fx csr --py
fx csr --doc
fx csr --export
fx csr --show
```

| Option | Meaning and effect |
| --- | --- |
| `--setup` | Create missing bank scaffolds; no acceptance |
| `--validate` | Check authored HJSON and accept the exact source inventory |
| `--rtl` | Run RegGen `-r`, generate register packages and cores |
| `--sw` | Run `--cdefines`, add C driver per bank |
| `--doc` | Run RegGen documentation generator `-d` |
| `--export` | Run `--systemrdl` |
| `--py` | Use vendored RegGen parser, generate the Python map and driver |
| `--summary` / `--show` | Read counts/paths and authored acceptance; no generation |
| `-f`, `--force` | Replace scaffold or generator-owned files; inspect changes first |

Each production action is independent and requires valid sources, not prior
acceptance or Model execution. The generators stage outputs for every bank
before publication. Existing generated outputs require explicit replacement;
unknown or unsafe output files are not overwritten. The native RegGen path is
`vendor/opentitan_reggen/util/regtool.py` and uses the selected Python
environment; each external RegGen invocation has a 120-second timeout. Missing
RegGen/dependencies, invalid HJSON or native failure are distinct diagnostics.
Do not treat a generated scaffold as a verified register implementation.

### Artifacts, drivers and Evidence

| Path under `design/rtl/csr/` | Contents |
| --- | --- |
| `*.hjson` | Authored banks |
| `rtl/<block>_reg_pkg.sv`, `<block>_reg_core.sv` | Generated package and register core |
| `sw/<block>_regs.h`, `<block>.h`, `<block>.c` | Register constants and 32-bit C access |
| `doc/<block>.md` | Generated register reference |
| `rdl/<block>.rdl` | SystemRDL representation |
| `py/<name>_regmap.py` | One generated map for the design, including configured banks |

C drivers bind an instance base address; initialization does not write the
hardware. For a bank named `uart`:

```c
#include "uart.h"
uart_device_t uart0;
uart_init(&uart0, uart0_base);
uint32_t ctrl = uart_read32(&uart0, UART_CTRL_REG_OFFSET);
```

The caller supplies `uart0_base`; use distinct bases for distinct instances.
A generated driver performs aligned volatile register accesses, not device
initialization, FIFO readiness, memory barriers or semantic side-effect
inference. The Python map likewise separates access metadata from the actual
transport; functional verification binds the bus implementation to it.

Authored Evidence lives at `.fx/evidence/design/rtl/csr/`, with independent
recorded producer entries for `rtl`, `sw`, `doc`, `export` and `py`. Python
also records Config. A source change invalidates affected collateral; accepting
the edited HJSON does not regenerate outputs. A clean register RTL result is
required by top generation for CSR-enabled IPs.

<a name="3-fsm-explicit-transition-specification"></a>

## 🔁 3. FSM: explicit transition specification

<a name="fsm"></a>

A finite-state machine separates state storage from transition selection and
output behavior. The optional generator uses an ordered transition list and a
state/output table; it is not required for hand-authored RTL controllers.

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> BUSY: start_i
    BUSY --> IDLE: done_i
    IDLE --> IDLE: otherwise
    BUSY --> BUSY: otherwise
```

### Input format and generated semantics

`design/rtl/fsm/controller/controller.txt`:

```text
IDLE -> BUSY : "start_i";
BUSY -> IDLE : "done_i";
```

`design/rtl/fsm/controller/controller.csv`:

```csv
StateName,busy_o
IDLE,0
BUSY,1
```

TXT accepts optional semicolons, blank lines and `#`/`//` comments. CSV accepts
comma or semicolon separators, without quoted fields. The first state row
specifies the asynchronous active-low reset state and row order determines
binary encoding. Functional input names are derived from guards. Guards support
single-bit identifiers, `0`, `1`, parentheses and NOT (`~`, `!`, `not`), AND
(`&`, `and`), XOR (`^`, `xor`) and OR (`|`, `or`) with bitwise precedence.

First true guard wins; a constant `1` must be the sole outgoing transition.
Unselectable/shadowed edges and invalid identifiers are rejected. The generated
module uses `clk_i`, `rst_ni`, `state_o`; outputs are registered according to
the selected state, no active guard retains state, and illegal encodings
recover to the reset state. The state graph must be strongly connected.

### CLI, generation and publication

```bash
fx fsm --setup --name controller
# Write controller.txt and controller.csv as above.
fx fsm --validate --name controller
fx fsm --run --name controller
fx fsm --show --name controller
fx fsm --run --name controller --publish-rtl --publish-dv
```

`--name` identifies the folder and generated module. `--setup` preserves
existing authored inputs; `--validate` parses and accepts them. `--run` requires
current accepted inputs; `--summary` and `--show` inspect recorded status,
with the latter including the transition patterns. Optional `--publish-rtl`
and `--publish-dv` require `--run`. Repeat publication flags on later
runs to keep recorded copies current. The generator replaces only recorded,
unchanged outputs or recreates missing outputs, never unowned edits.

The directed Chinese Postman walk balances in/out degree using shortest paths
and minimum-cost assignment (SciPy), then traverses an Eulerian multigraph.
For every chosen edge, a Boolean truth-table search selects values that also
disable higher-priority guards. This is exhaustive in guard variables and
suited to small controllers. It guarantees the authored walk, not exhaustive
state-space or temporal proof of the final integrated design.

| Output under `design/rtl/fsm/<name>/` | Meaning |
| --- | --- |
| `<name>_pkg.sv` | Encoded state enumeration |
| `<name>.sv` | Clocked logic and transition selection |
| `<name>.gv` | DOT graph; optional visualization with Graphviz |
| `<name>_patterns.json` | Cycle-level input and expected state/output records |

RTL publication copies the SV files to `design/rtl/core/`. DV publication
creates `dv/rtl/functional/scenarios/fsm_<name>_transitions.py` and
`<name>_patterns.json`. It does not configure direct-pin bindings, accept RTL,
generate an interface top or simulate the scenario. Read both the authored and
recorded FSM Evidence; a pattern file is planned stimulus, not observed coverage.
The [FSM project example](#worked-project-generated-fsm-controller) shows the direct-pin integration.

<a name="4-rtl-core-and-bus-specific-top"></a>

## 🏗️ 4. RTL core and bus-specific top

<a name="rtl-design"></a>

```mermaid
flowchart LR
    BUS[External bus] --> ADAPTER[Selected bus frontend]
    ADAPTER --> REG[Local reg_iface register core]
    REG --> R2H[reg2hw configuration]
    R2H --> CORE[Functional core]
    CORE --> H2R[hw2reg status]
    H2R --> REG
    PINS[Functional inputs and outputs] --- CORE
```

`design/rtl/core/` owns the functional RTL, headers and data. By default the
entry is `<name>_core.sv` / `<name>_core`. Select a different file and module
independently with Config (`--core-file`, `--core-module`). The public top
still uses Config `name`. Add all authored supporting files before acceptance.
For a CSR-free core the selected variant exposes functional ports directly.
For independent module development, set `rtl_core.module` equal to Config
`name`, declare `csr_banks: {}` and explicit `clock_domains` (empty only for
a clockless module), and select `--itf direct` on downstream stages. The
original authored file is the elaboration entry: do not run `rtl --top`.
The direct scope does not extend the qualification bus set. See the
[bottom-up module tutorial](../tutorials/06_bottom_up_module.md).
For a banked core, the Config `csr_banks` binding selects its block, domain,
core `reg2hw`/`hw2reg` ports and bus prefix. Shared resets and active-high reset
conversion at the register boundary are supported; no CDC logic is inserted.

```bash
fx rtl --setup
# Complete the selected core entry and authored supporting modules.
fx rtl --validate
fx rtl --top --itf reg_iface
fx rtl --top --itf tlul
fx rtl --top --itf axi_lite
fx rtl --show
```

| Option | Meaning |
| --- | --- |
| `--setup` | Scaffold selected functional entry; no acceptance |
| `--validate` | Accept all authored core files; no native elaboration |
| `--top` | Generate one selected interface using Slang AST/CST and clean CSR RTL if applicable |
| `--itf` | `reg_iface` (default), `tlul`, `axi_lite` |
| `--summary`, `--show` | Read authored inventory and recorded interface states |
| `-f`, `--force` | Explicit replacement of scaffold or selected interface outputs |

Top generation checks actual inputs, not prior core acceptance or Spec/Model.
Slang AST gives resolved port directions and types; CST retains symbolic ANSI
widths and parameter declarations. Unsupported parameterized non-ANSI or
interface boundaries produce diagnostics rather than silently freezing widths.
Generated wrappers forward parameters and instantiate the authored core as
`u_core`. TL-UL uses the vendored OpenTitan frontend; AXI-Lite uses PULP
`axi_lite_to_reg` and type definitions. Compile exactly one variant: all define
the same public module name. Full AXI is a downstream interface selection for
SoC flows, not a fourth IP `rtl --top` variant.

```text
 design/rtl/
 ├── core/                         authored core and supporting sources
 ├── csr/rtl/                      shared register packages and cores
 └── interfaces/<itf>/
     ├── <name>.sv                 generated public top
     └── csr/                      generated bank frontends and AXI-Lite packages
```

Core acceptance and `design/rtl/interfaces/<itf>` producer Evidence are
independent. Changing Config, HJSON, generated CSR RTL or the core inventory
may invalidate the top. Regenerate only the selected variant when needed;
`--force` on top generation does not edit the authored core. A successful top
publication does not establish full source closure, bus correctness or L2.

<a name="5-filelist-authoritative-source-closure"></a>

## ✍️ 5. Filelist: authoritative source closure

<a name="filelist"></a>

A source list is a dependency closure, not every SystemVerilog file in a
repository. Compilation order matters for packages, macros and includes.
Filelist starts from the selected public top and finds actual dependencies
using Slang. It works for IP or SoC; an authored IP core producer is not a
universal prerequisite. With no source seed, FlexSoC adds the configured core
entry, authored `.sv`/`.v` units and relevant generated packages. The optional
`.fx/rtl/<itf>/inputs.f` lists ordered run-relative units and `+incdir+`
paths, one entry per line; it is a seed, not the output filelist. Library roots
come from the repository and vendor tree. Slang uses `--top`, `--timescale=1ns/1ps`,
`--Mmodule`, `--Minclude`, `--depfile-trim` and `--depfile-sort` with a
180-second closure timeout. AXI-Lite interface declarations required by the
simulator are retained when the adapter is present.

```bash
fx config --itf tlul
fx flist --setup
# Review/edit the workspace-relative inputs.f if required.
cat "$FLEXSOC_WS/.fx/rtl/tlul/inputs.f"
fx flist --validate
fx flist --show
```

`--run` records `rtl.f`, `rtl.f.json` and `slang.log` under
`design/rtl/interfaces/<itf>/flist/`. The JSON manifest retains Slang version,
ordered source/include hashes, seed hash and filelist hash; the generic
Evidence seals local inputs and outputs while the manifest checks external
vendor sources. `--setup` creates the optional ordered source seed using
current explicit sources; it preserves existing seeds. The selected top and
library lookup remain automatic. A new seed is authored intent, not a
resolved closure. Once the seed exists its order and source selection are
explicit: add new compilation units to it when required. `--validate`
resolves a missing or stale closure with Slang, then records current source
and output hashes. For a current closure it renews the unchanged Evidence
record without launching Slang. An altered generated filelist, manifest or
log must not be reaccepted: use `--run --force` to regenerate the output.
`--summary`/`--show` inspect; `--force`
allows replacement on run. `--project-root` selects the library repository;
`--itf` accepts `reg_iface`, `tlul`, `axi_lite`, `axi`. Missing/changed sources,
a changed seed or newly discovered authored units can invalidate closure;
corrupt output or manifest is not repaired by inspection. Inspect `slang.log`
for missing modules/includes and invalid compilation order; fix inputs first.

<a name="6-graph-reusable-elaborated-structure"></a>

## 🕸️ 6. Graph: reusable elaborated structure

<a name="graph"></a>

```mermaid
flowchart TD
    F[Verified source closure] --> S[Slang elaboration]
    S --> A[Full native AST]
    S --> C[Transient CST]
    A --> I[Structural index]
    C --> I
    I --> B[Boundary and symbolic types]
    I --> E[Edge events and clock reset roles]
    I --> P[First and last register cones]
    B --> TB[Testbench wrapper]
    E --> SDC[Timing planning]
    P --> SDC
    A --> CR[CDC and RDC]
```

`fx graph --run` consumes a clean Filelist and runs Slang once for the
selected top; native AST source information and disabled instance caching
preserve structural identity. The transient CST supplements symbolic port
widths, dimensions, parameters and imports; unsupported boundary generation
is recorded as a diagnostic instead of guessed. `ast.json.gz`, `graph.json`
and `slang.log` are written under `design/rtl/interfaces/<itf>/graph/` and
recorded under `design/rtl/graph/<itf>`. Native AST bytes are stored losslessly in gzip; historical schema-1 `ast.json` remains readable without migration. The compact
index is reused by readers rather than re-elaborating the bare DUT.

### Clock, reset and data inference

The structural traversal follows elaborated symbol identities (including
`Port.internalSymbol`, not the port declaration address), aliases and instance
connections. A positive edge is a clock candidate; a single unexplained
negative edge remains ambiguous. Multi-edge events can identify a reset when
one edge is paired with an unambiguous leading procedural guard; compound or
nested guards and unresolved internal events are retained for review. The
complete event list matters, not sensitivity-list order or names.

```mermaid
flowchart LR
    IN[Top input] --> COMB[Combinational dependency]
    COMB --> FF[First capturing register]
    FF --> STOP[Stop at sequential frontier]
    LAUNCH[Last launching register] --> LOGIC[Output cone]
    LOGIC --> OUT[Top output]
```

`io_clock_sources` lists discovered boundary clocks; `io_clock_complete`
records whether the frontier is fully resolved. `io_frontier` and
`io_register_events` preserve provenance. Multi-source and partial cones are
not assigned an arbitrary clock. A mixed registered/feedthrough output records
`io_feedthrough_inputs` and `io_reference_kind=mixed-ff-feedthrough` only
when the FF clocks and every complete feedthrough input frontier agree;
this is a reviewable timing reference, not external launch proof. Pure
combinational passthrough remains without a register-based launch reference.
Transparent aliases or one-bit inversion with a single common clock origin
can be classified as forwarded/inverted clocks; logic-gated, multiple-driver
and sequential paths do not establish that proof. `io_data_sink=none-observed`
is specific to the selected elaboration, not universal unused-pin proof.

### CLI and diagnostics

```bash
fx graph --run
fx graph --validate
fx graph --show
fx graph --report
fx graph --view
```

Graph `--show` displays primary clock/reset candidates and the reconciliation
of observed ports, asynchronous assertion edges and reset associations against
Config. A `CLEAN` Graph establishes a current elaboration, not closure of
these diagnostics. When an observed primary clock or unambiguous reset binding
is missing, the engineer may explicitly import candidates:

```bash
fx graph --show
fx config --discover tlul
fx config --show
fx config --validate
fx flist --validate
fx graph --validate
fx graph --show
```

Use the selected physical interface for discovery. The operation reads the
current Graph only; it does not rerun Slang, infer periods or invent clock
relationships. It preserves authored bindings and may invalidate the previous
Config-dependent Filelist/Graph Evidence. For CSR-based wrappers, define their
required clock/reset bindings before top generation. Review diagnostics before
SDC or TB. See [Config](../03_workspace.md#progressive-project-and-hardware-intent).

Graph has no independent editable script or settings scaffold: its input
contract is the current Filelist and selected Config. Edit the RTL or source
seed and validate Filelist before validating Graph. `--validate` elaborates
missing or stale structure from that current closure and publishes its
Evidence; on a current graph it renews the existing seal without launching
Slang. Never edit `ast.json.gz` (or legacy `ast.json`) or `graph.json` as authored intent. An altered
generated artifact requires explicit `--run --force`. `--summary` reads status; `--show` shows ports and
events. `--run --force` replaces that graph. `--itf` selects one of the four
RTL interface labels; `--project-root` locates repository dependencies.
`--report` generates HTML without native tools; `--view` also requests browser
opening; `--report-output PATH` requests an independent report destination.
The raw AST/index are not rewritten by report generation. Inspect unresolved
events, incomplete cones and symbolic boundary errors; Graph is not a CDC,
RDC, lint, testbench or timing signoff result.

<a name="7-sdc-editable-timing-intent"></a>

## ⏱️ 7. SDC: editable timing intent

<a name="sdc"></a>

SDC describes the external timing environment and clock relationships for
technology mapping and STA. The generator reads actual Config and a
CLEAN/VERIFIED Graph, not source-text names. For a clock period T, the default
uncertainty is 0.05T; an input delay budgets external launch and board delay,
while output delay budgets the external receiver.

Neither delay is measured
from the RTL. Capacitive load and transition affect library arc timing and
must reflect the actual analysis environment.

| Config `sdc_defaults` key | Default | Meaning |
| --- | --- | --- |
| `clock_period_ns` | 10 | Provisional period when domain period is absent |
| `input_delay_ns` | 1 | Provisional maximum input delay, ns |
| `output_delay_ns` | 1 | Provisional maximum output delay, ns |
| `input_transition_ns` | 0.1 | Input slew assumption, ns |
| `output_load` | 0.1 | Load in downstream capacitance units |
| `clock_uncertainty_ratio` | 0.05 | Fraction of each clock period, in [0, 1) |

All are numerical timing assumptions, not measured data. Min input/output
budget is provisionally zero. `clock_domains[].period_ns` overrides the
period; Config `clock_relationships` declares synchronous/asynchronous pairs.
Unspecified clock pairs generate `UNKNOWN_CLOCK_RELATIONSHIP` diagnostics
and remain timed. Only explicitly asynchronous pairs produce timing cuts.

Synchronous pairs are documented without an automatic cut. Generated clocks and exceptions remain commented guidance.
Reset controls are explicitly exempted from data I/O delay, not automatically
false-pathed: recovery/removal obligations remain. Only complete unique
configured clock references receive I/O constraints; ambiguous data, inouts,
forwarded clocks and unresolved events remain visible as warnings or TODOs.

```mermaid
flowchart TD
    G[Clean Graph] --> R[Reconcile clock and reset intent]
    C[Config and timing defaults] --> R
    R --> MAP{Unique data clock reference?}
    MAP -->|Yes| T[Input or output timing block]
    MAP -->|No| U[Untimed block and review diagnostic]
    R --> CLK[Clock and reset treatment]
    T --> S[Editable SDC]
    U --> S
    CLK --> S
    S --> REVIEW[Engineering review and edits]
    REVIEW --> V[Explicit authored acceptance]
```

```bash
fx sdc --run
# Review/edit design/rtl/interfaces/tlul/sdc/<name>.sdc in the workspace.
fx sdc --validate
fx sdc --show
fx sdc --view
```

`--run` generates `<name>.sdc` and `results/summary.json` in the interface
`sdc/` folder. `GENERATED` means all classified with no recorded issues;
`PARTIAL` is a produced result with unresolved diagnostics, not timing
closure. `--validate` accepts the current nonempty SDC bytes separately from
production provenance; it does not parse arbitrary Tcl or run STA. Manual
edits invalidate the old generation record, and reacceptance does not
restore that record. `--force` is allowed only with `--run`, and replaces
existing authored edits: never use it just to make stale warnings disappear.
`--summary`, `--show` and `--json` expose the saved clock and port treatment.
`--itf`, `--project-root`, `--report`, `--view` and `--report-output` have the
same scope and report meaning as Graph. No implicit Graph or native STA.

<a name="8-shared-cli-behavior-and-diagnosis"></a>

## 🩺 8. Shared CLI behavior and diagnosis

All six commands support `--ws`, `--json`, `--isolated`, `--all`, `--rich`,
`--plain`, `--log`, `-h` / `--help` according to the
[workspace CLI contract](../03_workspace.md). Common flags do not change the
technical action. Use `--log` for the recorded transcript and `--json` to
inspect precise paths and Evidence. A clean result is scoped to its exact
interface, input inventory and implementation. Fix missing native/vendor
inputs before rerunning a producer; do not overwrite edited authored files to
resolve a dependency. Continue with structural and functional verification
before asserting L2; SDC preparation is not synthesis or signoff.

<a name="9-technical-references"></a>

## 🔗 9. Technical references

- [OpenTitan RegGen register schema](https://opentitan.org/book/util/reggen/index.html)
- [Slang user manual](https://www.sv-lang.com/user-manual.html) and [command-line reference](https://www.sv-lang.com/command-line-ref.html)
- [RTL coding conventions](../development/03_rtl_coding_style.md)
- [RTL packaging and library layout](12_trace_qualification_release_and_reporting.md#rtl-packaging-contract)

The upstream pages describe the native tools; FlexSoC's locked revisions and
its producer implementations determine the supported invocation and output
contract. Examples here describe intended use, not measured native HDL results.


<a name="authored-ip-structure-single-multi-and-ethernet"></a>

## ✍️ Authored IP structure: Single, Multi and Ethernet

FlexSoC generates **editable examples**, not a second verification framework. The
Single and Multi profiles show the same responsibilities with different clocks,
interfaces and algorithms. The Ethernet fixture demonstrates the same source
layout for a different protocol; the actual MAC Core and its submodules are
retained within the fixture itself, without the old bus-specific packaging.

### Canonical source tree

```text
spec/
  cds.md                 # Context, interfaces and assumptions
  tds.md                 # Architecture and design decisions
  requirements.yaml      # Traceable requirements
  testplan.yaml          # Verification cases and coverage intent
design/
  model/<top>_model.py   # Transaction-level ReferenceModel
  rtl/core/<top>_core.sv  # Authored core or explicit upstream source reference
  rtl/csr/               # Authored CSR definitions; RegGen is upstream
dv/
  model/scenarios/<test>.py  # Independent known-answer Model cases
  model/<top>_model_tests.py  # Explicit test_* functions, real pytest
  rtl/functional/scenarios/<test>.py  # RTL scenario body per named test
  rtl/functional/scenarios/common.py # Optional authored shared helpers
```

Actual paths under `design/rtl/` and per-interface Cocotb output depend on the
established FlexSoC stage layout. Do not confuse the authored Core with the
generated CSR wrappers or bus-specific Top.

### Responsibilities and naming

| Layer | Common pattern | Design-specific content |
| --- | --- | --- |
| Spec | Four documents and stable requirement IDs | Clock/PHY/software contract |
| Model | `ReferenceModel`, configuration and typed transactions | Arithmetic or frame behavior |
| Model Scenarios | `scenarios/<test>.py`, deterministic known answers | DSP samples or Ethernet frames |
| Model Tests | `<top>_model_tests.py`, explicit `test_*` | Independent assertions |
| RTL Core | `<top>_core.sv` in `design/rtl/core/` | Real synthesizable datapath and status |
| RTL Scenarios | `scenarios/<test>.py`: authored `build()` per case | Runtime CSR, handshake, traffic, timing |
| RTL Tests | `--list`, `--show --interfaces`, `--test` | Discover and validate Python Scenario objects |
| TB | Cocotb `tb.py`, drivers, monitors, scoreboard | Validated Config/Slang/CSR binding |

`Scenario` (RTL) and Model cases are ordinary authored Python data types. Their *fields*
may differ by protocol; forcing a packet to look like an integer DSP sample is
not standardization. A common source layout, explicit ownership, deterministic
catalogues and CLI semantics are the invariant.

#### Model vs. RTL expected values

For Model Tests, each `scenarios/<test>.py` contains independent known-answer expectations.
For RTL Tests, an authored scenario may use the Python reference model to
*predict* outputs when building the Python scenario. That is not an independent
Model-vs-RTL cross-check and must not be reported as one. Cocotb executes
the authored scenario against the DUT that it actually simulates.

#### Authoring a long scenario

Use ordinary Python loops and helpers in `dv/rtl/functional/scenarios/<test>.py`.
For example, a deterministic generator may create 100,000 transactions without
100,000 handwritten lines. Discovery and read-only views do not execute
scenario modules. `fx rtest --validate` builds authored scenarios;
`fx rtest --run` executes accepted, fresh scenarios using Cocotb.
See the [scenario tutorial](06_functional_verification.md#complete-authored-scenario-example).

#### Adding another IP

1. Copy the *shape* of this source tree, not the Demo DSP arithmetic.
2. Define true interfaces, clock/reset domains, CSR windows and requirements.
3. Implement a behavioral oracle and independent Model known-answer tests.
4. Implement RTL Core and protocol-specific scenario data.
5. Validate the physical mapping with Config/Slang and RegGen.
6. Run Unit, real Integration and E2E gates. No mock RegGen, Slang or simulator;
   report an unavailable tool as SKIP and an unimplemented DUT as NOT_RUN.

#### Ethernet status

`tests/fixtures/ethernet/` includes authored Spec, a functional packet Model,
Model Tests, actual MAC RTL Core with seven submodules, authored CSR HJSON,
and separate RTL Scenarios/Tests. It does not retain the old bus-specific
packaging or hand-authored Top. The RTL test scenarios remain NOT_RUN until
a generated Ethernet Top and real PHY/clock/CSR Cocotb binding have executed
real checks; Model-level PASS is not RTL qualification.

### Tests we maintain

Unit: domain logic, parsing and validation. Integration: actual stage lifecycle
and real CLI/API/Executor/Task/Result evidence. E2E: full supported flows for
Single, Multi and Ethernet. Do not add tests whose only purpose is to assert a
patch number, template filename or that a refactoring happened. Preserve
behavioral regression tests even when the implementation moves.

### Scenario packages (Python)

Both Model and RTL now keep editable scenario bodies in `scenarios/<test>.py`;
`scenarios/common.py` holds shared value types and helpers. RTL discovery
uses the top-level `build()` contract; no separate catalogue is needed. `fx mtest` and
`fx rtest` include every scenario source in SHA-256 Evidence so editing a
case invalidates the accepted group. Python Model cases continue to execute
directly under pytest. The RTL runtime executes these authored Python scenarios directly in Cocotb.
Real simulator execution is a separate gate and cannot be inferred from Unit tests.

<a name="worked-project-generated-fsm-controller"></a>

## 🧪 Worked project: generated FSM controller

This CSR-free IP uses the original ten-state example, an independent Python
model, and two native Cocotb scenarios. See the [fixture](../../tests/fixtures/fsm/README.md)
and [FSM command reference](#fsm). The common IP
lifecycle is explained in the [main IP tutorial](../tutorials/01_ethernet.md).

Run from the repository root in an activated, pinned environment. Stop on
unexpected failure; use a disposable workspace and private package library.

### 1. Qualify the independent model (L1)

```bash
FIXTURE="$PWD/tests/fixtures/fsm"
LAB=$(mktemp -d)
export FLEXSOC_WS="$LAB/authored"
fx config --init --name fsm_ip --version 1.0.0
cp "$FIXTURE/config/settings.json" "$FLEXSOC_WS/.fx/settings.json"
mkdir -p "$FLEXSOC_WS/design" "$FLEXSOC_WS/dv"
cp -r "$FIXTURE/spec" "$FLEXSOC_WS/"
cp -r "$FIXTURE/design/model" "$FLEXSOC_WS/design/"
cp -r "$FIXTURE/dv/model" "$FLEXSOC_WS/dv/"
fx config --validate
fx spec --validate
fx model --validate
fx mtest --validate
fx mtest --run
fx trace --run --level L1
fx qualify --run --level L1 --itf reg_iface
fx package --save --level L1 --itf reg_iface --library "$LAB/library"
export FLEXSOC_WS="$LAB/restored"
fx package --load "$LAB/library/fsm_ip/1.0.0" --level L1 --itf reg_iface
```

Expect three passing independent Model Tests and a qualified L1 round-trip.
The model does not read the FSM specification or generated patterns.

### 2. Generate RTL and verification patterns

```bash
fx fsm --setup --name controller
cp "$FIXTURE/design/rtl/fsm/controller/"{controller.txt,controller.csv} \
    "$FLEXSOC_WS/design/rtl/fsm/controller/"
mkdir -p "$FLEXSOC_WS/dv/rtl/functional/scenarios"
cp "$FIXTURE/dv/rtl/functional/scenarios/"*.py \
    "$FLEXSOC_WS/dv/rtl/functional/scenarios/"
fx fsm --validate --name controller
fx fsm --run --name controller --publish-rtl --publish-dv
fx fsm --summary --name controller
```

Expect 28 transition steps covering 16 declared edges. TXT/CSV are the only
FSM inputs; the SV, GV and JSON are generated. Optional plot:

```bash
dot -Tsvg "$FLEXSOC_WS/design/rtl/fsm/controller/controller.gv" \
    -o "$LAB/controller.svg"
```

### 3. Elaborate and verify RTL

```bash
fx rtl --validate
fx rtl --top --itf reg_iface
fx flist --run --itf reg_iface
fx flist --validate --itf reg_iface
fx graph --run --itf reg_iface
fx graph --validate --itf reg_iface
fx sdc --run --itf reg_iface
fx sdc --validate --itf reg_iface
fx lint --run --tool slang --itf reg_iface
fx lint --validate --tool slang --itf reg_iface
fx cdc --run --itf reg_iface
fx cdc --validate --itf reg_iface
fx rdc --run --itf reg_iface
fx rdc --validate --itf reg_iface
fx tb --setup --itf reg_iface
fx tb --validate --itf reg_iface
fx rtest --validate
for TEST in fsm_controller_transitions controller_contract; do
    fx rtest --run --itf reg_iface --test "$TEST" --coverage || exit 1
    fx rtest --show --itf reg_iface --test "$TEST" || exit 1
done
fx trace --run --level L2 --itf reg_iface
fx coverage --run --itf reg_iface
fx coverage --validate --itf reg_iface
fx coverage --summary --itf reg_iface
```

The generated scenario checks reset, every planned transition and feasible
implicit holds; the independent scenario checks priority and reset from an
active state. Require real nonzero checks and no failures. Planned transition
coverage is not a substitute for the simulator's measured coverage database.
The external reset-release obligation requires engineering review (RDC-005);
inspect the actual CDC/RDC report, not a blanket acceptance.

### 4. Inspect the L2 boundary

```bash
fx formal --setup
fx formal --validate
fx formal --summary --scope csr --itf reg_iface
fx qualify --run --level L2 --itf reg_iface
```

The last command is currently expected to fail: L2 requires eligible CSR
formal targets even for a CSR-free core. Open crossing reviews are additional
blockers. Do not invent a CSR, proof result or waiver to obtain qualification.
L1 is an independent valid checkpoint. L2 package publication for this
fixture requires a separately approved policy change and real native closure.

Regression for the full lab:

```bash
python -m pytest -v -rs --require-eda tests/e2e/ip/l2/test_fsm_workflow.py
```

---

## 🎓 Check your understanding

1. Which artifact establishes the ordered source closure for elaboration?
2. Why is a clock relationship an authored constraint rather than a guessed timing exception?

**➡️ Continue:** [Next reference chapter](05_structural_verification.md).
