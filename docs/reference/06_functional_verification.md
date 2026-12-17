<a name="06--functional-rtl-verification"></a>

# 🧪 06 — Functional RTL verification

[📚 Documentation](../readme.md) · [📖 Reference index](readme.md)

*Native simulation · L2*

**🎯 At a glance.** Create an executable testbench and authored scenarios, compare observed behavior with expected results and inspect coverage.

**🎓 Learning objectives.** Distinguish stimulus, scoreboard observations, simulator exit, waveform and coverage. Learn how to replay portable vectors and diagnose native execution.

Functional verification determines whether an implemented RTL interface obeys
its transaction, configuration and timing contract. It does not merely check
that a simulator exited successfully. A test must drive real stimuli, observe
accepted transfers and compare actual results with independently established
expectations. Keep numerical correctness, protocol behavior and coverage as
separate questions.

This chapter owns Testbench (`tb`), RTL Tests (`rtest`) and Coverage (`coverage`).
Read [RTL design](04_rtl_design.md) for source closure and elaboration,
[Model Tests](03_model_and_model_tests.md) for independent numerical oracles,
and [Workspace](../03_workspace.md) for shared CLI scope and presentation.

```mermaid
flowchart TD
    C[Config bindings and clocks] --> T[Authored testbench]
    F[Accepted Filelist] --> T
    G[Current Graph] --> T
    M[Generated CSR Python map] --> S[Authored scenario]
    V[Verified Model vectors if consumed] --> S
    T --> B[Slang structural validation]
    S --> A[Scenario acceptance]
    B --> R[Explicit RTL simulation]
    A --> R
    F --> R
    R --> J[JUnit and functional trace]
    R --> W[FST waveform if enabled]
    R --> D[Native coverage DB if enabled]
    J --> E[Execution Evidence]
    W --> E
    D --> E
    E --> H[Offline result report]
    E --> K[Coverage merge and annotation]
```

## 🧭 In this chapter

- [📘 Engineering contract](#engineering-contract)
- [🧪 Testbench (`tb`)](#testbench-tb)
- [🧪 RTL Tests (`rtest`)](#rtl-tests-rtest)
- [📋 CSR access](#csr-access)
- [📘 Portable vector replay](#portable-vector-replay)
- [📊 Execution, results and Evidence](#execution-results-and-evidence)
- [📊 Result reports](#result-reports)
- [🌊 Waveforms](#waveforms)
- [📈 Coverage (`coverage`)](#coverage-coverage)
- [🩺 Troubleshooting and limitations](#troubleshooting-and-limitations)
- [🔗 Upstream references](#upstream-references)
- [📘 RV Timer — count, compare and interrupt](#rv-timer--count-compare-and-interrupt)
- [🏗️ UART — serial framing, FIFO ownership and reusable RTL](#uart--serial-framing-fifo-ownership-and-reusable-rtl)

---

## 🎯 From stimulus to observed behavior

| Concern | Owning operation or artifact |
| --- | --- |
| Structural simulation boundary | TB, Graph and Filelist |
| Stimulus and expected behavior | Authored RTL scenarios and portable vectors |
| Actual execution and checks | RTL Tests and recorded native observations |
| Debugging | Reports, logs and waveforms |
| Measurement of exercised structure | Coverage of eligible instrumented runs |

Each question has a different answer. A coverage measurement does not replace a functional scoreboard, and a generated report does not execute a test.

<a name="engineering-contract"></a>

## 📘 Engineering contract

A transaction is accepted on the configured clock when its transfer condition
is true. For ready/valid interfaces this means `ready && valid` at the sampling
edge. An offered value is not a completed transaction.

A source must hold a
valid stalled payload stable until acceptance; a receiver must not count the
same stalled payload repeatedly. The independent scoreboard compares ordered
accepted outputs, not the driver's intentions. Valid-only streams accept every active-edge sample with valid asserted.

Direct-pin protocols instead sample or drive unowned signals explicitly in the
authored sequence.

```mermaid
sequenceDiagram
    participant S as Source driver
    participant D as DUT
    participant M as Output monitor
    participant Q as Scoreboard
    Q->>Q: Arm expected FIFO frame
    S->>D: Present payload and valid
    D-->>S: Ready low, no transfer
    S->>D: Hold payload and valid
    D-->>S: Ready high at sample edge
    D->>M: Accepted output transfer
    M->>Q: Compare observed payload
    Q-->>S: Checked frame boundary
```

For fixed-point streams use exact integer codes. A value of -4096 in signed
16-bit representation is `0xf000` on the wire, not a negative unsigned Python
operand. A protocol test may use independently authored constants; numerical
DSP tests should consume verified Model vectors where their scenario declares
that dependency. Do not compute an expected value from the DUT output.

<a name="tb"></a>

<a name="testbench-tb"></a>

## 🧪 Testbench (`tb`)

### Purpose and structural inputs

The testbench is an authored assembly of the SystemVerilog boundary, physical
Cocotb drivers, monitors, clocks, resets and Make configuration. `tb` owns
structural acceptance, not simulation. Its sources live at:

```text
 dv/rtl/functional/interfaces/<itf>/tb/cocotb/
   <top>_tb.sv
   <top>_tb.py
   Makefile
```

For missing sources, setup uses the current Graph symbolic boundary and the
Config's declared clocks, reset polarity, CSR windows and verification stream
bindings. A complete existing testbench is preserved. Clock periods come from
Config `period_ns`, or the explicit `--period-ns` fallback for an omitted
period.

Do not derive a simulation clock from the SDC uncertainty or fabricate
an asynchronous-domain relation. Observed DUT clock outputs also require the
appropriate timing contract. Setup does not copy a CSR map or run Slang.

The SV wrapper exposes the physical DUT ports to Cocotb, retaining symbolic
widths, signedness and unpacked dimensions from Slang boundary metadata.
Unsupported declarations are rejected rather than silently omitted. The Python entry
point assembles `Testbench`, including clocks, reset controls, bus drivers,
stream drivers, sinks and monitors, then invokes `ScenarioRunner`. The canonical static Python templates live under
`src/flexsoc/templates/dv/rtl/functional/support/`. Setup renders them once to
`dv/rtl/functional/support/`,
shared by all interfaces. Generated entry points import `support`, not the
framework. Existing authored import paths remain usable for legacy pairs of
TB and scenario files; migrate both together without overwriting user edits. For an AXI-Lite bus the installed
`cocotbext-axi` master performs real bus accesses; reg_iface and TL-UL use the
corresponding native runtime drivers. SoC AXI uses the configured system
boundary. A custom testbench must retain the runtime contract and actual DUT
binding names.

### CLI reference

| Option | Meaning |
| --- | --- |
| `--setup` | Create only missing editable sources. |
| `--validate` | Check the current Filelist, Python source syntax and native Slang wrapper elaboration; accept sources on success. |
| `--summary` | Read structural acceptance; default action. |
| `--show` | Read structural files and Evidence. |
| `--itf` | `reg_iface`, `tlul`, `axi_lite`, or `axi` where that interface exists. |
| `--period-ns` | Floating-point fallback period in ns, no implicit default; not a replacement for configured domains. |
| `--project-root` | Repository root for tools/templates. |
| `--ws`, `--isolated`, `--all`, `--plain`, `--rich`, `--json`, `--log`, `--help` | Shared context, output and transcript behavior described in [Workspace](../03_workspace.md). |

### Preparation and acceptance

With current RTL sources and the selected generated top:

```bash
fx config --itf tlul
fx flist --run
fx graph --run
fx tb --setup
fx tb --validate
fx tb --show
```

Inspect the authored wrapper and Python assembly between setup and validation.
Validation invokes Slang for structural elaboration against the accepted
Filelist and records the sources and dependency inventory in the interface's
TB Evidence.

It does not run Make, Verilator or a Cocotb scenario. A structural
PASS is not functional verification. Edit the scaffold explicitly if the
binding or protocol needs additional logic, then revalidate. Subsequent changes
to the Filelist or consumed Config invalidate the applicable acceptance.

**Verification checkpoint:** review the generated testbench and accepted structural inputs before invoking native simulation. The scenario and observed checks determine functional meaning, not the simulator exit alone.

<a name="rtest"></a>

<a name="rtl-tests-rtest"></a>

## 🧪 RTL Tests (`rtest`)

### Scenario authoring and discovery

Scenario files are Python modules under `dv/rtl/functional/scenarios/`, with
`__init__.py` and optional nested packages. A public scenario has a unique
filename stem and a top-level `build()` factory; shared utility modules without
that factory are not tests. The factory returns `Scenario`. The normal factory
signature is `build(seed=1)`. It constructs the planned data and an asynchronous
functional sequence, without acquiring simulator handles at import time.

`--setup` preserves existing authored sources and scaffolds `functional.py`
if there is no authored scenario. `--validate` loads and builds the discovered
factories at the default seed and checks configured interfaces, clocks,
register map and static fields. Authored Python can execute during validation
and execution; list, show and summary do not import those modules. Only use
trusted authored code. The workspace's Model and generated register-map
modules are available during scenario import. Nested utilities and authored
file dependencies are tracked, not just the entrypoint.

### CLI reference

| Option | Meaning |
| --- | --- |
| `--setup` | Create missing authored scenario sources. |
| `--validate` | Validate and accept authored scenarios without simulation. |
| `--run` | Compile and simulate one accepted scenario on one interface. |
| `--export-c` | Export one accepted static CSR configuration as C and a header, independent of transport. |
| `--list` | List authored scenario modules. |
| `--summary`, `--show` | Inspect recorded results and Evidence. |
| `--show --interfaces` | Show logical streams and payload fields from Config; no scenario import. |
| `--itf`, `--test` | Select interface and scenario; remembered in interactive context. |
| `--seed` | Nonnegative integer, default 1; passed to the scenario factory for simulation or C export, and to Cocotb for simulation. |
| `--timeout` | Positive finite wall-clock seconds, default 900; bounds combined Make process. |
| `--coverage` / `--no-coverage` | Instrument Verilator; default disabled, remembered. |
| `--waves` / `--no-waves` | Record FST, default enabled; remembered. Authored Makefile must honor `WAVES` and `WAVE_FILE`. |
| `--clean` | Remove generated simulation output directories of the selected interface(s), including all test result directories there; requires `--itf`, rejects `--test` and preserves authored sources. Do not use as a per-attempt archive operation. |
| `--report` | Generate offline HTML from recorded results. |
| `--open` | With `--report`, request opening in system browser. |
| `--view` | Generate report and request opening. |
| `--wave` | Prepare and open a recorded waveform; no simulation. |
| `--prepare-only` | With `--wave`, prepare viewer files without GUI. Not remembered. |
| `--viewer`, `--display-backend`, `--wave-format`, `--wave-view`, `--wave-layout` | Viewer settings detailed below. |
| `--ws`, `--isolated`, `--all`, `--plain`, `--rich`, `--json`, `--log`, `--help` | Shared options; `--all` ignores saved scope filters for views/reports, not an instruction to simulate all cases. |

Use one operation per invocation. Run and wave require an interface and test
(explicit or resolved context). `--show --interfaces` must not select either
interface or test. C export requires a test and rejects an explicit interface.
Viewer-only options require `--wave`; simulation options require `--run`
except that `--seed` also applies to C export. `--open` requires `--report` without `--json`; JSON waveform
output requires `--prepare-only`.

The CLI wall timeout and scenario simulation-time timeout are different:
compilation can consume wall time without advancing one picosecond of simulated
time. Use measured resource limits rather than increasing both indiscriminately.

### Scenario API

The public authored imports are available from
`support` for new authored code in a generated workspace. Existing imports from
`flexsoc.tasks.dv.rtl.functional.tests` remain available during migration.
The standalone package owns scenario data, native drivers, monitors, scoreboard
and simulation runtime; framework execution and Evidence remain in
`tests.py` and `simulator.py`. Local support is included in the existing TB and
scenario Evidence inventories. Setup preserves it; incomplete support requires
explicit restoration or migration. To run without FlexSoC, invoke the generated
Makefile with `FLEXSOC_FILELIST` pointing to an appropriate native RTL filelist,
`TEST_NAME` selecting the authored case, and the required simulator/Cocotb/BFM
dependencies installed. CSR maps, Model sources and data remain workspace inputs.

#### Direct-pin groups

In an authored `direct` workspace, a `verification_interfaces` entry with
`direction` and `fields` but no `valid` or `ready` binds sampled packed
integral pins. Use `await tb.drive_pins(name, record)` for each planned input
and `await tb.sample_pins(name, settle_ps=1000)` for a clockless observation.
For clocked groups declare `clock` and omit `settle_ps`; sampling is on the
active rising edge. Model vector formats must match the Graph width and
signedness. The same scoreboard compares exact or numerical expectations;
`applied/` records actual driven pins, not handshake acceptances. The supported
clockless subset requires a current, acyclic, continuous-assignment Graph.
Author parameter defaults in the module and elaborate them again rather than
running a different direct specialization against that Graph. See the
[complete bottom-up example](../tutorials/06_bottom_up_module.md).

#### Execute a generated testbench independently

Prepare and accept the RTL filelist, Graph, TB and authored scenario explicitly
in the FlexSoC environment. For a direct simulator invocation, provide a native
filelist with the actual resolved source and include paths (not unresolved
workspace-relative aliases). The existing `Filelist.native_filelist()` context
can provide that list while preparing the external execution. If moving the
workspace, copy the required RTL libraries and resolve their new paths before
compiling. The native filelist is a compilation input, not a second design
representation.

From the generated `interfaces/<itf>/tb/cocotb` directory, with `NATIVE_FILELIST`
set to the resolved filelist, `SCENARIO` set to the authored test name and
`RESULTS` set to a new absolute output directory:

```bash
mkdir -p "$RESULTS"
make SIM=verilator TEST_NAME="$SCENARIO" SEED=1 WAVES=0 \
    FLEXSOC_FILELIST="$NATIVE_FILELIST" \
    SIM_BUILD="$RESULTS/build" \
    FLEXSOC_ARTIFACTS="$RESULTS" \
    COCOTB_RESULTS_FILE="$RESULTS/results.xml"
```

Install only the selected simulator and the required Cocotb/BFM dependencies
in the simulation environment. The local support and scenario package must
travel together; no FlexSoC Python backend is needed by these sources.
Supply `PARAMETERS` explicitly for a non-default RTL specialization. The native
JUnit result, `config.json`, `control.jsonl` and transfer files document that
simulation. A direct Make invocation does not create FlexSoC execution Evidence,
`run.json` or a qualification decision. Use the existing `rtest --run` operation
when those framework results are required.

The local `support/export.py` owns both the portable Model vector format and
RTL run export; it does not verify Evidence. `read_vectors` reads schema-checked
local JSON. The backend independently verifies the selected Model seal before
accepting or running RTL and GLS, and records the full provenance closure. `support/scenario.py` defines the
small authored data contract and discovers/loads the selected test. The actual
functional sequence stays in the authored scenario, not in the support package.
Completed CSR accesses in `control.jsonl` include the bus domain, clock and
request time in ps as well as the completion timestamp. Writes also retain the
requested value before any masked read-modify-write. Neither timestamp proves
when the configuration becomes effective in the datapath; the authored test
must check the specified boundary.

For workspaces generated with separate `artifacts.py` and `vectors.py` modules,
back up and explicitly migrate the local support to the current templates before
validation. Setup must not overwrite those older authored copies.

| `Scenario` field | Type / default | Contract |
| --- | --- | --- |
| `name` | identifier, required | Matches discovered scenario ID. |
| `sequence` | async callable, required | Functional operations in order. |
| `rtl_parameters` | mapping, empty | Nonnegative integer parameter overrides. |
| `csr_config` | tuple of `Register`, empty | Ordered CONFIG transactions. |
| `inputs` | stream to tuple of payload dictionaries, empty | Planned inputs; dynamic sends are also possible. |
| `expected` | stream to tuple of `StreamExpectation`, empty | Checked output policy and ordered frames; empty tuple permits dynamic expectations. |
| `clock_periods` | clock signal to integer ps, empty | Override configured periods; even integer >= 4 ps. |
| `requirements` | tuple of IDs, empty | Authored requirement references, not proof by themselves. |
| `timeout_us` | positive integer, 1000 | Simulated-time limit in microseconds. |
| `seed` | nonnegative integer, 1 | Reproducible stimulus identity. |
| `drain_cycles` | positive integer, 4 | Final observation interval in cycles of the longest clock period. |
| `ignored_outputs` | stream to reason, empty | Explicit unchecked streams with a nonempty justification; cannot overlap `expected`. |
| `model_config` | mapping, empty | Scalar integer, Boolean or string model settings. |
| `model_vector` | `VerifiedVectors` or `None` | Explicit verified numerical artifact and provenance. |

Every configured output needs either an expected policy or an explicit ignore
reason. Every static record must have exactly the declared payload keys. Values
are nonnegative wire codes; the runtime checks physical signal widths. This
prevents accidental omission of a checked output or silent truncation.

`Register(kind, name, value, mask=None, timeout_cycles=100)` accepts `write`,
`expect` and `poll` operations with dotted register paths and nonnegative
operands. The poll bound is measured in the relevant physical bus clock.
`StreamExpectation(records, min_idle_cycles=0, contiguous=False)` declares a
nonempty ordered frame, optionally requiring an idle interval before the frame
or uninterrupted accepted transfers within it. These are cycle-level checks,
not tolerance around numerical data.

Exact comparison remains the default. For a non-bit-exact reference, specify
an output field's fixed-point representation and acceptance bound explicitly:

```python
StreamExpectation(({"data": -0.9375, "last": 1},), numeric={
    "data": {"width": 8, "signed": True, "fractional_bits": 4,
             "atol": 0.0625, "rtol": 0.0},
})
```

The scoreboard decodes the observed bits as signed or unsigned fixed point
and checks `abs(actual - reference) <= atol + rtol * abs(reference)` in
reference units. Other fields, transfer order, missing/extra outputs and
frame checks stay exact. The same `numeric` argument is accepted by dynamic
`ctx.expect`. Each registered frame retains its original policy and reference.
The exporter preserves raw actual codes and writes numerical expectations to
`expected/<stream>.numeric.jsonl` with zero-based transaction ordinals and
comparison policy. For mixed exact/numerical streams, the report does not
align the compact exact-only expected file against all actual transfers.
Acceptance tolerances must come from the IP requirements.

The generated Python TB has distinct sections for scoreboard construction,
clock/reset, CSR masters, input driving and passive output monitoring. Sections
for absent capabilities are omitted. The generated scenario names the declared
stream interfaces and payload fields; its configuration, stimulus, independent
expectations, control changes and functional checks are deliberately visible in
one file. Missing stimulus or oracle data is rejected instead of inventing a
functional test from port names. The commented sequence is an authoring guide,
not a passing scenario.

### Complete authored scenario example

Consider a small hypothetical streaming adder with an input stream `operands`
(two unsigned fields `a`, `b`) and an output stream `sum_out` (field `data`). Its
configured ready/valid ports have a common clock, sufficient width for the sum,
and the output preserves input ordering.

Save the following as `adder.py` in
an authored scenarios package; create the matching Config and RTL interface
before attempting simulation. This example does not assume the GPIO or DSP
fixtures expose these stream names. Merge this binding into Config with the
appropriate clock/reset domain, and validate it before creating the wrapper:

```json
{
  "verification_interfaces": {
    "operands": {"direction": "input", "clock": "clk_i", "valid": "valid_i",
                 "ready": "ready_o", "fields": {"a": "a_i", "b": "b_i"}},
    "sum_out": {"direction": "output", "clock": "clk_i", "valid": "valid_o",
                "ready": "ready_i", "fields": {"data": "sum_o"}}
  }
}
```

Omit `ready` for a valid-only stream. Actual DUT port widths and directions
must agree with the Graph; the Config schema checks the logical contract, not
hardware connectivity. `period_ns` may be required for an observed DUT clock.


```python
from support import Scenario, StreamExpectation, Testbench


def build(seed=1):
    """Check ordinary and zero-valued unsigned additions."""
    samples = ({"a": 7, "b": 8}, {"a": 0, "b": 0}, {"a": 15, "b": 1})
    expected = ({"data": 15}, {"data": 0}, {"data": 16})

    async def sequence(tb: Testbench) -> None:
        # Wait for actual acceptance, then for all expected outputs.
        await tb.send("operands")
        await tb.wait_checked("sum_out")

    return Scenario(
        "adder", sequence, seed=seed,
        inputs={"operands": samples},
        expected={"sum_out": (StreamExpectation(expected),)},
    )
```

The constants are independent expectations. `send` with no explicit records
uses the planned inputs; `wait_checked` waits for the scoreboard boundary, not
just the driver's completion. The runtime has already armed the static frames
when the sequence starts. For dynamically generated expected frames, call
`expect` before the corresponding stimulus can produce a transfer.

### Reading the generated testbench

The generated Python composition declares clocks (periods in ps), reset
polarities, one physical CSR master per bank, and functional stream bindings.
For example, the following binds an input stream with ready/valid flow control:

```python
tb.add_stream("samples_in", direction="input", clock="clk_i",
              valid="in_valid_i", ready="in_ready_o",
              fields={"data": "in_data_i"})
```

An output binding owns only `ready` when present. Both directions retain an
independent passive monitor; binding a stream does not start simulation or
assume that stimulus was accepted. The runner starts clocks, reset, monitors
and the authored sequence. Existing authored `add_driver`, `add_sink` and
`add_monitor` compositions remain supported; `fx tb --setup` preserves them.

### Protocol BFM boundaries

RegIface, TL-UL and AXI-Lite CSR drivers perform aligned full-word accesses.
They validate address range, data width and byte lanes against the flattened
wrapper handles before issuing a request; they do not silently truncate or
split a CSR transaction. AXI-Lite uses the native pinned `cocotbext-axi`
master. For system workloads requiring AXI bursts, byte accesses, multiple
IDs or memory responders, instantiate the native library directly in the
authored scenario (see the AXI Memory fixture). Keep clock/reset binding,
channel ownership, timeout, response checks and worker cleanup explicit.
Do not add a generic wrapper or duplicate the library's channel workers.
Other physical protocols require authored bindings and independent tests;
no unsupported BFM is generated from a port name.

### Runtime sequence and timing

```mermaid
stateDiagram-v2
    [*] --> Initialize
    Initialize --> Reset
    Reset --> ArmExpectations
    ArmExpectations --> CONFIG
    CONFIG --> FUNCTIONAL
    FUNCTIONAL --> Drain
    Drain --> PASS: All checks and transfers complete
    Initialize --> FAIL: Initialization error
    CONFIG --> FAIL: Access or monitor error
    FUNCTIONAL --> FAIL: Comparison or timeout
    Drain --> FAIL: Pending or unexpected transfer
    PASS --> [*]
    FAIL --> [*]
```

The runner initializes clocks, drivers and monitors, applies reset, arms static
expectations and executes ordered CSR configuration. After configuration and
the two-period settling interval it starts the functional sequence. Functional
cycle zero is the first falling edge observed after entering FUNCTIONAL;
cycle counters are per physical clock, not a common multi-domain timestamp.
Workers supervise monitor errors concurrently with the authored sequence. At
completion the runtime waits for expected boundaries, observes a bounded
final drain window and rejects pending or unexpected transfers. A scenario
must apply functional stimulus and execute functional checks beyond CONFIG.
Startup reset suppresses transfer checking. Runtime reset suppresses only
monitors of the selected reset domains, including all clocks sharing a reset
pin. Other domains remain observed. The public `tb.reset` requires a globally
quiescent managed testbench: no pending comparisons, unaccepted input, active
CSR/source/sink operation or signal drive. New managed operations are rejected
during reset. External authored BFMs must also be quiescent; arbitrary
reset-in-flight semantics are not implemented. The control trace records
reset assertion and completion separately. An observed transfer is compared in FIFO order. Out-of-order or
tagged protocols require an appropriate authored checking policy.

<a name="testcontext-reference"></a>

### Testbench API reference

The scenario receives the bound `Testbench` directly. `TestContext(tb)` and
`ctx.tb` remain compatibility entry points returning the same object, not
a second runtime. New scenarios may declare `async def sequence(tb: Testbench)`.
The authored payloads are `tb.inputs`; physical input pins are `tb.input_ports`.

Except for the synchronous methods explicitly identified below, operations
are asynchronous and must be awaited inside the scenario sequence.

| Method | Contract |
| --- | --- |
| `write(path, value, mask=None)` | Real CSR write, optional safe masked update. |
| `read(path)` | Actual CSR bus read, returns integer. |
| `check(path, expected, mask=None)` | Read and compare through scoreboard. |
| `poll(path, expected, mask=None, timeout_cycles=100)` | Repeated real reads with bounded bus-clock timeout. |
| `check_measurement(name, actual, minimum=..., maximum=...)` | Synchronous integer range check with inclusive bounds and recorded measurement; author defines units. |
| `send(interface, records=None)` | Planned or dynamic input payload; waits for actual acceptance. Concurrent ownership of a source is rejected. |
| `expect(interface, records, min_idle_cycles=0, contiguous=False)` | Synchronous registration of an expected FIFO frame, returning a ticket. |
| `wait_checked(ticket)` | Wait for that ticket or the latest ticket of a named output stream. |
| `subscribe(interface)` | Synchronous subscription to observed output; returns queue. |
| `receive(queue)` | Await next observed record; subscription is not itself a check. |
| `at_cycle(clock, cycle)` | Wait for the specified absolute functional cycle of a physical clock. |
| `read_at(clock, cycle, path)` | Read at the selected cycle. |
| `check_at(clock, cycle, path, expected, mask=None)` | Scheduled CSR comparison. |
| `write_at(clock, cycle, path, value, mask=None)` | Scheduled write. |
| `wait_cycles(clock, cycles)` | Wait relative to the selected clock. |
| `drive(clock, **signals)` | Drive explicit DUT signals with clock-aware scheduling. |
| `sample(clock, *signals)` | Sample named DUT signals. |
| `check_signals(clock, **expected)` | Sample and compare actual signals. |
| `wait_event(clock, signal, value=1, timeout_cycles=1024)` | Bounded observation of a signal value. |
| `set_backpressure(interface, ready)` | Control the output sink's ready. |
| `hold(interface, cycles)` | Check stalled output stability over the specified interval. |
| `parallel(*coroutines)` | Execute authored operations concurrently and propagate failure. |
| `reset(selector="all", cycles=5)` | Assert/deassert selected reset(s) for the requested cycles. |

A path is `CTRL` (primary bank) or `debug.CTRL` (explicit bank), including
`CSR.CTRL.path` from a generated map. Existing split bank/name calls such as
`tb.write("", "CTRL", 3)` remain supported; new tests should use a single path.
Keyword-only masks, bounds and timeout arguments must be passed by name.
Use `parallel` for distinct streams or independent domains, not competing
owners of one source. It propagates failure and cancels siblings. `drive`
writes unowned inputs at a falling edge; `sample` observes settled signals
after a rising edge. `read_at`, `write_at` and `check_at` initiate the access
at the requested functional falling edge, not necessarily complete it then.
A deeper in-order pipeline should not change FIFO expectations; use explicit
cycle checks only for a stated latency requirement. For a stalled output,
`hold` checks valid, ready-low and payload stability. `contiguous` permits
ready-low stalls within a frame; `min_idle_cycles` checks valid-low frame gaps.
 Explicitly arm an expectation before stimulus and wait
for an observed boundary before sampling a dependent CSR snapshot.

### Concurrent streams and backpressure

For independently bound streams `input_a`, `input_b`, `output_a`, `output_b`,
with the B output on `clk_b_i`, release the sink concurrently with the inputs.
Otherwise a source waiting for acceptance can deadlock against the stalled sink.
The following sequence is a reusable fragment within such a scenario:

```python
from support import Testbench


async def release_b(tb: Testbench) -> None:
    await tb.wait_event("clk_b_i", "b_valid_o")
    await tb.hold("output_b", 3)
    await tb.set_backpressure("output_b", True)


async def sequence(tb: Testbench) -> None:
    await tb.set_backpressure("output_b", False)
    await tb.parallel(tb.send("input_a"), tb.send("input_b"), release_b(tb))
    await tb.wait_checked("output_a")
    await tb.wait_checked("output_b")
```

Each output has a separate FIFO; clocks need not share a frequency or phase.
For packet protocols, explicitly define payload fields, frame gaps, error flags
and expected wire records. Ethernet scenarios `gmii_min_1000`, `gmii_bad_fcs`,
`gmii_ifg_20` and `mii_100` illustrate different framing and clock contracts.
The packet/FCS oracle is separate from the hardware implementation.

<a name="csr-access"></a>

## 📋 CSR access

The HJSON register contract is accepted by CSR; the generated
`design/rtl/csr/py/<top>_regmap.py` is a separate verified artifact. RTest
never generates it implicitly. `Field`, `Register`, `RegisterDomain`,
`DOMAINS`, `PRIMARY`, `domain()` and the optional `CSR(bus)` adapter are defined
by the generated map. An encoder checks field widths and returns packed integers, including
expected read-only status values, not a simulated bus transaction. Actual
access permissions are checked during the hardware transaction. Use `Testbench`
for the real bus ownership and recorded checks.

For the Single equalizer fixture, the following is part of an authored
factory (not a standalone executable):

```python
from support import Register
import demo_regmap

CSR = demo_regmap.PRIMARY
controls = CSR.CTRL(EN=1, ADAPT=1)
config_op = Register("write", CSR.CTRL.path, controls)
```

Place `config_op` in the scenario's ordered `csr_config`. The sequence can
poll STATUS, issue COMMAND.SNAPSHOT and check the actual TAP_ACTIVE register
against the model's expected signed coefficient encoded at the register width.
Do not read back a write-only command. Multi uses `demo_regmap.domain("adc")`
and `domain("dsp")` and their respective clocks and bus masters. Resolve bank
names from the generated map, not invented bus addresses.

```mermaid
sequenceDiagram
    participant T as Testbench
    participant R as Generated register map
    participant B as Physical bus driver
    participant D as RTL slave
    participant Q as Scoreboard and trace
    T->>R: Resolve bank, register, mask
    R-->>T: Offset and access metadata
    T->>B: Serialized bank access
    B->>D: Actual bus transaction
    D-->>B: Response
    B-->>T: Read value or completion
    T->>Q: Record access and compare observed value
```

The runner loads the map passed through `FLEXSOC_REGMAP` and exposes it as
`tb.regmap`. A sequence can use `CSR = tb.regmap.PRIMARY` or
`tb.regmap.domain("debug")` without importing a second map at simulation time.
Per-bank locking,
access permissions and safe masks are enforced by the runtime. No software
register mirror substitutes for hardware readback. A masked write must be
legal for the register's access semantics; it may require a read-modify-write.

<a name="portable-vector-replay"></a>

## 📘 Portable vector replay

The [Model chapter](03_model_and_model_tests.md) owns the vector file format
and verification policy. An explicitly vector-bound scenario reads portable data with the local
`read_vectors` function and sets `model_vector`. FlexSoC independently verifies
the complete Model seal when accepting the scenario or preparing RTL/GLS. A
direct standalone simulation checks data and transactions, not framework Evidence. Its name, seed, scalar model
configuration, planned inputs and flattened expected output frames must agree
exactly with that artifact, including numerical comparison policies. `wire_records` converts signed Model codes into
width-correct unsigned HDL payloads.

Array-valued configuration remains an
IP-specific CSR/parameter responsibility; the scenario must explicitly apply
it. Timing requirements remain separate from numerical expectations. For example,
inside a factory that already defines `run_dir`, `seed`, the authored sequence
and the CSR configuration:

```python
from support.export import read_vectors, wire_records
from support import Scenario, StreamExpectation

vector = read_vectors(run_dir, "impulse_response", seed)
data = vector.data
scenario = Scenario(
    "impulse_response", sequence, seed=seed, model_vector=vector,
    csr_config=register_configuration,
    model_config={key: value for key, value in data["configuration"].items()
                  if not isinstance(value, list)},
    inputs={name: wire_records(stream) for name, stream in data["inputs"].items()},
    expected={name: (StreamExpectation.from_vector(stream),)
              for name, stream in data["expected"].items()},
)
```

This fragment is not a full runnable factory: `register_configuration` must
encode the Model's configuration using the actual IP register map. See the
[Single tutorial](../tutorials/02_single_clock_dsp.md) for the application.

Single `impulse_response`, Multi `interpolation` and Ethernet
`gmii_pad_1000` are authored vector replay examples at seed 1. Ethernet
exports checked packet and wire records; the RTL scenario maps the logical
link configuration to hardware parameters and ordered CSR accesses. Run `rtest --setup` to generate local support and run the required Model Tests
before `rtest --validate`,
which builds all scenario factories. Other designs need not consume Model
vectors. A missing, altered or stale artifact cannot be silently replaced by
a freshly calculated expected result.

The same scenario can later be executed
on a mapped or routed netlist by GLS, with the same numerical binding. A PPA
trial needs a compatible explicit handoff of the sealed Model closure; see
[PPA](08_technology_and_synthesis.md#ppa). No consumer regenerates it implicitly.

<a name="csr-configuration-c-export"></a>

## 💻 Export static CSR configuration to C

The accepted scenario's ordered `csr_config` is shared engineering intent,
not a second test language. A Model may provide functional configuration and
verified vectors without knowing register addresses. The RTL scenario maps
that intent to hardware parameters and `Register` operations.

```bash
fx csr --py
fx csr --sw
fx rtest --validate
fx rtest --export-c --test gmii_pad_1000 --seed 1
```

Generate CSR collateral only if it is missing; existing outputs require the
producer's explicit regeneration procedure. The export requires current
scenario, Python map and C driver Evidence. It reads the requested seed
(default 1) and has no transport selection, simulation, compilation or implicit
stage execution. For an Ethernet workspace the generated pair is
`dv/rtl/functional/software/ethernet_gmii_pad_1000_1_configure.h` and `.c`.
Include the header and compile the source together with the existing CSR C
driver(s). The caller supplies one initialized device pointer per used bank.

| Operation | Exported behavior |
|---|---|
| `Register("write", ...)` | One full-width MMIO write using the existing driver. |
| `Register("expect", ...)` | One actual masked readback comparison. |
| `Register("poll", ...)` | Bounded read loop; caller supplies `poll_reads` per poll. |

The function returns zero or the negative index of the failed operation.
Offsets come from the verified Python map; comments preserve symbolic register
paths. No address map is embedded. Masked writes are deliberately rejected
rather than silently generating read-modify-write with different side effects.
An empty static configuration is rejected: dynamic coroutine operations cannot
be inferred. Existing generated outputs may be renewed only when their
previous recorded bytes remain intact. Evidence records the export, not a
successful firmware build or hardware test.

> [!IMPORTANT]
> A bound in simulated bus cycles is not a firmware time limit. `poll_reads`
> is a caller-selected count of MMIO reads, not a deadline. The caller owns
> reset, clock and PHY setup, RTL elaboration parameters, MMIO ordering,
> privilege, device mapping and side effects. Functional streams, dynamic
> CSR operations in `sequence`, and scoreboard expectations are not exported.

<a name="execution-results-and-evidence"></a>

## 📊 Execution, results and Evidence

After preparing an accepted design, CSR map (if applicable) and testbench,
a Single workspace with its authored fixture and Model Tests can be exercised
as follows:

```bash
fx config --itf tlul
fx mtest --run
fx rtest --show --interfaces
fx rtest --validate
fx rtest --run --test impulse_response --seed 1 --coverage
fx rtest --show
fx coverage --run
fx coverage --validate
fx coverage --show
```

The run requires a current Filelist, accepted scenario and TB sources and
verified CSR map if banks are present. It invokes Make with native Verilator
and Cocotb once. The seed is explicit; build identity includes parameters,
source closure, wrapper/Makefile and waveform selection. Separate coverage
and ordinary build directories avoid mixing instrumentation modes. Build
storage is isolated per scenario; this is not a claim of GLS binary reuse.

Use the configured worker limit. No implicit Model, CSR, TB or Coverage
producer is run.

```text
 dv/rtl/functional/
   interfaces/<itf>/results/<test>/
     run.json
     sim.log
     results.xml
     config.json
     control.jsonl
     wave.fst                 # if enabled and generated
     coverage.dat             # if instrumented and generated
     inputs/                  # planned input records
     requested/               # actual send requests
     accepted/                # actual accepted input transfers
     expected/                # armed expected records
     actual/                  # observed output transfers
     build/                   # ordinary build storage
     build-coverage/          # instrumented build storage
```

`config.json` records numerical and RTL parameters, clock/reset bindings,
CSR configuration, seed and checking policy. Scalar records use fixed-width
hexadecimal `.vec`; structured payloads use JSONL. `control.jsonl` captures
actual timed operations, transfers and final completion. `run.json` retains
the latest attempt identity and technical result for the interface/test pair.
Do not run two attempts of the same pair concurrently; retain a separate
workspace or external archival copy for historical measurements. Explicit
reruns remove the previous runtime result files and coverage database rather
than mixing attempts.

A successful native exit is necessary but insufficient: valid JUnit with
executed passing tests, nonzero applied inputs and successful checks, zero
failed checks, a finalized PASS runtime trace, and requested artifacts must
agree. Abrupt termination can retain partial output but cannot establish PASS.

Acceptance records cover `dv/rtl/functional` and each scenario's dependency
scope `dv/rtl/functional/scenario/<test>`. Execution records are scoped to
`dv/rtl/functional/execution/<itf>/<test>`. Relevant source, Config, runtime,
TB, filelist, map and explicitly consumed Model vector dependencies are
tracked. Inspect actual technical result independently of freshness and
integrity. A failed result can be CLEAN/VERIFIED, whereas a stale PASS cannot
qualify current RTL. Editing a source requires the affected acceptance and
execution to be refreshed. Rendering a report cannot refresh simulation.

### Measured time and storage

| Metric | Interpretation |
| --- | --- |
| `process_seconds` | Wall time in the combined Make subprocess. |
| `execution_seconds` | Wall time including postprocessing and measurement before the record is written. |
| `simulation_time_ps` | Last successfully read runtime trace timestamp. |
| `trace_complete` | Whether a final event was observed. |
| `vectors` | Recorded counts by category and stream. |
| `scoreboard` | Actual completion-event checks, pending/unexpected and completed transfers. |
| `artifact_bytes`, `results_bytes` | Logical payload sizes, excluding the run record itself and later reports/viewer files. |
| `build_bytes` | Logical sizes of the two build storage directories if present. |

Do not infer compilation versus simulation time from combined wall time. A
missing runtime measurement is unavailable, not zero. Byte counts are not
peak memory or allocated filesystem blocks. Partial failures retain available
measurements and diagnostic files.

<a name="result-reports"></a>

## 📊 Result reports

```bash
fx rtest --show --itf tlul --test impulse_response
fx rtest --report --all --itf tlul
fx rtest --view --all --itf tlul
```

The standalone HTML snapshot under `dv/rtl/functional/reports/` includes the
execution matrix, scenario reports, source previews, Stream Explorer, CSR
Explorer, configuration, logs and the interface-wide recorded coverage
aggregate. It never imports scenario code or runs simulation. Unrun cases are
NOT_RUN; stale or altered artifacts are identified.

Source previews reflect
current authored files rather than an archive of the original attempt. Follow
original artifact links for complete data. Browser opening is requested, not
guaranteed. The report has its own output Evidence, not an L2 attestation.

The Stream Explorer pairs records by ordinal; the scoreboard remains the
verification authority. Select expected/actual or requested/accepted, the
payload field and index window. Signed two's-complement and fractional bits
change plot interpretation only; the raw integer table remains exact. A second
field permits an I/Q scatter plot. Difference plots show actual minus reference.

Timestamps are displayed only for matched recorded events, never invented for
expected records. Each input file contributes at most 20,000 vectors or 100,000
trace events and 16 MiB of text; a truncated prefix is labeled.

A window shows
up to 1,000 transactions. The CSR Explorer displays observed accesses,
addresses, masks, values and phases. Recorded integer measurements show
observed ranges and authored bounds, not inferred performance. Full internal
signal history belongs to waveform inspection.

<a name="waveforms"></a>

## 🌊 Waveforms

FST is the original compact RTL recording. VCD is a textual derivative for
interoperability. The viewer stage validates the existing FST using `fst2vcd`
even when GTKWave is selected. It checks declaration hierarchy, declared
variables, positive time and value changes; this is usability validation,
not a proof of every waveform value.

Source and derivative hashes protect the
conversion cache; the converter timeout is 300 seconds. A large VCD may occupy
much more space than FST.

| Option | Default | Meaning |
| --- | --- | --- |
| `--viewer` | `surfer` | Surfer or GTKWave. |
| `--display-backend` | `auto` | Prefer X11 on WSL with DISPLAY; otherwise check Wayland and available X11. Explicit `x11` or `wayland` limits viewer environment only. |
| `--wave-format` | `auto` | VCD for Surfer, FST for GTKWave; explicit `fst` or `vcd` overrides. |
| `--wave-view` | `functional` | Clocks/reset, parameters, CSR and functional ports; `ports` for DUT ports, `all` for full hierarchy, `empty` for no initial selection. |
| `--wave-layout` | none | Authored JSON groups, native `.sucl` or `.gtkw` layout. Overrides view mode. |

```bash
fx rtest --wave --itf tlul --test impulse_response --prepare-only --json
fx rtest --wave --viewer surfer --wave-view functional
fx rtest --wave --viewer gtkwave
```

Prepare-only works without graphical session or viewer binary. The original
FST, JUnit and execution Evidence are not changed. The `viewer/` directory
holds `wave.vcd`, `conversion.json`, `conversion.log`, `wave.sucl`, `wave.gtkw`,
`viewer.json` and any viewer launch logs. STARTED means a process started, not
that GUI loading was confirmed. Inspect launch logs if display access fails.
Missing signals are reported; `all` may be expensive, and `empty` is useful
when the wrapper scope cannot be uniquely identified.

An optional authored layout (e.g. `dv/rtl/functional/layouts/datapath.json`)
uses schema version 1 and ordered groups of case-sensitive shell-style patterns
relative to the wrapper scope:

```json
{
  "schema_version": 1,
  "groups": [
    {"name": "Clock and reset", "signals": ["clk_i", "rst_ni"]},
    {"name": "Datapath", "signals": ["u_dut.u_core.u_equalizer.u_datapath.tap_q*"]}
  ]
}
```

The first matching group owns each signal; unresolved patterns are reported
and a wholly unmatched layout is rejected. Save a personalized native layout
outside generated results, select it explicitly and match it to the viewer.
Authored layouts are never overwritten and are not simulation Evidence inputs.
`fx config --unset-option rtest.wave_layout` restores automatic grouping.
Viewer settings are remembered separately from execution settings.

<a name="coverage"></a>

<a name="coverage-coverage"></a>

## 📈 Coverage (`coverage`)

Code/point coverage quantifies observed exercise of simulator-instrumented
source constructs. It is not requirement traceability, functional correctness,
formal reachability or proof that all hardware states were explored.
For a chosen scope and measured point type:

$$ C = 100\,\frac{\#\{p: \mathrm{hits}(p)>0\}}{\#\{p: p\text{ measured}\}}. $$

Do not divide by an invented inventory. Branch, expression, toggle or FSM
coverage exists only if that point type appears in the actual native output.
Absent types are unavailable rather than zero percent.

```mermaid
flowchart LR
    A[Instrumented scenario A] --> E[Current PASS Evidence filter]
    B[Instrumented scenario B] --> E
    C[Stale or failed attempt] --> X[Excluded with diagnostics]
    E --> M[verilator_coverage merge]
    M --> N[verilator_coverage annotate]
    N --> R[Recorded points and summary]
    R --> I[DUT TB other scope views]
```

### Inputs and scope

Each instrumented scenario produces `coverage.dat` beside `run.json`. The
aggregator requires current Filelist and successful nonempty native databases
with current verified execution Evidence. An ordinary rerun removes the old
coverage database. Stale, failed and uninstrumented attempts do not contribute.
No separate per-test coverage manifest or automatic simulation is introduced.

DUT ownership is classified from the active Filelist (including headers), TB
from the authored TB inventory. A unique matching path or basename identifies
ownership; unresolved or ambiguous source paths become `other`. This is
source-file ownership, not per-instance attribution. Schema 3 records each
point once; schema 2 reports remain readable. Filtered debug views recompute
summary counts from the selected points without rewriting the report.

### CLI reference

| Option | Meaning |
| --- | --- |
| `--run` | Merge eligible native databases and annotate source using `verilator_coverage`. |
| `--validate` | Verify current Coverage Evidence and renew the unchanged seal; rerun aggregation if stale. |
| `--summary`, `--show` | Read aggregate, default summary. |
| `--debug` | File and point details. |
| `--scope` | `dut` (default), `tb`, `other`, `all`. |
| `--type` | Filter debug points by actual Verilator type string. |
| `--uncovered` / `--no-uncovered` | Filter zero-hit points in debug. |
| `--itf`, `--project-root` | Selected interface and repository root. |
| `--ws`, `--isolated`, `--all`, `--plain`, `--rich`, `--json`, `--log`, `--help` | Shared selection and output controls. |

```bash
fx rtest --run --itf tlul --test impulse_response --coverage
fx rtest --run --test smoke --coverage
fx coverage --run
fx coverage --validate
fx coverage --show
fx coverage --debug --scope dut --type toggle --uncovered
```

The output under `dv/rtl/functional/coverage/<itf>/` contains `merged.dat`,
`annotated/`, `summary.json` and `coverage.log`. Evidence scope
`dv/rtl/coverage/<itf>` tracks input databases, eligible scenario set and
outputs. A changed input or eligible set requires aggregation again. Native
merge and annotation are separate measured operations; report reads do not
execute either. A failed or stale aggregate cannot establish coverage closure.
Qualification applies the actual policy separately from this numerical report.

<a name="troubleshooting-and-limitations"></a>

## 🩺 Troubleshooting and limitations

| Symptom | Inspect and resolve |
| --- | --- |
| Missing scenario / duplicate ID | Factory and unique module stem; use `--list`. |
| Scenario validation failure | `--show --interfaces`, payload keys, output policy, CSR map, Model vector Evidence. |
| Slang wrapper failure | Current Filelist, generated top, actual wrapper types and ports; revalidate TB after correction. |
| Native build failure | `sim.log`, Make invocation, Verilator version, C++ compiler, FST development libraries; use Doctor. |
| Timeout | Distinguish wall compile limit from simulated timeout, blocked ready/valid, absent clock/reset or CSR response. |
| No JUnit / checks | Inspect the native log and control trace; do not treat exit zero as functional PASS. |
| Unexpected or pending outputs | Arm expectations before stimulus; inspect accepted vs observed records, backpressure and final drain. |
| No coverage DB | Explicit `--coverage`, compatible Makefile, successful current run; aggregate only afterward. |
| Waveform cannot open | Check `--prepare-only`, actual FST, converter log, available display, signal patterns and viewer format. |

Functional verification covers the executed workloads and the implemented
scoreboard. It does not replace structural clock/reset analysis, STA,
equivalence or physical qualification. Coverage metrics may guide new authored
scenarios; they do not justify weakening an assertion to reach a target.

<a name="upstream-references"></a>

## 🔗 Upstream references

The Python lock selects Cocotb 2.1.0 and cocotbext-axi 0.1.28. The native
lock selects Verilator 5.050. The general upstream references below may track
newer versions; the implementation and installed versions govern behavior.

- [Cocotb timing model](https://docs.cocotb.org/en/stable/timing_model.html): scheduling and simulator phases.
- [Verilator v5.050 options](https://github.com/verilator/verilator/blob/v5.050/docs/guide/exe_verilator.rst): native compilation, trace and instrumentation.
- [Verilator coverage tool](https://verilator.org/guide/latest/exe_verilator_coverage.html): merge and annotation interface.
- [cocotbext-axi](https://github.com/alexforencich/cocotbext-axi): AXI master and stream models.
- [GTKWave converter](https://gtkwave.github.io/gtkwave/man/fst2vcd.1.html) and [viewer](https://gtkwave.github.io/gtkwave/man/gtkwave.1.html).
- [Surfer commands](https://docs.surfer-project.org/book/commands/index.html): command file and waveform navigation.

Use the installed lock and actual native output for version-specific behavior.


<a name="rv-timer--count-compare-and-interrupt"></a>

## 📘 RV Timer — count, compare and interrupt

Use the [Timer fixture](../../tests/fixtures/rv_timer/README.md) and
[technical specification](../../tests/fixtures/rv_timer/spec/tds.md).
Use the [Ethernet tutorial](../tutorials/01_ethernet.md) as the IP workflow pattern; select the `rv_timer` fixture and its actual identity and tests instead. Use TL-UL for initial bring-up, then verify every interface needed for an aggregate release. The design is a single-hart,
single-channel, 32-bit memory-mapped timer, not a complete processor clock or
an assurance of wall-clock accuracy.

### Architecture and arithmetic contract

```mermaid
flowchart LR
    C[Clock] --> P[Prescale counter]
    R[CTRL and CFG0] --> P
    P --> T[Tick enable]
    R --> A[Step adder]
    T --> A
    A --> V[32-bit TIMER_V0]
    V --> A
    V --> Q[Unsigned compare]
    R2[COMPARE_V0] --> Q
    Q --> I[Generated interrupt logic]
```

With software activation asserted (capture inactive) and a stable prescale terminal value `p`, a tick
occurs every `p+1` sampled cycles after the initialized prescale state. On a
tick the count advances by the zero-extended eight-bit step modulo `2^32`.

For example, `p=3`, step 2 and initial count `0xFFFFFFFE` produces zero on the
first tick and 2 on the next. Compare is `>=`, not equality only. At a 10 ns
clock the nominal tick period is 40 ns in this example. This is derived
engineering intent, not measured physical frequency.

A software write or
configuration change near a tick requires the actual clocked RTL/CSR ordering;
do not invent a precedence not in the TDS. The GPIO capture mode is a
separate TDS-007 contract: a synchronous one-cycle pulse on the uniquely
selected input toggles capture-active, using the prior state for counting
at that edge. Both selectors clear or both set disable capture. It is not
an asynchronous edge detector.

### Functional design and tests

Follow TDS-001/002/004 and their requirement IDs through the Testplan. Read
`RvTimerModel` in `design/model/rv_timer_model.py` and the authored model tests.
Keep step/prescale settings separate from their register encoding. Construct
known-answer sequences for disabled counting, prescale zero, step zero,
wraparound, equality and greater-than comparison. Use hand-computed results
in addition to model-driven predictions. Run lifecycle sections 1–4 and
inspect which obligations require L2 rather than assuming all behavior can be
qualified by the model.

### RTL and verification

Run lifecycle sections 5–7. Locate the prescale and tick update in
`rv_timer_core.sv`, the software-visible count and compare registers in
`rv_timer.hjson`, and interrupt state/enable/test fields. Verify reset and
inactive counter behavior. Check sampled count updates rather than measuring
host software delay. Read scenarios `counting`, `timer`, `capture`,
`interrupt_test`, `reconfig` and `corners`; identify which observe actual CSR
or interrupt behavior and which conditions their independent oracle covers.
In a waveform align clock/reset, register transactions and interrupt output;
explain the difference between tick latency and interrupt-visible latency.

Use structural reports to confirm the intended single-domain topology;
CLEAN does not remove review obligations. Coverage must come from the native
instrumented runs, not from an arithmetic truth table. Formal CSR proof does
not prove all timer count sequences.

### Release and integration

Complete sections 8–10 with the required proofs, engineering review and
scoped qualification. Load the new private package and rerun smoke. The
system must connect the timer interrupt to its consumer and agree on the
clock. In the [Ibex system](../tutorials/05_processor_soc.md), firmware provides real accesses
and interrupt handling; observe the interrupt path independently of CSR
readback. Neither this lab nor Ibex boot alone proves every RISC-V timer
architecture feature.

<a name="uart--serial-framing-fifo-ownership-and-reusable-rtl"></a>

## 🏗️ UART — serial framing, FIFO ownership and reusable RTL

Use [UART authored sources](../../tests/fixtures/uart/README.md) and the
[TDS](../../tests/fixtures/uart/spec/tds.md). Use the [Ethernet tutorial](../tutorials/01_ethernet.md) as the IP workflow pattern; select the `uart` fixture and its actual identity and tests instead. Use TL-UL for initial bring-up, then verify every interface needed for an aggregate release. The peripheral supports transmit,
receive, programmable timing/parity, loopback and an optional native bus-host
profile. Do not conflate ordinary peripheral qualification with the host
configuration needed by a processorless SoC.

### Product contract and decomposition

```mermaid
flowchart LR
    SW[CSR access] --> RF[Register core]
    RF --> TXF[TX FIFO]
    TXF --> TX[TX serializer]
    TX --> W[Serial TX]
    RX[Serial RX] --> Q[Input qualification and receiver]
    Q --> RXF[RX FIFO]
    RXF --> RF
    RF --> N[Baud and parity configuration]
    N --> TX
    N --> Q
    RXF --> H[Optional host state machine]
    H --> TXF
    H <--> M[Native request/response bus]
```

A frame comprises start, data LSB-first, optional parity and stop; an 8N1
frame carries eight payload bits over ten bit intervals. At nominal 115200
baud, a bit takes about 8.68 microseconds (derive clock/NCO details from the
TDS). Receiver sampling, framing error and FIFO effects are cycle-domain
requirements. Serial framing and host protocol semantics can be modeled
without modelling the CSR transport or receiver sample phase.

### Model and testplan

Trace TDS-001/003/004 into the exact model and RTL allocations. Inspect
`parity_bit`, `uart_frame`, `HostRequest` and `HostResponse` in the reference
model. Calculate parity for `0xA5` (four ones, even parity bit zero, odd parity
bit one) and predict the bit order separately. Check request encoding, byte
enable and alignment semantics against TDS-009, not against the host RTL
state machine. Run lifecycle sections 1–4 and distinguish independent model
results from register and wire-level tests.

### Microarchitecture and native verification

After CSR generation, examine `uart_core.sv`, `uart_rx.sv` and `uart_tx.sv`.
Identify the serial timing accumulator, FIFO boundaries, ownership of FIFO
push/pop, error and status fields, and the optional host request/response
state machine. A FIFO reset and a normal push/pop on the same boundary must
obey the documented priority; this is a hardware sequencing issue, not
merely a data-model result. Drive the external wire in `tx_serial`,
`line_loopback`, `parity_error`, `framing_error`, `noise_filter` and `rx_fifo`;
follow the authored sequence and oracle in `common.py`. Host scenarios include
`host_ownership`, `host_boot`, `host_alignment`, `host_byte_enable`,
`host_read` and `host_write`. The generated RTL testbench binds real signals;
it does not substitute a serial loopback Python peripheral for the RTL.

Run sections 5–7 of the lifecycle. Use the actual clock and reset bindings;
observe frames, FIFO and status events in the waveform and compare against
expected sampling times. Structural and CSR Formal proof scope normally
elaborates `EnableHost=0`; host scenarios explicitly exercise the alternate
parameterization. Review findings and do not infer structural/proof closure
for `EnableHost=1` from the default top. Measure coverage and preserve each
scenario's parameter and configuration in its recorded result.

### Release handover and system boundary

Complete sections 8–10. Record the scoped qualification and demonstrate
restored `smoke`, then choose a host scenario for extra development testing if
needed. Document what the system must supply (clock, reset, serial peer and
native bus binding). In the [processorless SoC](../tutorials/04_processorless_soc.md) UART
is an actual bus master; address routing, request ownership and peripheral
transactions must be checked there, not assumed from the UART attestation.

---

## 🎓 Check your understanding

1. Why does a simulator exit code of zero not establish functional success?
2. Why does a high coverage percentage not by itself prove a requirement?

**➡️ Continue:** [Next reference chapter](07_formal_verification.md).
