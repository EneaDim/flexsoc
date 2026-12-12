<a name="soc-integration"></a>

# 🧩 SoC integration

[📚 Documentation](../readme.md) · [📖 Reference](readme.md)

*IP reuse · Interconnect · Firmware · System verification*

**🎯 At a glance.** Compose released IP into an authored system, generate the selected fabric and verify the actual integration boundary.

**🎓 Learning objectives.** Read endpoint roles and address windows; distinguish imported IP from generated topology; compare processorless and CPU-based verification workloads.

## 🧭 In this chapter

- [🏗️ Composition and generated interconnect](#composition-and-generated-interconnect)
  - [Ownership and lifecycle](#ownership-and-lifecycle)
  - [First composition](#first-composition)
  - [Authored contract and outputs](#authored-contract-and-outputs)
  - [Evidence and limits](#evidence-and-limits)
  - [Generation, layout and buffering](#generation-layout-and-buffering)
  - [RegIface generation](#regiface-generation)
  - [AXI4-Lite generation](#axi4-lite-generation)
  - [Native system verification](#native-system-verification)
  - [Vendor dependency integrity](#vendor-dependency-integrity)
  - [Processorless AXI4 memory profile](#processorless-axi4-memory-profile)
  - [System reference model and verification scaffolds](#system-reference-model-and-verification-scaffolds)
  - [Ibex development profile](#ibex-development-profile)
- [🏗️ Public options and implementation boundaries](#public-options-and-implementation-boundaries)
- [🧩 Ibex integration](#ibex-integration)
  - [Ownership and profile](#ownership-and-profile)
  - [Firmware and verification](#firmware-and-verification)
  - [Current limitations](#current-limitations)
  - [Template ownership](#template-ownership)
  - [Primitive modernization and native acceptance](#primitive-modernization-and-native-acceptance)
  - [Serial regression timing](#serial-regression-timing)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **Composition** | Select IP releases, instance parameters, address map and endpoints. |
| **Import and validation** | Verify the selected integration closure and authored topology. |
| **Generation** | Create the fabric and top for the selected physical interface. |
| **System DV** | Observe end-to-end transactions or firmware behavior on the actual RTL. |

> [!IMPORTANT]
> Each operation has its own inputs, result and acceptance boundary. Follow the actual lifecycle and inspect Evidence; the map does not imply automatic execution or qualification.

```mermaid
flowchart LR
    L[Selected historical L2 releases] --> I[Verified import]
    C[Authored composition and topology] --> V[Explicit validation]
    I --> V
    V --> G[Fabric and top generation]
    G --> F[Filelist and Graph]
    F --> D[Native system DV]
```

Composition is not system qualification. It reuses selected default structural
closure and tracks the exact imported release, parameter and dependency scope.
An IP's local passing tests do not establish end-to-end system correctness.

<a name="composition-and-generated-interconnect"></a>

## 🏗️ Composition and generated interconnect

The SoC stage implements authored composition, verified package import, explicit
acceptance and TL-UL/RegIface/AXI4-Lite/AXI4 crossbar and top generation. System-specific qualification is distinct from composition and shared RTL verification.

### Ownership and lifecycle

`CLI → SocAPI → LocalExecutor → SocTask.run() → SocResult → renderer`.
The SoC stage owns the topology, selected release resolution, imported
source snapshot and generated interconnect/top. Config owns the project identity and clock/reset intent;
Package owns release storage and transfer. Import uses the shared `Release`
component to verify either storage format and materialize the selected
integration closure without invoking Package Load. No other producer is executed.

| Action | Required input | Side effect |
|---|---|---|
| `--setup` | SoC Config and one physical fabric (saved or `--itf`); optional paired `--ip INSTANCE=IP/VERSION` and `--host INSTANCE` for the UART example | Create only missing editable HJSON files |
| `--import` | Accepted Config, authored `soc.hjson`, explicit `--library` | Verify releases, materialize dependencies, record import Evidence |
| `--validate` | Accepted Config, both HJSON files, verified matching import | Accept the authored composition with shared Evidence |
| `--run` | Accepted composition and selected generator | Generate crossbar, integration top, source seed, native inputs/logs and Evidence |
| `--summary` (default) | Run | Read-only overview |
| `--show` | Run | Read-only detailed inventory and Evidence |

Select the workspace and interface once per interactive flow:

```bash
export FLEXSOC_WS="$PWD/workspace/runs/demo_soc"
fx config --itf reg_iface
fx config --show --options
```

Run the Config selection after initializing the workspace. The shared `itf`
preference lives in `.fx/cli_settings.json`, not in the authored Config
or its Evidence. SoC setup, Filelist, Graph, SDC, Lint and compatible CDC/RDC
commands reuse it. `--ws RUN` overrides the workspace for one invocation;
`--isolated` ignores saved preferences and avoids remembering new overrides,
so isolated scripts must supply the required options explicitly. The saved
interface does not modify `soc.hjson`, `xbar.hjson` or an existing generated
variant. Import, Validate and Run use the authored composition and topology,
not the runtime interface selection. Keep the saved scope consistent with
that topology. Explicit `--json` and `--plain` may also be remembered.
Import resolves shared sources against `--project-root` (default: current
directory). Use `fx soc -h` for options and examples. `--run --force` replaces
only intact, previously recorded generator outputs. Untracked or manually
edited generated files are never silently overwritten.

### First composition

Run from the repository root with its pinned Python environment installed.
The example explicitly authors one active-low clock/reset domain (100 MHz).
A scaffold deliberately leaves addresses and external wiring incomplete.
The following example uses the checked-in authored fixture to complete it;
use a new run directory and do not overwrite an existing design.

```bash
RUN="$HOME/flexsoc-soc-demo"
FIXTURE=tests/fixtures/soc/uart_tlul
test ! -e "$RUN"
export FLEXSOC_WS="$RUN"
fx config --init --name demo_soc --kind soc
cp "$FIXTURE/settings.json" "$RUN/.fx/settings.json"
fx config --validate
fx config --itf tlul
fx soc --setup
# Author the wiring and address map explicitly. In this example use the fixture.
cp "$FIXTURE/soc.hjson" "$FIXTURE/xbar.hjson" "$RUN/design/soc/"
fx soc --import --library hw/ips
fx soc --validate
fx soc --run
fx soc --summary
fx flist --run
fx graph --run
```

The generic 32-bit scaffold intentionally starts with empty instance and
node inventories. The native AXI memory scaffold contains an editable
external host and RAM example with `EDIT` address placeholders. None of
these scaffolds is a validated design.

For the existing UART demonstration,
optional paired `--ip` and `--host` arguments can still populate instance and
endpoint examples. Repeating Setup creates only missing files; it never
infers replacements for authored wiring, addresses or a different interface.
Review both documents before import and validation, especially after a partial
recovery. [Reference fixtures](../../tests/fixtures/soc/README.md) contain
complete profile-specific authored examples.

The fixture targets UART host (`EnableHost=1`), GPIO and RV Timer with TL-UL.
In this processorless fixture the UART CSR endpoint is explicitly inactive.
The Ibex fixture may connect that same CSR endpoint for software configuration
while host mode owns the data FIFOs; qualification remains a scope gap.
The explicit [Ibex firmware build](../tutorials/05_processor_soc.md) generates the
workspace BSP in `sw/bsp/` and links the existing CSR-generated C drivers
from `design/rtl/dependencies/packages/<ip>/<version>/design/rtl/csr/sw/`.
No second driver library or MMIO wrapper is generated. User applications may
use the optional scaffold in `sw/apps/<app>/main.c` (see the tutorial), or
provide any source/build layout. Firmware binaries remain under `sw/build/`
in the example; SoC Evidence accepts the ROM input rather than a software build seal.
Its native host endpoint is a
request/grant/response interface, not TL-UL; the generated top connects
`tlul_adapter_host` with one outstanding request. Command and write-data
integrity generation are enabled; response integrity checking is disabled
for the current imported profile and is not certified.
GPIO occupies 16 bytes at `0x80000000`; RV Timer occupies 32 bytes at
`0x80001000`. The accepted windows match the device-local CSR apertures.
Addresses are authored by the user, never inferred from instance names.

### Authored contract and outputs

- `RUN/.fx/settings.json`: Config identity, `kind: soc`, domain, clock/reset.
- `RUN/design/soc/soc.hjson`: exact release names/versions, selected interfaces,
  instances, domains, parameters, endpoint roles and external port bindings.
- `RUN/design/soc/xbar.hjson`: OpenTitan-style `nodes`, `connections`,
  `addr_range`, `clock_connections`, `reset_connections`, protocol and widths.
  This is the only authored address map.
- `RUN/design/soc/imports.json`: resolved identities, historical L2 scope,
  parameter deviations, file digests, ordered source closure and definitions.
- `RUN/design/rtl/dependencies/`: materialized immutable input sources and
  selected provenance/model/CSR collateral. It is not generated system RTL.
- `RUN/.fx/evidence/design/soc/import/`: shared recorded import Evidence.
- `RUN/.fx/evidence/design/soc/`: shared accepted composition Evidence.

The imported snapshot uses the selected package's sealed default elaboration
filelist and graph. Schema-2 directory releases and schema-3 compact releases
have the same logical inventory. Import verifies all logical SHA-256 digests,
including compressed members, and restores only selected integration files
into a temporary source tree. No unselected DV results or ZIP payload are
published in the system workspace. The original absolute paths are not reused as compilation
inputs. Shared files are resolved by explicit repository-relative origin and
verified against the archived fingerprints. Package-local RTL is resolved
relative to the sealed original workspace, and shared files under `vendor/`
and the supported `hw/ips/` namespaces are resolved against the selected
current project root.

The archived AST may use absolute paths or paths
relative to the original Slang working directory (including `../` for an
external workspace). Import reconstructs that original project root from
verified external source paths and matches normalized AST references exactly
against the sealed source inventory. It never opens the old workspace or
searches by basename. Include search roots with no recorded consumed headers
are omitted; missing or conflicting consumed headers still fail.
Multiple instances of a release
share definitions; conflicting definitions or versions fail. The recorded
source order preserves the imported compilation constraints. Missing,
ambiguous, tampered or incompatible inputs fail rather than being guessed.
The library, Vendor lock and published package files are never modified by SoC operations.

`--validate` checks endpoint compatibility, actual archived port names and
widths, sized constants, complete port bindings, address-window alignment,
non-overlap and bounds, connectivity, instance identity and matching imports.
It accepts the composition and imported bytes, not a hardware implementation.
SystemVerilog elaboration belongs to Filelist/Graph; actual decoder behavior
belongs to the native system scenario.

### Evidence and limits

Import `RECORDED/CLEAN/VERIFIED` means the selected source snapshot is intact.
Composition `ACCEPTED/CLEAN/VERIFIED` means the current authored revision has
passed the supported semantic checks. Neither proves RTL correctness.
Changing an address stales composition acceptance, not the immutable import.
Changing selected releases, interfaces or parameters requires an explicit
reimport and new validation. `import_applicability` in the Result is separate
from the import Evidence: `MATCHED` compares the current component selection
with the verified snapshot, `REIMPORT_REQUIRED` indicates different selections,
`UNKNOWN` means that the authored selection cannot be read, and `UNAVAILABLE`
means there is no clean verified import to compare. This comparison is not
composition acceptance or a check of the address map. A corrupted or incomplete previous import or
untracked additions are rejected; inspect and resolve the conflict explicitly
or create a clean run. Setup and views do not repair or accept anything.

Historical IP L2 is a prerequisite, not a system qualification. The UART
`EnableHost=1` variant is recorded as `SCOPE_GAP`: its directed functional
tests exist, but the imported structural closure is the default elaboration.
The scope gap is not waived by composition acceptance. The actual enabled
UART hierarchy is elaborated by Slang, but this is not dedicated variant
qualification. System qualification remains `NOT_RUN`.

### Generation, layout and buffering

Native TLGen is invoked explicitly through `fx soc --run`. It receives a
projection of the accepted HJSON and generates the real OpenTitan socket RTL
and address package. The integration top wires the actual sealed UART, GPIO
and RV Timer releases. Filelist and Graph run separately; the SoC producer
never invokes them. Inspect the run:

```text
RUN/
  design/soc/{soc.hjson,xbar.hjson,imports.json}
  design/rtl/dependencies/{packages/,shared/}
  design/rtl/interfaces/tlul/
    demo_soc.sv
    xbar/{xbar_main.sv,tl_main_pkg.sv}
    flist/{rtl.f,rtl.f.json,slang.log}
    graph/...
  .fx/
    soc/
      tlul/{tlgen.hjson,provenance.json}
      logs/tlgen-<attempt>.log
    rtl/tlul/inputs.f
    evidence/design/soc/generation/evidence.json
```

The crossbar directory contains only synthesizable SystemVerilog. The authored
`xbar.hjson` is the sole address-map authority; no redundant address-map JSON is
produced. The native TLGen projection and generator provenance are technical
metadata in `.fx/soc/tlul/`, not additional authored inputs. One native log
is retained per attempt in `.fx/soc/logs/`, including failed attempts. The
successful generation record seals the actual log and points to the exact
metadata and RTL outputs; `--force` replaces only previously verified outputs
and keeps prior attempt logs.

`.fx/rtl/tlul/inputs.f` is a generic ordered source/include seed, not a
resolved filelist. Slang discovers additional fabric dependencies from the
available pinned libraries; Filelist alone owns `flist/rtl.f`. Its final closure
includes both imported run-local and repository-owned sources. A self-contained
relocated SoC package remains a later milestone. The generation record seals the
accepted input snapshot and generated outputs. Generator source hashes and
Python/HJSON/Mako versions are retained in provenance; the original authored
HJSON is never overwritten. Read-only views show separate technical status,
freshness and integrity.

A workspace with the earlier generator layout is not automatically migrated.
If RTL was already generated with that layout, retain the original workspace
and explicitly create a new run from its authored Config and HJSON files.
Reimport, validate and generate in that run; do not move sealed artifacts by
hand or mark old Evidence as current.

The initial profile supports one clock/reset domain, at least two CSR devices,
32-bit TL-UL and one outstanding transaction per host. The generated top now
has independent per-host adapters and credits. The existing CLI scaffold
still selects one UART host; the authored fixture `tests/fixtures/soc/uart_tlul_multi/`
adds a second UART host with separate external pins and full connectivity.
Both masters resolve the same sealed release without duplicate definitions.
This multi-host extension has native TLGen tests; native structural and
functional verification must still establish its supported scope. Run
`python -m pytest -v -rs --require-eda tests/e2e/soc/processorless/test_soc_tlul_multi.py`
for the direct and buffered dual-UART Cocotb scenarios. A 1:1
native TLGen direct link bypasses decode; it is rejected rather than silently
aliasing unmapped addresses. `pipeline: true` enables the native one-entry
request and response FIFOs. `req_fifo_pass` and `rsp_fifo_pass` independently
select bypass behavior; both must be false when pipeline is disabled. E.g.:

```hjson
{
  name: gpio
  type: device
  endpoint: "gpio0.csr"
  pipeline: true
  req_fifo_pass: true
  rsp_fifo_pass: false
  addr_range: [{base_addr: "0x80000000", size_byte: "0x10"}]
}
```

TLGen's packed downstream depth emission distinguishes a mixed per-device
vector from the default depth-one vector. A native regression checks the
actual generated parameters and exact address masks. Sparse TL-UL connectivity
and arbitrary FIFO depths remain unsupported, as do CDC and CPU integration
in this profile. Native validation of the multi-host top is distinct from
successful TLGen rendering.

### RegIface generation

Use the same lifecycle with `fx config --itf reg_iface` before `fx soc --setup` in a **new** workspace.
The authored fixture `tests/fixtures/soc/uart_reg_iface/` contains the two
HJSON documents for the RegIface variant. Reuse `settings.json` and the
pin-level scenario from `tests/fixtures/soc/uart_tlul/`.

Select the RegIface
fixture for `soc.hjson` and `xbar.hjson`, keep the selected RegIface scope,
and reuse the shared Config and scenario. The three IP releases are imported
using their sealed RegIface wrappers.

`reg_iface_gen` elaborates each host's reachable address windows and connects
only the declared edges. It uses PULP `addr_decode`, `reg_demux`,
`reg_err_slv` and `reg_mux` (only when a device has multiple hosts). Each
host has its own decoder and error target, including in the 1:1 case. An
unmapped or inaccessible address returns `error=1` and `rdata=0xffffffff`.
The address package uses half-open ranges and a 33-bit exclusive endpoint
so the final 32-bit aperture is representable without wraparound.
Device-local addresses are sliced only after exact aperture/alignment checks;
the top explicitly converts the package-specific CSR request/response fields.
The UART adapter grants on RegIface completion (`valid && ready`), then
registers its data/error and asserts native response-valid in the next cycle.
One outstanding transaction is supported per host.

`pipeline: true` inserts the PULP `reg_cut` transaction cut at the selected
host or device boundary. Its request and response storage are tied to the
RegIface completion handshake. Unlike TL-UL, these are not independently
queueable FIFO channels: independent `req_fifo_pass` and `rsp_fifo_pass`
options are rejected, as are CDC and other unsupported modes. The generator
can elaborate sparse multi-host routes, but the public SoC integration
profile supports multiple native request/response hosts, with one or more RegIface CSR devices.
The separate fabric test exercises arbitration, backpressure and reset
with independent master stimuli; it does not replace the UART E2E.

```text
RUN/
  design/soc/{soc.hjson,xbar.hjson,imports.json}
  design/rtl/dependencies/{packages/,shared/}
  design/rtl/interfaces/reg_iface/
    demo_soc.sv
    xbar/{xbar_main.sv,reg_main_pkg.sv}
    flist/rtl.f
  .fx/
    soc/reg_iface/provenance.json
    soc/logs/reg-iface-gen-<attempt>.log
    rtl/reg_iface/inputs.f
    evidence/design/soc/generation/evidence.json
```

The in-process generator has no second backend HJSON or redundant address-map
JSON. Its attempt log describes the actual rendering, not an EDA exit code.
The pinned PULP sources, includes, licenses, manifests and locks are included
in the resolved import snapshot. Filelist remains independent. The subset uses
`register_interface` (`d6e1d4cdaab7870f4faf3f88a1c788eaf5ac129d`) and aligned
`common_cells` v1.31.1 (`53b0b58af2db5bd3c850a7038fae170ed78326bb`). The
original upstream `reg_cut` now works with the native five-argument `FF`
macro. Its earlier compatibility patch is removed. The register-interface
and common-cells header roots are materialized with the fabric. No vendor
fetch is performed by SoC operations. Native RegIface functional and
multi-host transaction results must be recorded before claiming closure
under the new dependency pin.

### AXI4-Lite generation

Select `fx config --itf axi_lite` and run `fx soc --setup` in a new workspace, then copy the two HJSON files
from `tests/fixtures/soc/uart_axi_lite/`. Reuse the common settings and serial
scenario from `uart_tlul`. All three IPs must use sealed AXI-Lite variants matching the active dependency
pin (see the migration note below). The native UART adapter captures one request at grant, retires AW
and W independently, and reports completion only on the accepted B or R
response.

Any non-OKAY response becomes a native error. At the UART native
boundary only, a read DECERR returns `0xffffffff`, matching the common unmapped
read contract of the TL-UL and RegIface demonstrators. Other read responses
retain their data, and the PULP fabric itself retains its native DECERR data
(`0xbadcab1e` at 32 bits). The peripheral wrappers receive their exact local
address bits only after the full-address decode.

`axi_gen` instantiates the pinned PULP `axi_lite_xbar` with native decode,
arbitration and DECERR. The initial profile is single-clock, 32-bit address and
data, one outstanding transaction per direction in the fabric, fully connected.
The SoC top supports multiple native hosts with one outstanding transaction per host;
the independent fabric tests exercise two hosts and two devices. Sparse routes,
TL-UL passthrough flags, CDC and full AXI bursts/IDs are explicitly unsupported.
`pipeline: true` inserts the native PULP spill register on each of AW, W, B,
AR and R at that specific port; other ports are unchanged. No global pipeline
is silently enabled. Address rules use the exclusive 64-bit end bound to
represent a window ending at 2**32 without wrapping.

The AXI vendor subset expands the existing pin
`fccffb5953ec8564218ba05e20adbedec845e014` and the already pinned common_cells
subset, now aligned to v1.31.1. The files are unmodified upstream bytes.
No download is performed by the SoC task. The new spill-register implementation
requires the native `spill_register_flushable`.

```text
 design/rtl/interfaces/axi_lite/
   demo_soc.sv
   xbar/axi_lite_main_pkg.sv
   xbar/xbar_main.sv
   flist/rtl.f
   graph/
   sdc/
 .fx/soc/axi_lite/provenance.json
 .fx/soc/logs/axi-lite-gen-*.log
 .fx/rtl/axi_lite/inputs.f
```

Run the ordinary vertical commands after generation, with the selected workspace:

```bash
export FLEXSOC_WS="$RUN"
fx config --itf axi_lite
fx flist --run
fx graph --run
fx lint --run --tool all
fx lint --validate
fx lint --show --priority P0,P1
fx sdc --run
```

Lint execution PASS is not warning-free RTL. The copied shared dependency
namespace is classified as `common`; package-specific and integration RTL
remain `ip`. SDC may report unresolved output domains (including a constant
UART TX enable); inspect its report instead of inventing timing intent.
Graph retains the full native AST and compact index; measure actual CPU-sized
systems before introducing hierarchy limits or changing downstream consumers.

CDC and RDC are independent downstream screens over the saved Graph. Their
current CLI supports `reg_iface`, `tlul` and `axi_lite`, not AXI Full. A saved
interface selection is not evidence that an analysis has run or that a
particular SoC fabric has been qualified.

### Native system verification

Use the authored pin-level scenario, without a direct CSR master in the TB:

```bash
export FLEXSOC_WS="$RUN"
fx config --itf tlul
fx tb --setup --period-ns 10
fx tb --validate
# In a new workspace: scaffold, then edit the authored scenario.
fx rtest --setup
mv "$RUN/dv/rtl/functional/scenarios/functional.py" "$RUN/dv/rtl/functional/scenarios/host_system.py"
cp "$FIXTURE/dv/rtl/functional/scenarios/host_system.py" "$RUN/dv/rtl/functional/scenarios/host_system.py"
fx rtest --validate
fx rtest --run --test host_system
fx rtest --show
```

The UART starts at reset baud (115200, 8N1, 100 MHz). Writes have no serial
ACK by the released bridge protocol; the test uses physical GPIO outputs and
serial readback. The scenario also checks byte enables, GPIO/timer IRQ, unmapped
address error/no alias, and reset recovery. Buffered and unbuffered TL-UL/RegIface/AXI4-Lite E2E cases
use the same scenario. No testbench response substitutes for the fabric.

```bash
python -m pytest -q -rs tests/unit/design/soc tests/integration/design/soc \
    tests/unit/design/rtl/flist/test_filelist_layout.py tests/integration/design/rtl/graph/test_rtl_filelist_graph_flow.py \
    tests/unit/dv/rtl/functional/test_tb_structure.py tests/integration/dv/rtl/functional/test_rtl_tb_flow.py
python -m pytest -q -rs tests/e2e/soc/processorless -k uart_soc
```

Actual EDA verification requires Slang, native Verilator/Cocotb, Verible Syntax/Lint and the pinned
Python dependencies. Missing tool/parser skips are not a pass. Buffer/CDC
functional closure, complete system reference-model coverage, Trace and L1/L2 qualification
remain open until their native evidence exists. No IP package, Vendor lock or
published source is modified by this flow.

### Vendor dependency integrity

AXI v0.39.1 uses common_cells v1.31.1. The `id_queue` supports `FULL_BW`,
required by the AXI burst splitter, and the library provides the stream
primitives needed by AXI Full. Selected releases must match the installed
Vendor sources byte-for-byte wherever their closure consumes them.

A historical release with a different shared-source fingerprint cannot be
imported as if it were current. Reproduce the matching dependencies or
explicitly regenerate, verify, qualify and save a new release. Never edit a
sealed manifest to waive a mismatch. Existing materialized system snapshots
retain their recorded bytes; a new elaboration alone is not qualification.

### Processorless AXI4 memory profile

The native `axi` profile accepts `external_hosts`, `memories` and `lite_devices`
identifiers in `soc.hjson`, with an empty `instances` list. Each identifier owns
an `.axi` endpoint in the existing `xbar.hjson`. Widths are 32 or 64 bits for
address and data, 1–8 bits for ID and USER, and 1–16 outstanding transactions.

The generator uses the native PULP `axi_xbar`, a sparse connectivity matrix,
and `axi_cut` only at selected pipeline ports. The outgoing device ID includes
the originating host index. No processor or qualified IP is implied.

Each memory window is a power of two, aligned, 4 KiB–16 MiB. The native
`axi_to_detailed_mem` drives a synthesizable single-bank synchronous byte-write
RAM. The RAM contents are not reset. The Lite endpoint uses native
`axi_to_axi_lite` at the same address/data widths, with external flat pins.
This initial endpoint profile accepts INCR traffic; a native demux/error slave
rejects FIXED, WRAP, exclusive and ATOP requests with SLVERR rather than
silently dropping their semantics. Unmapped and inaccessible routes return
DECERR. Legal AXI traffic must respect the 4 KiB burst boundary. No atomics,
exclusive monitor, DDR controller, width converter, cache coherence or CPU is
implemented here. This is not a Linux-ready subsystem. Mixed historical IP
releases and native AXI endpoints are not supported in this profile yet.

Use a fresh workspace from the repository root with the pinned Vendor sources.

```bash
RUN="$HOME/flexsoc-axi-memory"
FIXTURE=tests/fixtures/soc/axi_memory
test ! -e "$RUN"
export FLEXSOC_WS="$RUN"
fx config --init --name demo_soc --kind soc
cp "$FIXTURE/settings.json" "$RUN/.fx/settings.json"
fx config --validate
fx config --itf axi --lang python
fx soc --setup
cp "$FIXTURE/soc.hjson" "$FIXTURE/xbar.hjson" "$RUN/design/soc/"
fx soc --import --library hw/ips
fx soc --validate
fx model --setup
fx model --validate
fx mtest --setup
# Choose the authored test organization and use the completed fixture.
mkdir -p "$RUN/dv/model/scenarios"
cp tests/fixtures/soc/model_tests.py "$RUN/dv/model/demo_soc_model_tests.py"
cp "$FIXTURE/dv/model/scenarios/functional.py" "$RUN/dv/model/scenarios/functional.py"
fx mtest --validate
fx mtest --run
fx mtest --show
fx soc --run
fx flist --run
fx graph --run
fx lint --run --tool all
fx lint --validate
fx sdc --run
fx tb --setup --period-ns 10
fx tb --validate
fx rtest --setup
mv "$RUN/dv/rtl/functional/scenarios/functional.py" "$RUN/dv/rtl/functional/scenarios/axi_memory.py"
cp "$FIXTURE/dv/rtl/functional/scenarios/axi_memory.py" "$RUN/dv/rtl/functional/scenarios/axi_memory.py"
fx rtest --validate
fx rtest --run --test axi_memory
fx rtest --show
```

The Cocotb scenario uses two external `AxiMaster` BFMs (CPU and DMA), a real
RTL crossbar, RTL RAM and RTL Full-to-Lite bridge. Only the external Lite target
is a behavioral responder.

The scenario measures actual handshakes, read IDs
outstanding concurrently, B/R response stalls and stable payloads, and checks
readback, narrow writes, burst splitting, error responses and reset retention.
The four public E2Es exercise 32/64-bit direct/buffered variants. Native
Verilator/Cocotb execution must be verified before claiming functional PASS.

The generated top and `xbar/{axi_main_pkg.sv,xbar_main.sv}` are under
`design/rtl/interfaces/axi/`; ordered inputs and generation provenance remain
under `.fx`. The resolved filelist, Graph, SDC and RTL verification results
use their existing owners and layout. Inspect `dv/rtl/functional/interfaces/axi/`
for the scenario results and waveform. No duplicate address map is generated.

### System reference model and verification scaffolds

The existing Python Model and MTest stages can be started before an RTL
composition is complete. If both authored SoC documents can be interpreted,
setup offers the existing system reference model scaffold. Otherwise it
creates the ordinary native Python scaffold.

This optional context does not
accept the topology or run RTL; an existing model is never replaced by a
later setup. `tasks/design/soc/verification.py` exposes shared composition
context and model input inventory, not an RTL verification executor. Both
Model and RTL DV consume it, so it remains on the SoC side of the boundary.

With complete composition context, the reference model is scaffolded
from the authored composition and topology. The reference model exposes named
local memories and the actual imported peripheral model modules. The authored
scenario owns peripheral instances and their state/reset adapters. It does not
simulate the interconnect, bus timing, arbitration, or cache behavior. Memory
model contents start deterministically at zero; this is not an RTL RAM power-up
guarantee. Tests initialize relevant locations before checking them.

The initial
fixtures verify memory contents, byte enables, bounds and retention, and exercise
released UART, GPIO and RV Timer functional models directly. A unified MMIO
adapter and CPU/JTAG behavior are not implemented in this slice. An authored
Python model may implement a simple transaction-level address decoder,
master stimulus and device read/write behavior, reusing the existing local
memory and imported model helpers if useful. No Python bus API or additional
simulation framework is imposed by FlexSoC.

Model tests run through the existing native Python runner without HDL simulation.
Cocotb master/slave BFMs belong to RTL tests and drive actual DUT pins. The RTL
scenario scaffold lists configured endpoints, clocks and address windows and
includes commented driver examples where applicable.

Setup preserves authored
files; unfinished scenarios must be edited before they can pass. In E2E tests,
copying a fixture over the generated scaffold represents the authoring step.
Composition and imported model bytes are tracked by the existing Evidence
mechanism. Model success is not interconnect or system qualification.

### Ibex development profile

See [Ibex integration](#ibex-integration) and the [bare-metal tutorial](../tutorials/05_processor_soc.md). The CPU profile supports TL-UL, RegIface and AXI4-Lite ROM/RAM, independent native instruction/data endpoints and an external UART peer. The three fabrics share static host adapters selected by native protocol and common storage; AXI4-Lite reuses the native PULP register bridge.

A single `soc.sv.j2` emits the top with protocol-specific fabric integration. AXI4 Full remains external BFM-only until CVA6. Native E2E acceptance is required before claiming CPU boot or system qualification.

#### Fabric generation ownership

`FabricGenerator` binds the accepted topology and authored settings to the
selected RegIface, TL-UL or AXI generator. It produces fabric sources in the
caller's staging directory and records the actual generator log and source
fingerprints. Native TLGen uses the shared ProcessRunner; in-process template
rendering does not pretend to be a native tool result. SocTask retains acceptance,
input snapshot verification, publication and rollback. Existing topology and
protocol restrictions are unchanged.

<a name="public-options-and-implementation-boundaries"></a>

## 🏗️ Public options and implementation boundaries

Use exactly one action: `--setup`, `--import`, `--validate`, `--run`,
`--summary` (default), or `--show`. Setup preserves authored edits. Import
verifies releases using `--library PATH`; validation accepts the authored
composition against the verified import; run generates the selected fabric.
`--itf tlul|reg_iface|axi_lite|axi` selects the fabric profile; `--ws PATH`
selects the workspace. `--project-root PATH` selects the shared source root
for import or run. `--force` permits replacing verified generator-owned RTL
with run, not arbitrary authored sources. `--ip INSTANCE=IP/VERSION` can be
repeated during setup for the optional UART demonstration, with `--host`
selecting its host instance; do not use these for AXI Full. Output supports
`--json`, `--isolated`, `--all`, `--rich`, `--plain`, `--log` and `--help`.

The owning `SocTask`, `SocRequest`, `SocResult` live in
`src/flexsoc/tasks/design/soc/soc.py`. Composition parsing, topology,
release resolution and native fabric generation are separate responsibilities
in the same package; firmware and verification helpers serve the selected
profile. Import, validation and generation are separate Evidence operations.
No system-level qualification policy, asynchronous fabric crossings or AXI
Full CPU attachment is implied by successful generation.


## 🎓 From bare-metal to a Linux-capable system

A processor-based architecture can grow from a focused bare-metal boot profile toward a Linux-capable system. Additional system responsibilities include the CPU architecture and privilege/MMU configuration, memory and interrupt topology, boot firmware, device description and software-visible peripheral behavior.

The executable CPU example described here is the Ibex bare-metal profile. The architectural requirements of a Linux-capable system are a separate integration and verification scope; do not interpret a passing bare-metal boot as evidence of Linux execution.

<a name="ibex-integration"></a>

## 🧩 Ibex integration

### Ownership and profile

The SoC owns composition, topology, adapter binding and generated RTL. Ibex is
an ordinary component with two native `req_rsp` master endpoints. Instruction
is read-only and carries the instruction-fetch attribute. Data supports byte
enables and writes.

Each adapter accepts one outstanding request; the core may
present another request while waiting for a grant. No CPU-specific logic is
inside a fabric generator. TLGen and the PULP/OpenTitan RTL are unmodified.

The system uses single-clock TL-UL, RegIface or AXI4-Lite with a ROM, RAM,
UART host, GPIO and RV Timer. The CPU pin is `743aa1ac58a274d569e91814fc1b53e54ff804dd`.
`vendor/lowrisc_ibex.sources.json` identifies the selected original upstream
files, licenses, include directories and SHA-256 fingerprints. Vendor
acquisition is explicit. SoC import verifies these files before materializing
the closure. CPU qualification is a scope gap, not an IP L2 claim.

The candidate's OpenTitan cache RAM types differ from FlexSoC's existing pin.
The authored `hw/soc/rtl/ibex.sv` wrapper instantiates upstream `ibex_core` and
`ibex_register_file_ff` directly: RV32IMC, fast multiplier, no cache, CHERIoT,
secure mode or ECC. This avoids changing shared primitives or renaming packages.
The reusable library lives under `hw/ips/prim/`. `storage/fx_prim_ram.sv` and
`storage/fx_prim_rom.sv`
own synchronous storage. RAM supports byte write enables and retains contents
on reset; both primitives hold the read output while disabled. ROM uses an
elaboration-time packed image with explicit initialized-word count or
explicit initialization file. `soc/memory/soc_memory.sv`
composes either primitive with response timing, without a second storage array.
ROM is immutable; its protocol adapters reject writes.
`soc_tlul_memory.sv` uses native `tlul_adapter_sram`; `soc_reg_memory.sv`
serves RegIface directly and AXI4-Lite through native PULP `axi_lite_to_reg`.
The AXI4 Full profile uses the same storage with its existing detailed memory bridge.

### Firmware and verification

Static `sw/startup.S` and rendered `linker.ld.j2` and `soc.h.j2` form a BSP
from the same topology. The fixture explicitly compiles real C using an RV32 compiler
and the selected GPIO, timer and UART packages' register headers. The reset entry is ROM+0x80,
following 32 uncompressed four-byte trap-vector jumps at a 256-byte-aligned
base.

Startup initializes stack, data and BSS before calling `main`. ELF load
segments generate the ROM word image; no simulator working-directory path is
needed. SoC validation records the image as an input; changing it invalidates
composition Evidence. Compilation is not a hidden SoC or RTest action.

The C fixture tests initialization, stack, arithmetic, RAM patterns, access
sizes, byte lanes, GPIO MMIO, timer configuration and IRQ delivery, machine
trap return, ECALL, unmapped load and rejected ROM store.

Cocotb independently
observes timer IRQ and GPIO and reads the CPU signature in RAM via the UART
master. It checks RAM boundaries, byte lanes and reset/restart. Native E2Es
run the actual `fx` lifecycle including lint, for all three fabrics in both
direct and buffered configurations.
See [the tutorial](../tutorials/05_processor_soc.md).

### Current limitations

The user reported a complete native TL-UL direct PASS at the reset UART rate:
1128 checks, zero failures, RTest Evidence CLEAN and integrity VERIFIED,
825.36 s end-to-end. Native acceptance of the other five profiles and the
accelerated serial fixture remains open. AXI4 Full stays external BFM-only until CVA6.

The UART is a
serial master peer, not a CPU-controlled console in this fixture. Functional
reusable device drivers, UART TX/RX applications, optional RVFI tracing, Graph
profiling and system qualification are subsequent work.
No formal or system qualification is inferred from import or compilation.

### Template ownership

The common `templates/design/soc/soc.sv.j2` owns module ports and component
instances. Each fabric provides `interconnect/<protocol>/fabric.sv.j2` for
its wiring. TLGen supplies the native crossbar and package; the other fabrics
render their own PULP-based integration. Host adapters and common storage
are static RTL in `hw/ips/prim/soc/adapters/` and `hw/ips/prim/soc/memory/`.

The invariant
Ibex wrapper is imported with its source fingerprint from `hw/soc/rtl/ibex.sv`.
The static RTL shares the verified source closure, not the generated crossbar
directory. BSP resources live in `templates/design/soc/sw/`; the explicit
build writes into `sw/build/`. Use a fresh workspace for this layout.

### Primitive modernization and native acceptance

RAM/ROM use `DataWidth`, `Depth`, `InitFile` and derived `AddrWidth`.
RAM takes byte enables; ROM takes read enable, `ImageWords` and packed `Image`.
Word zero is the least-significant word; unused ROM words read zero. The
packed representation replaces indexed unpacked assignment patterns that
failed in Verilator 5.050. No runtime ROM path or compatibility alias is used.

All elementary FlexSoC primitives are namespaced `fx_prim_` and organized by
function under `hw/ips/prim/`; see [library contracts](../../hw/ips/prim/README.md).
The four sealed peripheral releases do not depend on the local primitive
subtree. The user reported native 32/64-bit storage PASS (2 cases), the
primitive suite PASS (12 cases) and Verible syntax PASS. Physical CDC and
qualification remain separate obligations.

The user verified all 29 pinned Ibex file fingerprints. The ROM packed-image
change resolved the blocking elaboration issue in the direct profile; all
four lint tools completed on that E2E. Review residual P0 findings (Slang 1,
Verilator 7) separately: successful analysis is not clean signoff. SDC was
PARTIAL and Graph reported 42 unresolved events.

### Serial regression timing

The Ibex fixture now connects the original UART CSR device endpoint, in
addition to its native host endpoint. The CPU programs its existing NCO
register before signaling boot completion. Both CPU firmware and the
pin-level scenario consume the same authored timing configuration. Default
NCO=8192 selects 781250 baud at 100 MHz; NCO=1208 selects the nominal 115200
baud reference.

This does not change peripheral sources, Vendor pins,
physical UART framing, native simulator or the original qualification scope.
The complete `ibex_boot` scenario retains all previous checks; `ibex_smoke`
is an optional fast diagnostic, not an acceptance replacement. The current
fabric connectivity is unchanged in policy: all masters can reach the UART
CSR, but only the CPU configures it in the authored scenario. See the tutorial
for explicit build and run steps.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why does qualifying every IP not qualify the assembled SoC?
2. Which artifacts own the address map, the register semantics and generated wiring?
3. What does a processorless AXI master test demonstrate that a CPU boot test does not?
4. How would you prove the firmware addresses the actual imported peripheral map?

[↑ Return to the chapter index](readme.md)
