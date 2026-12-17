<a name="04--processorless-soc-compose-and-verify-ips"></a>

# 🧩 04 — Processorless SoC: compose and verify IPs

[📚 Documentation](../readme.md) · [🎓 Tutorials](readme.md) · [📖 Engineering reference](../reference/readme.md)

*Processorless SoC · CSR fabrics · AXI4 Full*

## 🎯 Laboratory overview

| Learning profile | Details |
| --- | --- |
| Difficulty | Intermediate / advanced |
| Engineering focus | Released peripheral IP, native interconnect generation and transaction-level system verification. |
| Preparation | [Installation](../01_installation.md) · [Workspace and Config](../03_workspace.md) |
| Evidence to retain | Authored inputs, native observations, reports and scoped decisions where applicable. |

**🎓 Learning objectives**

- Read the authored address map and connection graph.
- Compare TL-UL, RegIface and AXI4-Lite without changing the external contract.
- Observe AXI4 Full channels and end-to-end data, errors and backpressure.

> [!IMPORTANT]
> Use a fresh workspace and follow the selected variant only. Keep the fixture read-only and stop on unexpected results. The lab describes an engineering exercise, not a guarantee of qualification.

> [!TIP]
> The command blocks are written for an activated Bash environment. In Docker, follow [Installation](../01_installation.md) to synchronize and activate the container-specific environment first; omit native `source .venv/bin/activate` lines if that environment is already active. For GUI actions in a headless container, use the generated report or waveform on the host. Do not treat a viewer launch failure as a passing or failing technical check.

## 🧭 Laboratory checkpoints

| Boundary | Review before continuing |
| --- | --- |
| **1–5 · Compose** | Choose a profile, configure clocks, author topology, import and validate. |
| **6–7 · Reference behavior** | System model and known-answer checks. |
| **8–13 · RTL system** | Generated fabric, Filelist, Graph, Lint, SDC and TB. |
| **14–16 · Native DV** | Scenario results, scoreboard and actual waveforms. |
| **17–18 · Handover** | Repeat variants independently and retain ownership/provenance information. |

**Project:** `demo_soc`, version `0.1.0`.
**Scope:** processorless SoC composition, functional modeling, generated interconnect, RTL elaboration and pin-level verification.
**Reference material:** `tests/fixtures/soc/` and `tests/e2e/soc/processorless`.

This tutorial follows the same engineering lifecycle as the [IP tutorial](03_multi_clock_dsp.md), but the design under test is a system assembled from released IP and generated interconnect RTL.

You are the system engineer: you choose the components, address windows, clock/reset intent and verification scenarios. FlexSoC scaffolds, validates, generates, invokes the actual tools and records their results. The completed reference scenarios are used as authored material, not as prebuilt workspaces.

The UART systems use the three supported CSR interconnect variants; the AXI4 Full memory subsystem is a separate worked example. All commands are written for a Bash terminal at the repository root. Read each stage, execute it and inspect its artifacts before continuing.

<a name="contents"></a>

## 🧭 Contents

1. [Meet the two systems](#1-meet-the-two-systems)
2. [Prepare the toolchain and choose a workspace](#2-prepare-the-toolchain-and-choose-a-workspace)
3. [Config: identity, clock and reset](#3-config-identity-clock-and-reset)
4. [SoC Setup: author the composition and topology](#4-soc-setup-author-the-composition-and-topology)
5. [Import and validate the system](#5-import-and-validate-the-system)
6. [Model: build the functional reference](#6-model-build-the-functional-reference)
7. [Model Tests: scaffold, edit and execute](#7-model-tests-scaffold-edit-and-execute)
8. [SoC Run: follow the actual RTL generators](#8-soc-run-follow-the-actual-rtl-generators)
9. [Filelist: resolve the real RTL closure](#9-filelist-resolve-the-real-rtl-closure)
10. [Graph: elaborate and inspect the hardware](#10-graph-elaborate-and-inspect-the-hardware)
11. [Lint: read the actual diagnostics](#11-lint-read-the-actual-diagnostics)
12. [SDC: inspect the structural timing constraints](#12-sdc-inspect-the-structural-timing-constraints)
13. [TB: scaffold the real simulator boundary](#13-tb-scaffold-the-real-simulator-boundary)
14. [RTL Tests: author and execute the scenario](#14-rtl-tests-author-and-execute-the-scenario)
15. [Results: inspect the run, scoreboard and report](#15-results-inspect-the-run-scoreboard-and-report)
16. [Waveforms: debug the system by transaction](#16-waveforms-debug-the-system-by-transaction)
17. [Repeat the variants and run the E2E regression](#17-repeat-the-variants-and-run-the-e2e-regression)
18. [Evidence, workspace layout and source navigation](#18-evidence-workspace-layout-and-source-navigation)

<a name="1-meet-the-two-systems"></a>

## 🏗️ 1. Meet the two systems

### A. A serial-controlled peripheral system

```mermaid
flowchart LR
    BFM[Cocotb serial peer] <-->|8N1 RX/TX| U[UART RTL - EnableHost=1]
    subgraph DUT[demo_soc - real RTL]
      U <-->|native req/gnt/response| A[Generated host adapter]
      A <--> X[Generated crossbar]
      X <--> G[GPIO CSR and core]
      X <--> T[RV Timer CSR and core]
    end
    G --> P[GPIO pins and IRQ]
    T --> I[Timer IRQ]
```

UART is a real hardware bus master. Cocotb drives its physical RX pin and observes the TX pin. The UART decodes the serial command and issues a bus transaction; the generated crossbar routes it to the selected released GPIO or RV Timer. There is no processor and no direct testbench CSR access that bypasses the fabric.

| Endpoint | Role | Address window (inclusive) |
|---|---|---|
| `uart0.host` | Native request/response master | Not a CSR window |
| `uart0.csr` | Inactive device endpoint | Not mapped |
| `gpio0.csr` | GPIO device | `0x80000000`–`0x8000000F` (16 bytes) |
| `timer0.csr` | RV Timer device | `0x80001000`–`0x8000101F` (32 bytes) |

The system has one `main` clock domain at 100 MHz. `clk_i` has a 10 ns period and `rst_ni` is active low. The UART serial link uses 115200 baud, 8N1 at reset. Its host profile allows one outstanding transaction.

The same system and same functional scenario run with:

| Interface selector | Fabric implementation | Buffered profile |
|---|---|---|
| `tlul` | OpenTitan native TLGen and socket RTL | Request/response FIFOs |
| `reg_iface` | FlexSoC-generated PULP decoder/demux/mux network | PULP `reg_cut` |
| `axi_lite` | FlexSoC configuration of PULP `axi_lite_xbar` | Per-channel `spill_register` |

The UART, GPIO and RV Timer versions are all `1.0.0`, imported from `hw/ips`. The fabric changes, but the externally observable system contract does not.

### B. An AXI4 Full memory subsystem

```mermaid
flowchart LR
    C[CPU-named Cocotb AXI master] <--> X
    D[DMA-named Cocotb AXI master] <--> X
    subgraph DUT[demo_soc - real RTL]
      X[PULP axi_xbar] <--> G1[Request guard]
      X <--> G2[Request guard]
      G1 <--> M[axi_to_detailed_mem]
      M <--> R[64 KiB synchronous RTL RAM]
      G2 <--> L[axi_to_axi_lite]
    end
    L <--> P[Cocotb AXI-Lite RAM responder]
```

`cpu` and `dma` are names of external master interfaces, not instantiated processors. Both are driven by `cocotbext-axi`. RAM, arbitration, ID routing, request guards and the Full-to-Lite converter are actual SystemVerilog. The peripheral port terminates in an external behavioral AXI-Lite responder; this example does not instantiate the released UART/GPIO/Timer.

| Endpoint | Address window (inclusive) | Access |
|---|---|---|
| `ram.axi` | `0x80000000`–`0x8000FFFF` (64 KiB) | CPU and DMA |
| `peripheral.axi` | `0x10000000`–`0x10000FFF` (4 KiB) | CPU only |

The example uses a 32- or 64-bit address and data bus, 4-bit host IDs, 1-bit USER and a configured outstanding limit of 4. With two hosts the downstream ID width is 5 bits. The memory contains 16,384 32-bit words or 8,192 64-bit words.

Its byte enables preserve unwritten lanes; reset clears protocol state, not the array. Only INCR traffic is accepted by the current endpoint profile. FIXED/WRAP, exclusive and ATOP requests are rejected explicitly with SLVERR. Unmapped or inaccessible addresses return DECERR. The Lite bridge uses the same address/data widths as the Full fabric.

### Development flow

```mermaid
flowchart TD
  C[Config setup / edit / validate] --> S[SoC setup / edit]
  S --> I[Import / validate]
  I --> M[Model setup / validate]
  M --> MT[Model Tests setup / edit / validate / run]
  I --> R[SoC run]
  R --> F[Filelist run]
  F --> G[Graph run]
  F --> L[Lint run / validate]
  G --> SD[SDC run]
  F --> TB[TB setup / validate]
  TB --> RT[RTL Tests setup / edit / validate / run]
  RT --> W[Results / waveforms / HTML report]
```

Arrows indicate inputs and the tutorial order, not implicit execution. Model Tests run in Python without HDL simulation. RTL Tests run actual RTL with Verilator and Cocotb. Each stage owns its artifacts. A successful `validate` is not a functional simulation.

<a name="2-prepare-the-toolchain-and-choose-a-workspace"></a>

## ⚙️ 2. Prepare the toolchain and choose a workspace

Start from the FlexSoC checkout with its Python dependencies and Vendor tree installed. Use the locked Python environment, including the pinned Cocotb and AXI BFM dependencies.

Do not mix versions: one-bit vector handle behavior is relevant to the AXI Full interface. Verilator, Slang, Verible syntax/lint and the pinned Python dependencies must be available. For graphical inspection install Surfer or GTKWave and `fst2vcd` (used for waveform discovery/conversion).

```bash
source .venv/bin/activate
export REPO="$PWD"
for tool in fx slang verilator verible-verilog-syntax verible-verilog-lint cocotb-config; do
    command -v "$tool" || { echo "Missing tool: $tool" >&2; break; }
done
python - <<'PY'
from importlib.metadata import version
for name in ('hjson', 'mako', 'jinja2', 'cocotb', 'cocotb-bus', 'cocotbext-axi'):
    print(name, version(name))
PY
verilator --version
fx soc -h
fx rtest -h
```

The dependency check is a prerequisite, not a simulator test. Stop if a command is missing. Initialize from the repository root, then enter the workspace. The enclosing checkout supplies the pinned repository sources.

**Import precondition:** the selected release and external Vendor source
fingerprints must match. A dependency mismatch is a package-input failure,
not a simulated fabric failure. This tutorial does not alter packages, edit
hashes, accept findings or bypass the import check. Use matching released
inputs before running that variant.

Choose one configuration at a time. Start with the first block; for AXI Full use the second block instead. All following sections use the same `ITF`, `RUN`, `FIXTURE`, `COMMON`, `PKG` and `SCENARIO` variables. Each run uses a separate directory so source and Evidence never collide.

**UART system** (set `ITF` to `tlul`, `reg_iface` or `axi_lite`; set `BUFFERED` to 0 or 1):

```bash
ITF=tlul
BUFFERED=0
COMMON="$REPO/tests/fixtures/soc/uart_tlul"
FIXTURE="$REPO/tests/fixtures/soc/uart_$ITF"
SCENARIO=host_system
case "$ITF" in
    tlul) PKG=tl_main_pkg.sv ;;
    reg_iface) PKG=reg_main_pkg.sv ;;
    axi_lite) PKG=axi_lite_main_pkg.sv ;;
    *) echo "Unsupported UART interface: $ITF" ;;
esac
RUN="$REPO/workspace/tutorial_soc_uart-$ITF-b$BUFFERED"
```

**AXI4 Full memory system** (set `WIDTH` to 32 or 64; set `BUFFERED` to 0 or 1):

```bash
ITF=axi
WIDTH=64
BUFFERED=0
FIXTURE="$REPO/tests/fixtures/soc/axi_memory"
COMMON="$FIXTURE"
PKG=axi_main_pkg.sv
SCENARIO=axi_memory
RUN="$REPO/workspace/tutorial_soc_axi-$WIDTH-b$BUFFERED"
```

Common variables for the selected workspace:

```bash
TOP=demo_soc
VARIANT="$RUN/design/rtl/interfaces/$ITF"
RESULT="$RUN/dv/rtl/functional/interfaces/$ITF/results/$SCENARIO"
TB="$RUN/dv/rtl/functional/interfaces/$ITF/tb/cocotb"
export ITF BUFFERED FIXTURE RUN
# Use a new workspace. If this check fails, choose another RUN before continuing.
test ! -e "$RUN"
```

Enter the configured workspace after initialization. Commands remember compatible runtime choices. The workspaces are permanent, unlike the temporary pytest directories. Do not copy their generated results into the fixtures.

<a name="3-config-identity-clock-and-reset"></a>

## ⚙️ 3. Config: identity, clock and reset

```bash
fx config --init --name demo_soc --kind soc --ws "$RUN"
cd "$RUN"
cat "$RUN/.fx/settings.json"
# Edit: replace the scaffold with the authored single-domain configuration.
cp "$COMMON/settings.json" "$RUN/.fx/settings.json"
cat "$RUN/.fx/settings.json"
fx config --validate
fx config --reset-options
fx config --itf "$ITF"
```

Open `.fx/settings.json`. The completed fixture contains exactly:

```json
{
  "name": "demo_soc",
  "version": "0.1.0",
  "kind": "soc",
  "clock_domains": [
    {
      "name": "main",
      "clock": "clk_i",
      "reset": "rst_ni",
      "reset_polarity": "active_low",
      "period_ns": 10
    }
  ]
}
```

This file is the system identity and clock/reset intent, not the address map. It is consumed by composition validation, RTL generation, the model scaffold, SDC and the testbench. `config --validate` accepts the current authored Config bytes. No RTL, CSR or simulator is generated or run by this step.

<a name="4-soc-setup-author-the-composition-and-topology"></a>

## ⚙️ 4. SoC Setup: author the composition and topology

### 4.1 Generate the scaffold

```bash
if [ "$ITF" = axi ]; then
    fx soc --setup
else
    fx soc --setup \
        --ip uart0=uart/1.0.0 --ip gpio0=gpio/1.0.0 \
        --ip timer0=rv_timer/1.0.0 --host uart0
fi
cat "$RUN/design/soc/soc.hjson"
cat "$RUN/design/soc/xbar.hjson"
```

`setup` creates the two authored HJSON files. The initial incomplete scaffold is deliberate; address placement and external wiring are design decisions. For Full AXI the initial scaffold has one external host and one RAM, with an editable address range. Do not validate that incomplete design.

### 4.2 Complete the authored files

Read the corresponding reference inputs first:

```bash
cat "$FIXTURE/soc.hjson"
cat "$FIXTURE/xbar.hjson"
cp "$FIXTURE/soc.hjson" "$RUN/design/soc/soc.hjson"
cp "$FIXTURE/xbar.hjson" "$RUN/design/soc/xbar.hjson"
```

For the width and buffering selections, make the same edits as the E2E. These fixture files use JSON syntax (valid HJSON), so Python's standard JSON parser can edit them without another dependency. This block is authored editing, not a FlexSoC generator:

```bash
export WIDTH="${WIDTH:-32}"
python - <<'PY'
import json
import os
from pathlib import Path
path = Path(os.environ['RUN']) / 'design/soc/xbar.hjson'
data = json.loads(path.read_text())
interface = os.environ['ITF']
buffered = os.environ['BUFFERED'] == '1'
if interface == 'axi':
    width = int(os.environ['WIDTH'])
    assert width in (32, 64)
    data.update(addr_width=width, data_width=width)
    if buffered:
        data['nodes'][0]['pipeline'] = True  # cpu
        data['nodes'][2]['pipeline'] = True  # ram
elif buffered:
    data['nodes'][0].update(pipeline=True)   # uart_host
    data['nodes'][1].update(pipeline=True, req_fifo_pass=interface == 'tlul')  # gpio
path.write_text(json.dumps(data, indent=2) + '\n')
PY
cat "$RUN/design/soc/xbar.hjson"
```

### 4.3 Read `soc.hjson` as a hardware composition

For the UART system, find `instances[0]`, whose fields include `name: uart0`, `source: {type: package, name: uart, version: 1.0.0}`, the selected `interface`, `domain: main` and `parameters: {EnableHost: 1}`.

Its endpoint `host` uses `req_rsp` even when the selected fabric is TL-UL or AXI-Lite. Its separate CSR endpoint has `connected: false`. The system therefore contains an adapter for the native host, and no active mapping to its CSR bank.

The `ports` maps are explicit. `rx_i → uart_rx_i`, `tx_o → uart_tx_o` and `cio_tx_en_o → uart_tx_en_o` make the serial link visible at the generated top. GPIO exposes `gpio_i`, `gpio_o`, `gpio_en_o` and `gpio_irq_o`. The timer's `gpio_intr_i` is tied to `2'b00` and its timer interrupt is exported as `timer_irq_o`. These bindings derive from the actual released port inventory, not from assumptions about instance names.

For the Full AXI example the authored file instead contains:

```json
{
  "schema": 1,
  "instances": [],
  "external_hosts": ["cpu", "dma"],
  "memories": ["ram"],
  "lite_devices": ["peripheral"]
}
```

The external hosts determine the two sets of flat AXI pins. The memory identifier selects an internal RAM endpoint; the Lite device identifier selects a bridge and external Lite pins. No released IP instance is implied by these names.

### 4.4 Read `xbar.hjson` as a connection graph

For all examples `name: main` determines `xbar_main.sv` and the protocol-specific package name. `protocol`, `addr_width`, `data_width`, `clock`, `reset`, `clock_connections` and `reset_connections` are explicit fabric properties. Each node binds a logical name to a composition endpoint. Devices have an `addr_range` expressed as base and size; hosts have outgoing connections.

The UART graph is `uart_host → gpio, timer`. The Full graph is `cpu → ram, peripheral` and `dma → ram`. The address range is half-open internally: `[base, base + size)`. For example `0x80000010` is the first invalid GPIO address, not the final valid address. No second authored address-map file exists.

| Buffer selection | UART systems | Full AXI system |
|---|---|---|
| `BUFFERED=0` | All node `pipeline` flags false | All node `pipeline` flags false |
| `BUFFERED=1` | `uart_host` and `gpio` true | `cpu` and `ram` true |

TL-UL additionally sets request FIFO pass-through for GPIO in this fixture; response pass-through stays false by default. RegIface and AXI use their own buffering semantics. A pipeline flag is not an asynchronous clock-domain crossing.

<a name="5-import-and-validate-the-system"></a>

## 🏗️ 5. Import and validate the system

> **🔎 Engineering checkpoint.** Inspect the exact imported release identities and the connection/address map. A verified import is not a verified assembled system.

```bash
fx soc --import --library "$REPO/hw/ips"
fx soc --show --json
python -m json.tool "$RUN/design/soc/imports.json" | less
find "$RUN/design/rtl/dependencies" -type f | sort | less
fx soc --validate
fx soc --show --json
```

Use `q` to exit `less`. These commands are separate: import resolves and materializes inputs, while validation accepts their binding to the authored topology.

The import resolver (`src/flexsoc/tasks/design/soc/imports.py`, `ReleaseResolver`) verifies the selected package, archived default-elaboration filelist/graph, release scope and dependency digests. It resolves repository-relative shared source origins and preserves compilation order. It copies the chosen inputs into `design/rtl/dependencies/`; it does not regenerate the CSR bank or write the library. Full AXI also runs this operation despite the empty package list, because it resolves the required fabric sources.

Inspect these keys in the actual import inventory:

```bash
python - <<'PY'
import json, os
from pathlib import Path
p = Path(os.environ['RUN']) / 'design/soc/imports.json'
d = json.loads(p.read_text())
print('Instances:', json.dumps(d['instances'], indent=2))
print('Selected releases:', list(d['releases']))
print('Include directories:', d['include_dirs'])
print('Ordered sources:', len(d['sources']))
print('Fingerprinted files:', len(d['files']))
for src in d['sources'][:12]:
    print(src)
PY
```

- `selections`, `instances`, `releases` record what was selected and resolved, including instance parameter deviations.
- `sources`, `include_dirs`, `files` describe the materialized input closure and SHA-256 identities. The inventory is not the final elaborated system filelist.
- `definitions` records resolved module/type definition identities used to detect conflicts.

The UART example records `uart0` as `SCOPE_GAP` because `EnableHost=1` is not the archived default elaboration. The GPIO and timer selections are `QUALIFIED` within their imported historical scopes. A passing directed system test does not erase the UART scope gap. In the Full AXI example the `instances` and `releases` dictionaries are empty, but the fabric input inventory is not.

`--validate` checks matching imports, endpoint roles, actual port widths and directions, constant bindings, address alignment, overlap, connectivity and supported profile constraints. It records the accepted composition. It does not elaborate the system or run a functional test.

Read `.fx/evidence/design/soc/import/evidence.json` and `.fx/evidence/design/soc/evidence.json`, or use the `soc --show --json` view. The successful import is `RECORDED/CLEAN/VERIFIED`; the accepted composition is `ACCEPTED/CLEAN/VERIFIED`. If import fails on a dependency fingerprint, stop and inspect the named source. Do not substitute the old digest or copy a different release's manifest.

<a name="6-model-build-the-functional-reference"></a>

## 🔗 6. Model: build the functional reference

```bash
fx model --setup --lang python
sed -n '1,240p' "$RUN/design/model/demo_soc_model.py"
fx model --validate
```

The Python model is produced from `src/flexsoc/templates/design/model/python/model.py.j2`; the context is built by `src/flexsoc/tasks/design/soc/verification.py`. The generated file is authored model source, which can be edited. The tutorial uses the configured model implementation as generated.

Read its three sections:

1. **Imports and configured component identities**: comments show the protocol, clock/reset, master endpoints and device windows. `PROTOCOL`, `DATA_WIDTH`, `MEMORIES` and `PERIPHERALS` are rendered from the accepted system description and materialized inputs.
2. **Functional endpoints**: `ReferenceModel` owns bounded byte arrays for memory endpoints and loads actual released Python modules by name from the workspace-local import inventory. `peripheral(name)` checks the module's path is part of `imports.json`; each instance receives its own module identity. `read` and `write` operate on named memories and local offsets; byte enables preserve disabled lanes.
3. **Authored peripheral register adapters**: a documented editing point. This tutorial uses the direct released component APIs; it does not introduce a Python interconnect, cycle-level arbiter or bus decoder.

For UART, inspect the imported model paths in the generated `PERIPHERALS` mapping. The released UART model provides `HostRequest`, `HostResponse` and serial framing; GPIO provides interrupt and input-filter behavior; RV Timer provides `RvTimerModel`. They are reused, not replaced by a copied reimplementation.

For Full AXI, `MEMORIES` includes `ram: 65536`; the initial zeroed Python byte array is a functional convention, not a guarantee of uninitialized RTL RAM contents. The model retains RAM on reset. It is independent of the simulator.

This is the distinction between the two verification layers: the model checks functional intent with explicit endpoints; the RTL scenario checks the real routing, data path, timing and protocol interactions. Validation accepts the authored model, not its execution result.

<a name="7-model-tests-scaffold-edit-and-execute"></a>

## 🧠 7. Model Tests: scaffold, edit and execute

```bash
fx mtest --setup
cat "$RUN/dv/model/demo_soc_model_tests.py"
# Choose an authored test organization and copy the completed reference checks.
mkdir -p "$RUN/dv/model/scenarios"
cp "$REPO/tests/fixtures/soc/model_tests.py" "$RUN/dv/model/demo_soc_model_tests.py"
cp "$COMMON/dv/model/scenarios/functional.py" "$RUN/dv/model/scenarios/functional.py"
cat "$RUN/dv/model/scenarios/functional.py"
fx mtest --validate
fx mtest --run
fx mtest --show
python -m json.tool "$RUN/dv/model/results/summary.json"
find "$RUN/dv/model/results" -type f | sort
```

The generated entry point contains independent stimulus/oracle comments and a deliberately incomplete `verify` body. The authored shared fixture runner imports the completed `verify(model)` scenario and runs it against `ReferenceModel()` through native pytest. The scenario directory is an authoring choice, not a FlexSoC requirement. Setup does not manufacture a PASS.

### UART known-answer checks

Open `functional.py` and follow each assertion:

- A UART host write to `GPIO + 4`, data `0xA3`, byte enable `1` encodes as `[0xA5, 1, 1, 4, 0, 0, 0x80, 0xA3, 0, 0, 0]`. This verifies the little-endian command address/data representation.
- The released `HostRequest.bus_outputs()` supplies `addr_o`, `we_o`, `wdata_o`, `be_o` with the independent known values. The response encoding is `[0x5A, 1, 0, 0, 0, 0, 0, 0xA3]` and framing of `0xA5` is checked bit by bit.
- GPIO rising/falling edge behavior and the 16-sample filter are checked directly against the component API.
- The timer reaches the programmed compare value, asserts IRQ on the observed subsequent cycle and resets its count and IRQ state.

### Memory known-answer checks

The fixture writes `bytes(range(64))` to local offset 0 and reversed data at offset 64. It reads both regions, modifies only two enabled byte lanes (`0xA5`, `0x5A` at offsets 3 and 4), checks both regions after reset and uses `pytest.raises(ValueError)` to check out-of-bounds and malformed enable requests. Expected bytes are authored constants, not reads from the DUT.

### Read the result

The E2E asserts exactly the following semantic fields in `dv/model/results/summary.json`:

```json
{
  "status": "PASS",
  "cases": {"functional": "PASS"}
}
```

This is an excerpt of the checked fields, not the complete result file. The result directory also retains the native test execution artifacts (including JUnit for the Python runner). No Verilator build or FST waveform is involved in this stage. Changing the imported model source or the relevant topology changes the freshness of the recorded model-test result.

<a name="8-soc-run-follow-the-actual-rtl-generators"></a>

## 🏗️ 8. SoC Run: follow the actual RTL generators

> **🔎 Engineering checkpoint.** Execute only the generator block for the selected interface. Compare the generated fabric to its authored topology before starting verification.

```bash
fx soc --run
fx soc --summary
fx soc --show --json
find "$VARIANT" -type f | sort
cat "$RUN/.fx/soc/$ITF/provenance.json"
ls -lt "$RUN/.fx/soc/logs/"
cat "$RUN/.fx/rtl/$ITF/inputs.f"
less "$VARIANT/demo_soc.sv"
less "$VARIANT/xbar/$PKG"
less "$VARIANT/xbar/xbar_main.sv"
```

This is the hardware producer. The selected generator reads the accepted composition, topology, Config and resolved source inventory. In `src/flexsoc/tasks/design/soc/soc.py`, follow `SocTask.generate_rtl()`: it reads the accepted inputs, prepares a temporary output set, renders the top and crossbar, checks that the inputs did not change during generation, and publishes the recorded outputs.

It does not execute Filelist, Graph or a simulator. The common CLI/API/Executor/Task/Result boundary remains the same as for an IP stage.

The produced RTL files are exactly the top plus the two crossbar files:

```text
design/rtl/interfaces/<itf>/
  demo_soc.sv
  xbar/
    <protocol>_main_pkg.sv
    xbar_main.sv
```

The actual package names are `tl_main_pkg.sv`, `reg_main_pkg.sv`, `axi_lite_main_pkg.sv`, or `axi_main_pkg.sv`. The generated files are not the source of address placement; change `xbar.hjson` for that. The `.fx/soc/<itf>/provenance.json` file identifies the generator, its source hashes, actual log and relevant tool/template versions. Logs remain in `.fx/soc/logs/`, including failed generation attempts. `.fx/rtl/<itf>/inputs.f` is an ordered source/include seed, not the final filelist. The `xbar/` directory contains SystemVerilog only.

### 8.1 TL-UL: actual OpenTitan TLGen

```bash
# Run this block in the TL-UL workspace only.
cat "$RUN/.fx/soc/tlul/tlgen.hjson"
grep -nE 'module |tlul_socket|fifo|s1n_|8000' "$VARIANT/xbar/xbar_main.sv"
grep -nE '8000|ADDR|MASK' "$VARIANT/xbar/tl_main_pkg.sv"
grep -nE 'u_host_adapter|u_xbar_main|u_uart0|u_gpio0|u_timer0|Intg|MAX_REQS' "$VARIANT/demo_soc.sv"
```

Open `src/flexsoc/tasks/design/soc/interconnect/tlul_gen.py`. `native_config()` projects the accepted logical nodes, connections, windows and pipeline selections into the native TLGen schema. `FabricGenerator` invokes the actual `vendor/opentitan_tlgen/util/tlgen.py` with `--topcfg` and `--outdir`. The exact command and exit status are saved in the native log. TLGen emits the crossbar and address package; FlexSoC selects those two RTL outputs and renders the integration top from `src/flexsoc/templates/design/soc/soc.sv.j2`.

The two-device topology uses a native one-to-many TL-UL socket, not a Python-generated transaction engine. Native primitives implement the request and response channels and decode. The top-level `u_host_adapter` is an actual `tlul_adapter_host` with `MAX_REQS(1)`; it bridges the UART's native `req/gnt/valid/rdata/err` interface to TL-UL.

It enables command and write-data integrity generation; response integrity checking is disabled for this profile. That is a deliberate recorded profile limitation, not an integrity qualification.

Read the generated socket address selection and compare it with the address package. Trace `tl_uart_host_h2d/d2h` from the host adapter to `u_xbar_main` and then `tl_gpio_h2d/d2h` and `tl_timer_h2d/d2h` to the released IPs.

The UART's unused CSR input receives `tlul_pkg::TL_H2D_DEFAULT` and its CSR output is disconnected. In the buffered variant compare the native FIFO depth/pass parameters against the direct variant; the authored GPIO request FIFO pass flag changes the request behavior, not the address map.

### 8.2 RegIface: FlexSoC builds a structural fabric from PULP

```bash
# Run this block in the RegIface workspace only.
cat "$VARIANT/xbar/reg_main_pkg.sv"
grep -nE 'addr_decode|reg_demux|reg_mux|reg_err_slv|reg_cut|s1n_|sm1_' "$VARIANT/xbar/xbar_main.sv"
grep -nE 'host_uart_host_|local_gpio0_|local_timer0_|u_xbar_main|u_uart0|u_gpio0|u_timer0' "$VARIANT/demo_soc.sv"
```

Read `src/flexsoc/tasks/design/soc/interconnect/reg_iface_gen.py` and the three templates in `src/flexsoc/templates/design/soc/interconnect/reg_iface/`. `render_crossbar()` computes each host's reachable targets, decoder rules and per-device fan-in. `package.sv.j2` renders the bus structs and host-specific address map. `xbar.sv.j2` renders the actual structural instances. `top.sv.j2` renders the UART adapter, local CSR address conversion and IP bindings.

For this single-host fixture, the decoder has three choices: GPIO, timer and a local error target. The generated `u_decode_uart_host` receives the host address extended by one bit; its default index selects the error port of `s1n_uart_host`, the `reg_demux`. `err_uart_host` is the actual `reg_err_slv` with `ERR_VAL=32'hffffffff`.

GPIO and timer each have one incoming host, so the template directly connects the request/response path rather than instantiating redundant `reg_mux` instances. When a topology has multiple hosts reaching a device, the generator renders `reg_mux` for that fan-in. Do not expect to find it instantiated in this single-host tutorial.

Trace the global address to `local_gpio0_req` or `local_timer0_req` in the top. The validated aligned power-of-two windows allow the address to be sliced to the 4-bit GPIO or 5-bit timer CSR offset.

This is why the window size and alignment checks matter. The native UART grant is related to the RegIface completion handshake; the integration generates the corresponding native response. The UART's unused CSR request is tied to zero.

For `BUFFERED=1`, find `cut_uart_host` and `cut_gpio` (`reg_cut`). No cut is emitted at the timer. `reg_cut` provides the native completion-handshake buffering; it is not an AXI-style independent five-channel FIFO. This is a structurally generated network analogous to TLGen, with PULP RTL implementing the individual operations.

### 8.3 AXI4-Lite: configure an existing native crossbar

```bash
# Run this block in the AXI4-Lite workspace only.
cat "$VARIANT/xbar/axi_lite_main_pkg.sv"
grep -nE 'NumHosts|NumDevices|NumRules|Cfg|AddrMap|axi_lite_xbar|spill_register|u_cut_' "$VARIANT/xbar/xbar_main.sv"
grep -nE 'host_busy_q|host_req_q|RESP_DECERR|local_gpio0_|local_timer0_|u_xbar_main|u_uart0' "$VARIANT/demo_soc.sv"
```

Read `src/flexsoc/tasks/design/soc/interconnect/axi_gen.py` (`render_crossbar`, `render_top`) and `src/flexsoc/templates/design/soc/interconnect/axi_lite/`. PULP already provides `axi_lite_xbar`, so FlexSoC does not rebuild its internal arbitration. Instead it emits the native `Cfg` struct, typed arrays, address rules and optional independent channel cuts.

In this example `NumHosts=1`, `NumDevices=2`, `NumRules=2`, address and data widths are 32, and `MaxMstTrans`/`MaxSlvTrans` are 1. The native 64-bit rule type can represent an exclusive upper address bound of `2**32` even for a 32-bit bus.

The top-level adapter has `host_busy_q` and `host_req_q`. Follow the native UART request as it becomes AW/W or AR; the adapter handles the independent channel handshakes and returns the completed B or R result. No AXI burst or transaction ID is implied for AXI4-Lite.

At the serial readback boundary, DECERR is normalized to `32'hffffffff`; native PULP error data is not assumed to be all ones. The error indication is retained. The local GPIO/timer address conversion again follows their aligned CSR windows.

For `BUFFERED=1`, find five `spill_register` instances on each selected port: `u_cut_uart_host_aw`, `_w`, `_ar`, `_b`, `_r`, and the corresponding `u_cut_gpio_*` instances. The forward and reverse channel connections are generated separately. The underlying crossbar is fully connected in this profile. This is a parametrized crossbar generator, not a second AXI implementation.

### 8.4 AXI4 Full: native crossbar, endpoint guards, bridges and RAM

```bash
# Run this block in the AXI4 Full workspace only.
cat "$VARIANT/xbar/axi_main_pkg.sv"
grep -nE 'NumHosts|NumDevices|NumRules|Cfg|AddrMap|Connectivity|axi_xbar|u_cut_' "$VARIANT/xbar/xbar_main.sv"
grep -nE 'u_xbar_main|u_guard_|u_error_|u_mem_ram|ram_storage|ram_strb|u_bridge_peripheral|BURST_INCR|RESP_SLVERR' "$VARIANT/demo_soc.sv"
```

The same `axi_gen.py` selects the `axi/` templates. `full_ports()` derives flat port widths and directions from the topology. `render_full_top()` computes the RAM word count, address offset bits and byte shift. Open `src/flexsoc/templates/design/soc/interconnect/axi/{package,xbar,top}.sv.j2` to follow how these values become SystemVerilog.

In the generated package, `AddrWidth` and `DataWidth` equal `WIDTH`, `HostIdWidth=4` and `DeviceIdWidth=HostIdWidth+$clog2(2)=5`. The channel structs distinguish host and device ID types. The crossbar `Cfg` carries two hosts, two devices, two address rules and configured outstanding limits of four. The generated `Connectivity` uses host/device order: CPU can reach both devices; DMA can reach RAM only.

For the packed array the rendered initializer is `'{2'b01, 2'b11}` (host index 1 = DMA, host index 0 = CPU; bit 0 = RAM). Read the array declaration together with the initializer instead of interpreting its textual order as CPU-first.

`u_axi_xbar` instantiates the original PULP `axi_xbar`. Its `ATOPs` parameter enables transport of the extension; this is not an atomic memory implementation. The generated top connects `cpu_*`/`dma_*` pins to typed requests and responses, then to `u_xbar_main`.

Read the top-level endpoints in this order:

| Generated RTL | Source of behavior |
|---|---|
| `u_guard_ram`, `u_guard_peripheral` | PULP `axi_demux` chooses valid endpoint or error responder from AW/AR fields. |
| `u_error_ram`, `u_error_peripheral` | PULP `axi_err_slv` returns SLVERR for unsupported burst, lock and ATOP requests. |
| `u_mem_ram` | PULP `axi_to_detailed_mem`, one bank, connected to the internal RAM request/response signals. |
| `ram_storage` | Synthesizable generated synchronous storage array; per-byte writes under `ram_strb`; no array reset. |
| `u_bridge_peripheral` | PULP `axi_to_axi_lite`; same-width conversion and INCR burst splitting. |
| `peripheral_*` | Flat AXI-Lite pins; these reach the external Cocotb responder only during simulation. |

Unmapped addresses are rejected by the crossbar with DECERR. The guards handle mapped but unsupported operations with SLVERR. This distinction is checked by the authored scenario. In the buffered variant `u_cut_cpu` and `u_cut_ram` are `axi_cut` instances; DMA and peripheral remain directly connected. No global pipeline is inserted.

### 8.5 Verify ownership and generated file identity

The package types, top-level and crossbar are generated from authored inputs. The PULP and OpenTitan primitive implementations are not generated anew. The native source files are captured by the import inventory or discovered by the resolved filelist. To locate the pinned source implementation in this checkout, use:

```bash
find "$REPO/vendor" "$RUN/design/rtl/dependencies" -type f \
    \( -name 'axi_xbar.sv' -o -name 'axi_lite_xbar.sv' -o -name 'reg_demux.sv' \
       -o -name 'reg_cut.sv' -o -name 'tlul_socket_1n.sv' -o -name 'axi_to_detailed_mem.sv' \) | sort
```

The final filelist, not the number of copies returned by `find`, identifies the actual compiled version. The generated files are recorded under `.fx/evidence/design/soc/generation/evidence.json`. A pristine rerun can explicitly use `soc --run --force`; manually modified or untracked outputs are rejected rather than overwritten silently.

<a name="9-filelist-resolve-the-real-rtl-closure"></a>

## 🏗️ 9. Filelist: resolve the real RTL closure

```bash
fx flist --run
fx flist --validate
fx flist --show
cat "$VARIANT/flist/rtl.f"
python -m json.tool "$VARIANT/flist/rtl.f.json" | less
less "$VARIANT/flist/slang.log"
```

`flist --run` invokes Slang. It consumes the selected top, ordered source/include seed and the available pinned libraries. It resolves the complete ordered RTL closure, including fabric primitive dependencies; the native log records the tool operation. `rtl.f` is the actual list of compilation inputs. It does not include unrelated interface tops or the later testbench wrapper.

Compare the source seed with this final filelist. For UART, look for the actual UART/GPIO/timer RTL, the selected generated crossbar/package and appropriate vendor socket/decoder/xbar. For Full AXI, look for `axi_xbar.sv`, its demux/mux support, `axi_to_detailed_mem.sv`, `axi_to_axi_lite.sv`, and the generated `demo_soc.sv`.

The source order matters for SystemVerilog package and type dependencies. Include paths and source fingerprints are tracked in `rtl.f.json`. The separate Filelist Evidence lives under `.fx/evidence/design/rtl/flist/<itf>/`.

`CLEAN` means the recorded closure matches its inputs; it is not a functional PASS. `--validate` verifies the saved closure without running Slang again. This is the same vertical stage used for IPs: no additional SoC-specific filelist framework is needed.

<a name="10-graph-elaborate-and-inspect-the-hardware"></a>

## 🧩 10. Graph: elaborate and inspect the hardware

```bash
fx graph --run
fx graph --validate
fx graph --summary
fx graph --show --json --itf "$ITF"
ls -lh "$VARIANT/graph/"
wc -c "$VARIANT/graph/ast.json"* "$VARIANT/graph/graph.json"
less "$VARIANT/graph/slang.log"
```

Graph invokes Slang with the actual current filelist and selected top. The primary artifact is `graph/ast.json.gz` (legacy: `graph/ast.json`), the full lossless native elaborated AST with source metadata. `graph/graph.json` is the compact FlexSoC index of hierarchy, boundary ports, clock/reset events and structural associations. It is not a replacement for the AST. Inspect the index keys without printing the much larger AST:

```bash
python - <<'PY'
import json, os
from pathlib import Path
root = Path(os.environ['RUN']) / 'design/rtl/interfaces' / os.environ['ITF'] / 'graph'
index = json.loads((root / 'graph.json').read_text())
for name in (index.get('ast_file', 'ast.json'), 'graph.json'):
    print(name, f'{(root / name).stat().st_size / 2**20:.2f} MiB')
print('Index keys:', list(index))
PY
```

Use the graph view and actual elaborated hierarchy to correlate `demo_soc`, `u_xbar_main` and the configured instances. A source text declaration alone is not proof that a parameterized instance is present after elaboration; Graph observes the selected hardware.

This matters for UART `EnableHost=1` and for the optional buffering nodes. In the AXI example the wider channel structs, ID routing and real native components enlarge the AST. The size commands above report the current run rather than hardcoding a number.

Graph Evidence is in `.fx/evidence/design/rtl/graph/<itf>/`. Validation reads it; it does not rerun elaboration. A structural graph describes the hardware but does not itself prove a CDC, timing or protocol property.

<a name="11-lint-read-the-actual-diagnostics"></a>

## 🔬 11. Lint: read the actual diagnostics

```bash
fx lint --run --tool all
fx lint --validate
fx lint --summary
fx lint --show --priority P0,P1
fx config --unset-option lint.priority
fx lint --show --owner ip
fx config --unset-option lint.owner
find "$RUN/dv/rtl/lint/$ITF" -type f | sort
```

This launches Slang, Verilator lint-only, Verible syntax and Verible lint. Slang and Verilator analyze the actual top/closure; Verible operates on source files. The execution reporting groups actual native process calls by analyzer. Verible lint exit 1 can represent recorded rule violations rather than failure to analyze. FlexSoC retains each native exit code and diagnostic, and the analyzer result determines the reported execution status.

Inspect priority, native severity, rule, owner, source path and line. `ip` includes system integration/package-specific RTL; `common` identifies shared/vendor dependencies. Do not interpret an execution PASS as P0/P1-free RTL. The P0–P3 catalog is `src/flexsoc/tasks/design/rtl/lint/priority-map.json`; it is not changed by the tutorial. Findings remain in the native logs and recorded summaries. `--validate` checks the saved analysis and freshness; it is not an engineering waiver.

For a generated finding open the named system RTL line and trace it to the relevant template and authored input. For a common finding inspect the actual filelist entry and upstream primitive. This keeps investigation separate from modification of vendor code.

<a name="12-sdc-inspect-the-structural-timing-constraints"></a>

## 📊 12. SDC: inspect the structural timing constraints

```bash
fx sdc --run
fx sdc --show
cat "$VARIANT/sdc/demo_soc.sdc"
# Review/edit the SDC in Vim if necessary.
fx sdc --validate
python -m json.tool "$VARIANT/sdc/results/summary.json"
```

The SDC producer consumes the existing clean Graph and Config clock/reset intent. The template is `src/flexsoc/templates/design/rtl/sdc/constraints.sdc.j2`. Find the primary `clk_i` clock definition at 10 ns, its reset treatment, input and output constraints, and any unresolved domain notes. Clock/reset intent derives from the Config authored in section 3; associations derive from Graph. There is no separate duplicate timing-intent file to edit in this example.

The UART TX enable can be constant in this profile; a `PARTIAL` structural result can report an unresolved domain. It is not correct to invent a clock association to suppress that observation. `GENERATED` or `PARTIAL` is a production status, not static timing sign-off.

The SDC file is editable, and `fx sdc --validate --itf "$ITF"` is available for explicitly accepting its current bytes if you edit it. It does not invoke STA.

Before proceeding, inspect system CDC/RDC as independent structural screens:

```bash
SDC="$VARIANT/sdc/demo_soc.sdc"
fx cdc --run --itf "$ITF" --sdc "$SDC"
fx cdc --validate --itf "$ITF"
fx cdc --show --itf "$ITF"
fx rdc --run --itf "$ITF" --sdc "$SDC"
fx rdc --validate --itf "$ITF"
fx rdc --show --itf "$ITF"
fx cdc --summary --itf "$ITF"
fx rdc --summary --itf "$ITF"
```

### Inspect pre-scan DFT independently

CDC, RDC and DFT consume the same persisted Slang Graph (`graph.json` and
`ast.json.gz`). The selected SDC is a separate, explicit intent input; none
of these stages regenerates Graph or executes another analysis. Review the
clock/reset roots, crossing endpoints, rule findings, timing-exception audit
and residual obligations before drawing conclusions. A timing exception is
not a CDC/RDC waiver.

```bash
fx dft --run --itf "$ITF" --sdc "$SDC"
fx dft --validate --itf "$ITF"
fx dft --show --itf "$ITF"
fx dft --summary --itf "$ITF"
```

This first screening deliberately uses the accepted functional SDC. The lab
has not established a scan-shift mode; a REVIEW for unresolved shift controls,
reset inactivity or multiple partitions is a valid engineering observation.
A technical FAIL must be diagnosed, not waived. If the run reports a nonzero
exit, inspect `--show` separately. Do not copy illustrative mode assumptions
into the functional SDC to make DFT pass. A genuine shift experiment requires
its own workspace-local `<top>.sdc` with justified stable controls. DFT PASS
covers only the implemented pre-scan structural checks, not scan insertion,
ATPG or fault coverage. DFT is optional for L2 unless explicitly allocated by
the Testplan; an allocated gate also needs current, verified, review-closed
Evidence. See [DFT screening and review](../reference/05_structural_verification.md#independent-rtl-dft-screening).

A technical FAIL may be a valid recorded analysis with nonzero exit status;
stop to diagnose it. A reviewed IP does not automatically close system
crossings. Document assumptions, remaining findings and scope gaps; do not
claim system qualification or blanket acceptance from this exercise.

<a name="13-tb-scaffold-the-real-simulator-boundary"></a>

## 🧩 13. TB: scaffold the real simulator boundary

```bash
fx tb --setup --period-ns 10
ls -l "$TB"
cat "$TB/demo_soc_tb.sv"
cat "$TB/demo_soc_tb.py"
cat "$TB/Makefile"
fx tb --validate
fx tb --show
```

The three files are editable scaffolds. The template sources live under `src/flexsoc/templates/dv/rtl/functional/tb/cocotb/`. Inspect them one by one:

| File | What to read |
|---|---|
| `demo_soc_tb.sv` | The wrapper module, actual top ports and the `u_dut` instance of `demo_soc`. |
| `demo_soc_tb.py` | Clock/reset setup, configured signal binding, scoreboard and shared scenario runtime entry. |
| `Makefile` | Selected HDL top, Verilator invocation options, Cocotb entry module and the actual `flist/rtl.f` compilation input. |

The UART wrapper exposes RX/TX, GPIO data/enable/interrupt and timer interrupt. It does not create an alternate CSR master for the processorless system. The Full AXI wrapper exposes CPU/DMA and peripheral ports with widths derived from the generated top. `AxiBus.from_prefix(dut, "cpu")` in the test binds actual wrapper handles; it does not bind to a Python representation of the fabric.

The 10 ns clock corresponds to the Config and the authored serial timing. TB validation checks the wrapper, Python and current RTL closure with real Slang where applicable. It does not run Make or Verilator. `rtest --run` owns execution. The distinction between wrapper scaffold and authored scenario means you can change stimulus without rewriting the wrapper or changing the generated local support.

<a name="14-rtl-tests-author-and-execute-the-scenario"></a>

## 🔬 14. RTL Tests: author and execute the scenario

```bash
fx rtest --setup
cat "$RUN/dv/rtl/functional/scenarios/functional.py"
# Edit: rename the initial scenario and replace its incomplete body.
mv "$RUN/dv/rtl/functional/scenarios/functional.py" \
   "$RUN/dv/rtl/functional/scenarios/$SCENARIO.py"
cp "$COMMON/dv/rtl/functional/scenarios/$SCENARIO.py" \
   "$RUN/dv/rtl/functional/scenarios/$SCENARIO.py"
less "$RUN/dv/rtl/functional/scenarios/$SCENARIO.py"
fx rtest --validate
fx rtest --list
fx rtest --run --test "$SCENARIO" --coverage
fx coverage --run
fx coverage --summary
```

### Inspect the autonomous verification workspace

```bash
FUNCTIONAL="$PWD/dv/rtl/functional"
ls "$FUNCTIONAL/support"
find "$FUNCTIONAL/scenarios" -name '*.py' -print
ls "$FUNCTIONAL/interfaces/$ITF/tb/cocotb"
```

The generated wrapper, Python testbench and Makefile bind the actual Graph
ports. Authored `scenarios/` define configuration, stimulus, independent
expectations and checks. The local `support/` owns drivers, runtime,
scenario loading, scoreboard and vector export. See the
[TB and scenario contract](../reference/06_functional_verification.md#scenario-api)
for the six generated Python modules. Use local imports (`from support import
Scenario`), not backend imports. Setup preserves authored edits; never replace
an older workspace's support without an explicit migration.

Use [direct Make/Cocotb execution](../reference/06_functional_verification.md#execute-a-generated-testbench-independently)
if you want to run the generated testbench without FlexSoC installed. Supply
its resolved RTL filelist, any scenario-specific parameters, the local CSR
map and the Model data/code actually consumed by the case. Direct Make does
not produce framework Evidence or qualification; the commands in this lab use
`rtest --run` to record those results.

The configured scenario template has sections for the scenario identity, configured fabric and endpoints, independent inputs and expected results, the functional sequence and its entry point. The authored reference scenario uses `Scenario` from the generated local `support` package.

Its `build(seed=1)` returns the actual scenario object. The initial incomplete `functional.py` is renamed and replaced, not left alongside the completed scenario. `validate` builds and accepts the authored scenario but does not simulate it.

`rtest --run` launches Make, Verilator and Cocotb using the accepted wrapper and scenario. The simulator compiles the real RTL filelist. A zero process exit alone is insufficient: JUnit, actual functional activity, checks and the finalized runtime trace must agree. Each scenario specifies a simulation-time limit (`20000 us` for UART, `2000 us` for AXI memory); the native process also has its CLI timeout.

### 14.1 UART: follow the transaction from serial bit to register and back

Open `host_system.py`. `frame(byte)` returns start bit 0, eight LSB-first data bits and stop bit 1. At 100 MHz, `BIT_CYCLES = round(100_000_000 / 115_200) = 868`. `send()` drives the real `uart_rx_i` through `tb.drive`; `receive()` waits for actual TX start bits and checks each observed bit near the middle of its nominal bit cell. The external peer is not the UART IP model; it is an independent bit-level test driver.

The `write()` helper sends `[0xA5, 1, byte_enable, address LE32, data LE32]` and verifies idle TX. The released bridge has no serial write ACK. `read()` sends `[0xA5, 0, 15, address LE32]` concurrently with reception of `[0x5A, 1, 0, error, expected data BE32]`. The response is checked as actual serialized bits. The sequence uses real pin checks rather than simulator internal state injection.

| Ordered test event | Authored operation | Observable check |
|---|---|---|
| Reset | RX idle, GPIO input zero; reset 8 cycles | GPIO register at `0x80000004` reads 0. |
| Full write | Write `0xF5` at GPIO + 4 | `gpio_o=5`, `gpio_en_o=15`; readback `0xF5`. |
| Partial write | Write `0xA3`, byte enable 1, same register | `gpio_o=3`, `gpio_en_o=10`; readback `0xA3`. |
| GPIO interrupt | Write `0x100` at GPIO + 8, drive `gpio_i=1` | IRQ asserts, input register reads 1, IRQ clears when input returns low. |
| Timer | Compare 10 at Timer + `0x18`, write enable at +4 and control at +0 | IRQ asserts; Timer +8 reads 1. |
| Decode boundary | Read `0x80000010` | Serialized error flag 1 and data `0xFFFFFFFF`. |
| Recovery | Read GPIO +4 again | `0xA3` still present; invalid request did not alias the register. |
| Reset recovery | Reset again | GPIO output/enable and timer IRQ zero, register reads zero. |

The same scenario is used for the three fabrics and both buffering choices. Only the internal protocol and latency change. This proves the serial-controlled integration through the actual hardware path for these directed cases.

### 14.2 AXI4 Full: drive masters and observe five independent channels

Open `axi_memory.py`. The scenario instantiates `AxiMaster` for the CPU and DMA prefixes and `AxiLiteRam` for the external peripheral prefix. All use `dut.clk_i`, `dut.rst_ni` and `reset_active_level=False`. The BFM does not own the ATOP extension field; the scenario drives `cpu_awatop` and `dma_awatop` explicitly. The word length is read from the actual `cpu_wdata` handle. The internal RAM is never replaced with an `AxiRam` model.

The `write()` and `read()` helpers compare actual native B/R responses; reads additionally compare returned length and independent expected bytes. The asynchronous monitor observes settled signals at falling edge/read-only, counts accepted AW/W/AR activity, completed B and final R beats, tracks pending AR IDs per master and records handshake events.

It checks valid and payload stability while B or R is stalled. This is additional observation of the real bus, not a count of API calls pretending to be hardware transactions.

| Ordered test event | Stimulus | Actual property checked |
|---|---|---|
| Concurrent writes | CPU writes bytes 0–63 at RAM; DMA writes reversed bytes at RAM+64, both AWID 1 | Correct B responses and isolated address contents. |
| Cross-read | CPU reads DMA data; DMA reads CPU data, both ARID 2 | Correct payload and response routing even with shared numeric IDs. |
| Unaligned partial write | CPU writes `A5 5A` at RAM+3 | DMA reads 64 bytes; only offsets 3 and 4 change. |
| Full-to-Lite | CPU writes and reads two bus words at `0x10000000` | Bridge splitting and returned bytes. |
| Read backpressure | Pause CPU R channel; issue RAM and peripheral reads (IDs 5, 6), wait 40 cycles | Two pending requests are observed and R payload stays stable. |
| Write backpressure | Pause CPU B channel; write RAM+128, wait 40 cycles | Stable B response and correct subsequent readback. |
| Unmapped read/write | Access `0x80010000` | DECERR (`resp=3`), no RAM aliasing. |
| Restricted route | DMA reads `0x10000000` | DECERR from sparse connectivity. |
| High address | In the 64-bit profile, read RAM base + `2**32` | DECERR, no truncation alias. |
| Exclusive requests | Read/write RAM with `lock=1` | SLVERR (`resp=2`). |
| WRAP | Four-beat read with `burst=2` | SLVERR. |
| ATOP | Drive `cpu_awatop=0x10`, issue store | SLVERR; later read confirms RAM unchanged. |
| Drain and reset | Check pending count zero, reset at a quiescent boundary | Both original RAM regions remain correct. |

The monitor requires CPU outstanding reads to reach at least two and at most four, and both CPU B/R stall measurements to be nonzero. Its recorded activity is tested in the same scenario. This does not claim exhaustive AXI protocol compliance: it verifies precisely these directed operations. FIXED rejection is implemented in RTL but is not a distinct stimulus in this scenario.

<a name="15-results-inspect-the-run-scoreboard-and-report"></a>

## 📊 15. Results: inspect the run, scoreboard and report

> **🔎 Engineering checkpoint.** Require observed checks at the intended system boundary. Compare the transaction scoreboard with the corresponding known-answer model.

```bash
fx rtest --show
fx rtest --show --json --itf "$ITF" --test "$SCENARIO"
fx rtest --summary
ls -lh "$RESULT"
python -m json.tool "$RESULT/run.json"
less "$RESULT/sim.log"
cat "$RESULT/results.xml"
python -m json.tool "$RESULT/config.json"
tail -n 10 "$RESULT/control.jsonl"
```

The native results are stored under `dv/rtl/functional/interfaces/<itf>/results/<test>/`. Read the artifacts according to their responsibilities:

| Artifact | Meaning |
|---|---|
| `run.json` | FlexSoC run outcome, native exit code, actual activity/check counts, cases, measured metrics and artifact identities. |
| `sim.log` | Actual build and simulator diagnostics. Inspect the first causal error, not only the final Make exit. |
| `results.xml` | Native Cocotb JUnit result; distinguishes a failed case from a successful simulation. |
| `config.json` | Runtime seed, parameters, model/CSR configuration, clocks, resets and verification policy. |
| `control.jsonl` | Runtime control/events and final outcome. For AXI it includes authored `axi_handshake` events. |
| `inputs/`, `requested/`, `accepted/`, `expected/`, `actual/` | Recorded vector/event categories when populated by the scenario/runtime. They distinguish intended, driven, transferred and observed values. |
| `wave.fst` | Native simulated signal transitions, when produced. |

Do not infer that every vector category contains records for every scenario; these examples use signal-level and BFM transactions rather than a configured streaming datapath. The run record and actual control/scoreboard events are authoritative for the activity in this run.

The E2E asserts `status == "PASS"`, `checks_executed > 0`, `inputs_applied > 0` and `checks_failed == 0`. Run the same check manually:

```bash
export RESULT
python - <<'PY'
import json, os
from pathlib import Path
r = json.loads((Path(os.environ['RESULT']) / 'run.json').read_text())
for key in ('status', 'exit_code', 'inputs_applied', 'checks_executed',
            'checks_failed', 'transactions_completed'):
    print(f'{key}: {r.get(key)}')
assert r['status'] == 'PASS', r
assert r['inputs_applied'] > 0 and r['checks_executed'] > 0
assert r['checks_failed'] == 0
PY
```

Use the actual values in this file, not a copied transcript from another width or buffering configuration. An exit code of zero with no meaningful checks is not sufficient. For the AXI case inspect the actual monitor events:

```bash
# AXI Full only: summarize the observed bus events by master and channel.
python - <<'PY'
import json, os
from pathlib import Path
from collections import Counter
path = Path(os.environ['RESULT']) / 'control.jsonl'
counts = Counter()
for line in path.read_text().splitlines():
    event = json.loads(line)
    if event.get('op') == 'axi_handshake':
        counts[event['master'], event['channel']] += 1
for key, count in sorted(counts.items()):
    print(*key, count)
PY
```

For debugging, the source of the event format is the call to `tb.artifacts.event("axi_handshake", ...)` in `axi_memory.py`. The scenario counts completed B and final R responses, not every R data beat as a separate completed transaction. The per-channel event summary above is not a full AXI protocol scoreboard or a reconstruction of every W/R beat.

### Generate the standalone report

```bash
fx rtest --report
fx rtest --view
```

The saved HTML snapshot is `dv/rtl/functional/reports/<itf>/scenario-<test>.html`. `--view` generates the report and requests opening it in the browser. The report consumes saved results; it never compiles or simulates. Use it to inspect checks, run status, metrics and links to the original artifacts. `rtest --show` remains a read-only result view; it does not generate this report implicitly.

<a name="16-waveforms-debug-the-system-by-transaction"></a>

## 📊 16. Waveforms: debug the system by transaction

> **🔎 Engineering checkpoint.** Choose one transaction and follow its handshake, address, payload and response; do not infer protocol correctness from a static signal snapshot.

Waveform viewing uses the existing recorded simulation. Neither `--wave` nor viewer preparation reruns a test. Use the same `ITF`, `SCENARIO` and `RUN` variables from the successful run.

### 16.1 First inspection: top-level ports

```bash
# Validate the dump and create viewer support files without starting a GUI.
fx rtest --wave \
    --viewer surfer --wave-view ports --prepare-only --json

# Open the result with a compact top-level port view.
fx rtest --wave \
    --viewer surfer --wave-view ports
```

`functional` groups clocks/reset, functional ports and available metadata; `ports` selects declared DUT ports; `all` selects the entire recorded hierarchy; `empty` starts without a preselected signal list. For these systems, start with `ports` or a custom layout, then inspect internal signals only as needed. The Full AXI hierarchy can be large.

```bash
# Inspect all recorded levels, only when needed.
fx rtest --wave \
    --viewer surfer --wave-view all

# Or use GTKWave with the original FST.
fx rtest --wave \
    --viewer gtkwave --wave-format auto --wave-view ports
```

The viewer preparation resolves actual dump declarations, validates the FST conversion, generates a layout and writes derivatives under `$RESULT/viewer/`. Surfer uses converted VCD by default; GTKWave uses the original FST, while conversion is also used for discovery/validation. Inspect `viewer.json`, `conversion.json`, `wave.sucl` or `wave.gtkw` as applicable. These derivatives are not the simulation's execution evidence. A large VCD costs disk space; avoid loading all signals unnecessarily.

If GUI launch is unavailable in your WSL session, `--prepare-only --json` still exposes the effective layout and prepared files. Use `--display-backend x11` or `wayland` explicitly only if appropriate to your graphical environment.

### 16.2 UART: an authored layout for serial, GPIO and timer debug

Create a custom layout outside the generated results. Patterns are relative to the actual wrapper and match case-sensitive waveform declarations. The top-level pin patterns below derive from `soc.hjson` and the generated wrapper. The internal native host signals derive from the generator's `host_uart_host_` names; dump optimization may remove individual handles, so inspect reported matches rather than guessing hierarchy.

```bash
LAYOUTS="$RUN/dv/rtl/functional/layouts"
mkdir -p "$LAYOUTS"
cat > "$LAYOUTS/uart-system.json" <<'JSON'
{
  "schema_version": 1,
  "groups": [
    {"name": "Clock and reset", "signals": ["clk_i", "rst_ni"]},
    {"name": "Serial link", "signals": ["uart_rx_i", "uart_tx_o", "uart_tx_en_o"]},
    {"name": "GPIO", "signals": ["gpio_i", "gpio_o", "gpio_en_o", "gpio_irq_o"]},
    {"name": "Timer interrupt", "signals": ["timer_irq_o"]},
    {"name": "Native UART host", "signals": ["u_dut.host_uart_host_*"]}
  ]
}
JSON
fx rtest --wave --viewer surfer \
    --wave-layout "$LAYOUTS/uart-system.json" --prepare-only --json
fx rtest --wave --viewer surfer \
    --wave-layout "$LAYOUTS/uart-system.json"
```

Work in this order:

1. **Reset**: locate the low pulse of `rst_ni`; confirm GPIO and timer outputs are reset. The UART idle state is high.
2. **Serial framing**: zoom around the first falling edge on `uart_rx_i`. A nominal bit cell is 868 clocks, approximately 8.68 us. Set the time cursors at adjacent bit boundaries; inspect start, LSB-first data and stop bits. A full command spans many such cells, much longer than internal bus latency.
3. **Host transaction**: locate `host_uart_host_req` and `host_uart_host_gnt`, with `addr`, `we`, `wdata`, `be`, then `valid`, `rdata`, `err`. For the first read the address is `0x80000004`. Zoom into this short bus interval separately from the serial transfer. The host request and response are real RTL signals.
4. **GPIO write**: display GPIO data and enable in hex. Find the transition to `gpio_o=5`, `gpio_en_o=F`, then to `3` and `A` after the byte write. Correlate with the native address/data/byte-enable transaction. Do not expect a serial write ACK.
5. **Interrupts**: zoom around the `gpio_i` transition and `gpio_irq_o`, then around `timer_irq_o` rising after programming the timer. These are top-level effects, not internal values forced by the testbench.
6. **Decode failure and recovery**: find the native host address `0x80000010`, the returned error and readback. The subsequent access to `0x80000004` returns `0xA3`. Decode failure does not alter the valid peripheral.
7. **Final reset**: locate the final reset pulse and the cleared GPIO and timer IRQ values, followed by serial readback of zero.

To inspect a fabric-specific detail, open `--wave-view all` or add a new group using the actual dump names. The generated top declares `tl_uart_host_h2d/d2h` for TL-UL, `reg_uart_host_req/rsp` for RegIface and `axi_uart_host_req/rsp` for AXI-Lite. These structs may be displayed as packed vectors or decomposed members depending on the simulator dump. Do not assume a member path is present until the viewer confirms it.

| Fabric | Internal signals or hierarchy to find | What to correlate |
|---|---|---|
| TL-UL | `u_dut.u_host_adapter`, `u_dut.u_xbar_main`, TL request/response | A-channel valid/ready/address/mask/data; D-channel valid/ready/data/error; GPIO vs timer decode. |
| RegIface | `u_dut.u_xbar_main.u_decode_uart_host`, `dev_sel_uart_host`, `s1n_uart_host_*`, `cut_uart_host`, `cut_gpio` in buffered variant | Valid/write/address/wstrb, completion `ready`, response data/error and selection of the error target. |
| AXI4-Lite | `u_dut.host_busy_q`, `u_dut.host_req_q`, `u_dut.u_xbar_main.u_axi_lite_xbar`, channel cuts in buffered variant | Independent AW/W acceptance, B completion, AR/R transfer and DECERR normalization at UART boundary. |

These are source-defined RTL names. The waveform viewer lists the actual available signals, including optimized-away/missing patterns as applicable. Compare direct and buffered runs using the same logical groups in separate workspaces; latency may change, but the external readback and output checks remain identical.

### 16.3 AXI Full: an authored layout by channel and endpoint

The Full AXI generator exposes flat `cpu_*`, `dma_*` and `peripheral_*` pins. Grouping by channel avoids loading the entire internal PULP hierarchy. The following JSON uses actual flat pin prefixes generated by `full_ports()`:

```bash
LAYOUTS="$RUN/dv/rtl/functional/layouts"
mkdir -p "$LAYOUTS"
cat > "$LAYOUTS/axi-memory.json" <<'JSON'
{
  "schema_version": 1,
  "groups": [
    {"name": "Clock and reset", "signals": ["clk_i", "rst_ni"]},
    {"name": "CPU AW", "signals": ["cpu_awvalid", "cpu_awready", "cpu_awaddr", "cpu_awid", "cpu_awlen", "cpu_awsize", "cpu_awburst", "cpu_awlock", "cpu_awatop"]},
    {"name": "CPU W", "signals": ["cpu_wvalid", "cpu_wready", "cpu_wdata", "cpu_wstrb", "cpu_wlast"]},
    {"name": "CPU B", "signals": ["cpu_bvalid", "cpu_bready", "cpu_bid", "cpu_bresp"]},
    {"name": "CPU AR", "signals": ["cpu_arvalid", "cpu_arready", "cpu_araddr", "cpu_arid", "cpu_arlen", "cpu_arsize", "cpu_arburst", "cpu_arlock"]},
    {"name": "CPU R", "signals": ["cpu_rvalid", "cpu_rready", "cpu_rid", "cpu_rdata", "cpu_rresp", "cpu_rlast"]},
    {"name": "DMA", "signals": ["dma_aw*", "dma_w*", "dma_b*", "dma_ar*", "dma_r*"]},
    {"name": "External Lite", "signals": ["peripheral_aw*", "peripheral_w*", "peripheral_b*", "peripheral_ar*", "peripheral_r*"]},
    {"name": "RTL RAM port", "signals": ["u_dut.ram_valid", "u_dut.ram_write", "u_dut.ram_addr", "u_dut.ram_strb", "u_dut.ram_wdata", "u_dut.ram_rvalid", "u_dut.ram_rdata"]}
  ]
}
JSON
fx rtest --wave --viewer surfer \
    --wave-layout "$LAYOUTS/axi-memory.json" --prepare-only --json
fx rtest --wave --viewer surfer \
    --wave-layout "$LAYOUTS/axi-memory.json"
```

Do not add the complete `ram_storage` array to a default layout. The RAM request/response signals and the AXI readback are sufficient to debug the directed scenario.

Use hex radix for address/data/strobes, unsigned or hex for IDs and burst length, and binary for valid/ready/reset. A transfer occurs on a rising clock edge where both VALID and READY are asserted. The scenario's monitor samples the settled pre-edge values. A VALID alone is not an accepted transfer.

| Debug target | Signals to align | Interpretation |
|---|---|---|
| 64-byte burst | AW/AR address, LEN, SIZE, W/R data, LAST | At full beat width: 16 beats on 32-bit (`LEN=15`, `SIZE=2`), 8 on 64-bit (`LEN=7`, `SIZE=3`). LAST marks the final accepted beat. |
| Concurrent host IDs | CPU/DMA AWID, BID, ARID, RID | Equal numeric IDs on different hosts must return to the correct host. The downstream package adds a host index bit. |
| Unaligned write | CPU address `0x80000003`, WSTRB, WDATA; RAM port | Only requested bytes at offsets 3 and 4 change. The subsequent DMA read verifies neighboring lanes. |
| Full-to-Lite | CPU address `0x10000000`, CPU burst, `peripheral_*` handshakes | Two native Full bus words are issued as individual Lite accesses; Lite has no burst length or transaction ID. |
| Outstanding reads | CPU ARID 5/6, two AR handshakes, CPU R channel | The test pauses RREADY and issues requests to RAM and peripheral. The measurement requires at least two pending IDs. |
| R/B stalls | CPU `rvalid/rready/rdata/rid/rresp/rlast`, `bvalid/bready/bid/bresp` | While VALID is held and READY is low, response payload remains stable. The scenario deliberately pauses each channel for 40 cycles. |
| Decode errors | Address `0x80010000`, or DMA to `0x10000000`, response | DECERR is `2'b11`. In 64-bit runs the high-address test also returns DECERR. |
| Mapped unsupported access | LOCK, WRAP BURST or AWATOP; response | SLVERR is `2'b10`, not a successful ordinary access. The store-only ATOP attempt leaves RAM unchanged. |
| Reset retention | `rst_ni`, pending protocol activity, final R payload | Reset occurs after outstanding requests drain. The two RAM regions read back the stored data after reset. |

For the 64-byte INCR transfer the exact accepted beat count is determined from the waveform, not the number of clock cycles taken. Compare latency between direct and buffered profiles by measuring from accepted address to accepted response and holding the same transaction definition. Do not claim a throughput difference from the serial UART timing or an unaccepted VALID.

To debug internal ID extension or endpoint arbitration, inspect `u_dut.u_xbar_main.u_axi_xbar`, `u_dut.u_guard_ram`, `u_dut.u_mem_ram` and `u_dut.u_bridge_peripheral` in the actual dump hierarchy. In buffered runs inspect `u_cut_cpu` and `u_cut_ram` inside `u_xbar_main`.

Use the generated RTL to identify which signal is input, which is output and what constitutes an accepted handshake. If the dump omits a specific internal struct member, use the observable flat channels and the recorded event trace rather than inventing a waveform signal.

<a name="17-repeat-the-variants-and-run-the-e2e-regression"></a>

## 🔬 17. Repeat the variants and run the E2E regression

Repeat sections 2–16 for each desired independent workspace. The fixtures and selected edits are the same as those in the native regression. No workspace is reused across interface/width/buffering choices.

| System | Interface | Width | Direct | Buffered |
|---|---|---:|---|---|
| UART/GPIO/Timer | `tlul` | 32 | `False-tlul` | `True-tlul` |
| UART/GPIO/Timer | `reg_iface` | 32 | `False-reg_iface` | `True-reg_iface` |
| UART/GPIO/Timer | `axi_lite` | 32 | `False-axi_lite` | `True-axi_lite` |
| AXI memory | `axi` | 32 | `False-32` | `True-32` |
| AXI memory | `axi` | 64 | `False-64` | `True-64` |

The ten cases are selected by two parameterized tests in `tests/e2e/soc/processorless`. Each case starts with a new temporary workspace and invokes the public `fx` executable via `subprocess.run`, with shell-local workspace context (UART) or explicit workspace and isolation options (AXI memory).

The E2E checks the scaffold, copies the authored fixture as the edit, validates, executes the native tools and asserts the resulting status and actual check counts. It does not import a prebuilt simulator result. The tutorial adds explicit read-only inspections, report generation and viewer operations for manual debugging.

```bash
cd "$REPO"
python -m pytest --collect-only -q tests/e2e/soc/processorless \
    -k 'uart_soc or axi_memory_soc'
python -m pytest -v -rs --require-eda \
    tests/e2e/soc/processorless \
    -k 'uart_soc or axi_memory_soc'
```

For a single configuration:

```bash
python -m pytest -v -rs --require-eda \
    'tests/e2e/soc/processorless/test_uart_system.py::test_uart_soc[True-reg_iface]'
python -m pytest -v -rs --require-eda \
    'tests/e2e/soc/processorless/test_axi_memory.py::test_axi_memory_soc[True-64]'
```

Run the supporting SoC and vertical-stage regressions separately from the E2E:

```bash
python -m pytest -q -rs --require-eda \
    tests/unit/design/soc tests/integration/design/soc \
    tests/unit/executors/test_execution_reporting.py \
    tests/unit/dv/rtl/lint/test_lint_cli_flow.py \
    tests/unit/dv/rtl/lint/test_lint_priority_catalog.py \
    tests/unit/design/model/test_model_flow.py \
    tests/unit/design/model/test_model_cli.py \
    tests/unit/dv/model/test_model_tests_cli.py \
    tests/unit/dv/model/test_python_model_scenarios.py \
    tests/integration/dv/rtl/functional/test_rtl_scenarios_flow.py \
    tests/unit/dv/model/test_model_tests_flow.py
```

All selected native configurations must execute successfully. A missing-tool
skip is not PASS. Inspect the first failing command and its workspace if any
case fails; do not weaken the scenario or waive the dependency fingerprint
check. Read the actual current regression results, rather than combining
outcomes from different release or toolchain revisions.

<a name="18-evidence-workspace-layout-and-source-navigation"></a>

## 🛡️ 18. Evidence, workspace layout and source navigation

### 18.1 Locate everything after the tutorial

```text
RUN/
  .fx/
    settings.json                         # authored Config
    soc/<itf>/provenance.json              # generated source/tool identity
    soc/tlul/tlgen.hjson                   # native projection, TL-UL only
    soc/logs/                             # actual generation attempt logs
    rtl/<itf>/inputs.f                    # ordered source seed
    evidence/                            # stage-owned records and seals
    logs/                                # command logs and metrics
  design/
    soc/
      soc.hjson                           # authored instances and bindings
      xbar.hjson                          # authored topology and address map
      imports.json                        # resolved input inventory
    model/demo_soc_model.py               # authored functional model scaffold
    rtl/
      dependencies/                       # materialized package and shared inputs
      interfaces/<itf>/
        demo_soc.sv                       # generated top
        xbar/<protocol>_main_pkg.sv        # generated protocol types / rules
        xbar/xbar_main.sv                  # generated fabric
        flist/{rtl.f,rtl.f.json,slang.log}  # actual compiled closure
        graph/{ast.json.gz,graph.json,slang.log}
        sdc/demo_soc.sdc                   # generated/editable constraints
        sdc/results/summary.json
  dv/
    model/
      demo_soc_model_tests.py             # scaffolded test runner
      scenarios/functional.py             # authored checks
      results/summary.json
    rtl/
      lint/<itf>/                        # analyzer reports
      cdc/<itf>/                         # independent clock-domain analysis
      rdc/<itf>/                         # independent reset-domain analysis
      dft/<itf>/                         # optional pre-scan screening
      functional/
        support/                         # generated standalone Python modules
        scenarios/<test>.py               # authored native scenario
        layouts/*.json                    # optional authored viewer layout
        interfaces/<itf>/tb/cocotb/       # SV wrapper, Python and Makefile
        interfaces/<itf>/results/<test>/  # simulation artifacts and viewer cache
        execution/<itf>/<test>/           # execution tracking
        reports/<itf>/scenario-<test>.html
```

The workspace is the system development record. The original IP library remains unchanged. The only authored address map is `xbar.hjson`; a native TLGen projection and the generated SV address rules are derived representations. Logs and native input seeds are separated from authored design files. The resolved filelist is a stage output, not a manually maintained duplicate of the seed.

### 18.2 Understand acceptance and recorded evidence

| State or result | Meaning |
|---|---|
| `ACCEPTED` | The current authored input set passed that stage's validation. |
| `RECORDED` | The stage has recorded its technical output set. |
| `CLEAN` | Recorded inputs match the current captured inputs. |
| `STALE` | An input relevant to that record changed; rerun or validate the appropriate producer explicitly. |
| `VERIFIED` | Saved record/output integrity matches the recorded identity. |
| `CORRUPT` | A recorded artifact or integrity seal is inconsistent. Inspect before changing files. |
| `PASS` | A particular technical operation succeeded under its own acceptance rules. |

These are distinct axes. Composition acceptance does not prove simulation success. Lint execution PASS does not mean no findings. A simulation PASS does not mean every protocol operation is covered. Read-only views neither repair nor accept evidence. The system result describes the directed functional tests, not a system qualification.

Use `fx soc --show --json`, `fx flist --validate --itf "$ITF"`, `fx graph --validate --itf "$ITF"` and `fx rtest --show --itf "$ITF" --test "$SCENARIO"` to check the individual stages. Inspect the changed-input names rather than editing recorded digests.

To experiment with address placement, width or pipeline selection, create a new workspace from the same authored fixture and edit it before import/validation; this preserves an unambiguous comparison between runs.

### 18.3 Follow the framework implementation from CLI to artifacts

Paths below are relative to the FlexSoC repository root, not the generated workspace.

| Responsibility | Active source to inspect |
|---|---|
| System orchestration and Evidence | `src/flexsoc/tasks/design/soc/soc.py` — `SocTask.setup`, import/validation and `generate_rtl`; `generation.py` — `FabricGenerator` |
| Authored composition | `src/flexsoc/tasks/design/soc/composition.py` |
| Package resolution and port binding | `src/flexsoc/tasks/design/soc/imports.py` — `ReleaseResolver`, `validate_bindings` |
| Common interconnect topology | `src/flexsoc/tasks/design/soc/interconnect/topology.py` |
| TL-UL native projection | `src/flexsoc/tasks/design/soc/interconnect/tlul_gen.py` and `vendor/opentitan_tlgen/util/tlgen.py` |
| RegIface generator | `src/flexsoc/tasks/design/soc/interconnect/reg_iface_gen.py` |
| AXI-Lite / Full generators | `src/flexsoc/tasks/design/soc/interconnect/axi_gen.py` |
| RTL templates | `src/flexsoc/templates/design/soc/soc.sv.j2`, `interconnect/{reg_iface,axi_lite,axi}/` under the same template directory |
| SoC model context | `src/flexsoc/tasks/design/soc/verification.py` |
| Functional model template | `src/flexsoc/templates/design/model/python/model.py.j2` |
| Model test runner and scenario templates | `src/flexsoc/templates/dv/model/tests/python/model_tests.py.j2` |
| Model test execution | `src/flexsoc/tasks/dv/model/tests.py` |
| Cocotb testbench templates | `src/flexsoc/templates/dv/rtl/functional/tb/cocotb/` |
| RTL scenario and runtime | `src/flexsoc/templates/dv/rtl/functional/tests/scenario.py.j2`, `src/flexsoc/templates/dv/rtl/functional/support/` (local runtime); `src/flexsoc/tasks/dv/rtl/functional/tests.py` (backend orchestration) |
| Actual public flow regression | `tests/e2e/soc/processorless` — `test_uart_soc`, `test_axi_memory_soc` |

Read the template and its caller together: a template is not a protocol specification. The corresponding upstream primitive in the actual resolved filelist provides the native behavior. The scenario provides independent observations and checks. This separation is what makes the same SoC lifecycle work with three different CSR interconnects and the separate AXI Full subsystem.

### Further reading within the existing implementation

- [SoC stage reference](../reference/13_soc_integration.md)
- [IP tutorial](03_multi_clock_dsp.md)
- [Filelist](../reference/04_rtl_design.md#filelist), [Graph](../reference/04_rtl_design.md#graph), [Lint](../reference/05_structural_verification.md#lint), [SDC](../reference/04_rtl_design.md#sdc)
- [TB structure](../reference/06_functional_verification.md#tb), [RTL Tests](../reference/06_functional_verification.md#rtest), [Python scenario API](../reference/06_functional_verification.md#scenario-api)
- [RTL results, reports and waveform layouts](../reference/06_functional_verification.md#result-reports)

The completed tutorial demonstrates two systems, ten parameterized configurations, the native CLI lifecycle, real hardware generation from authored topology, independent functional models and actual pin-level RTL verification. Use the saved workspace and recorded results as the engineering reference, rather than treating an example command or a source template as evidence of a test result.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why must UART transactions pass through the generated fabric instead of direct CSR testbench access?
2. How does an address window or endpoint role constrain routing?
3. Why do the five AXI channels require separate observation and what does backpressure change?

[↑ Return to the tutorial index](readme.md)
