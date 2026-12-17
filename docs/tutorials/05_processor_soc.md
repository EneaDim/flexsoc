<a name="05--processor-based-soc-ibex-and-bare-metal-firmware"></a>

# 🖥️ 05 — Processor-based SoC: Ibex and bare-metal firmware

[📚 Documentation](../readme.md) · [🎓 Tutorials](readme.md) · [📖 Engineering reference](../reference/readme.md)

*RISC-V · Bare-metal firmware · Hardware/software integration*

## 🎯 Laboratory overview

| Learning profile | Details |
| --- | --- |
| Difficulty | Advanced |
| Engineering focus | Ibex RV32 boot profile with actual firmware, BSP, imported peripheral drivers and native RTL simulation. |
| Preparation | [Installation](../01_installation.md) · [Workspace and Config](../03_workspace.md) |
| Evidence to retain | Authored inputs, native observations, reports and scoped decisions where applicable. |

**🎓 Learning objectives**

- Explain the reset vector, address map and linker/startup agreement.
- Follow an ELF through ROM publication to actual CPU RTL execution.
- Interpret timer interrupts, exception checks and external peripheral observations within the selected boot scope.

> [!IMPORTANT]
> Use a fresh workspace and follow the selected variant only. Keep the fixture read-only and stop on unexpected results. The lab describes an engineering exercise, not a guarantee of qualification.

> [!TIP]
> The command blocks are written for an activated Bash environment. In Docker, follow [Installation](../01_installation.md) to synchronize and activate the container-specific environment first; omit native `source .venv/bin/activate` lines if that environment is already active. For GUI actions in a headless container, use the generated report or waveform on the host. Do not treat a viewer launch failure as a passing or failing technical check.

## 🧭 Laboratory checkpoints

| Boundary | Review before continuing |
| --- | --- |
| **Acquire and configure** | Pinned CPU source, imported IP and accepted topology. |
| **Build and generate** | ELF/map, ROM words, generated system and RTL closure. |
| **Execute firmware** | Observed boot, traps, IRQs and external transaction checks. |
| **Inspect and profile** | Native lint, timing/budget and workload diagnostics; record unresolved limits. |

## 🗂️ In this laboratory

- [System architecture and contract](#system-architecture-and-contract)
- [Acquire the pinned CPU and configure a new workspace](#acquire-the-pinned-cpu-and-configure-a-new-workspace)
- [Build actual firmware and generate the SoC](#build-actual-firmware-and-generate-the-soc)
- [Optional application scaffold](#optional-application-scaffold)
- [Execute firmware on the RTL](#execute-firmware-on-the-rtl)
- [Native lint diagnostics](#native-lint-diagnostics)
- [Observe a long native run](#observe-a-long-native-run)
- [Serial timing and regression scope](#serial-timing-and-regression-scope)
- [Workload profiling (native execution)](#workload-profiling-native-execution)

Use the same authored fixture as the E2E. Requires the installed FlexSoC CLI, pinned
Slang, Verilator, Cocotb and an RV32 GNU or LLVM bare-metal compiler, plus
sealed UART, GPIO and RV Timer 1.0.0 releases in `hw/ips`.

<a name="system-architecture-and-contract"></a>

## 🏗️ System architecture and contract

```mermaid
flowchart LR
    C[Ibex RV32 core] --> I[Instruction endpoint]
    C --> D[Data endpoint]
    I --> X[Generated fabric]
    D --> X
    X --> ROM[Boot ROM]
    X --> RAM[Signature RAM]
    X --> GPIO[GPIO]
    X --> TIMER[RV Timer]
    TIMER --> C
    X --> UART[UART CSR]
    UART --> X
    UART <--> PEER[External serial peer]
```

Define the reset vector, ROM/RAM ranges, CPU instruction/data initiators,
peripheral windows, interrupt routing and software startup contract before
building firmware. The authored composition and topology own address and
endpoint intent; the imported releases own register semantics. Inspect
`tests/fixtures/soc/ibex_boot/soc.hjson`, `xbar.hjson`, `profile.py` and the
linker/startup inputs. A program executing on actual RTL is stronger evidence
than a software-only calculation, but it does not certify every instruction,
interrupt or bus behavior. UART host-mode and CPU configurations carry their
own integration scope gaps.

<a name="acquire-the-pinned-cpu-and-configure-a-new-workspace"></a>

## ⚙️ Acquire the pinned CPU and configure a new workspace

Start from the repository root in one Bash shell. Stop on unexpected failures.
Use `fx doctor --show` to inspect installed prerequisites; vendor acquisition
is an explicit operation. Keep the fixture and imported release library read-only.
The firmware compiler is a real external dependency, not an RTL test substitute.

If the Vendor target contains the earlier revision, inspect its Git status and
remove the old target only after confirming it contains no user changes.
`fx vendor --fetch` intentionally refuses an existing destination; there is
no `--force` option. Keep the `.vendor.hjson`, `.lock.hjson` and `.sources.json`
files, remove only `vendor/lowrisc_ibex/`, and fetch again. Do not mix revisions.



```bash
source .venv/bin/activate
fx doctor --show
test -f vendor/lowrisc_ibex/rtl/ibex_core.sv || fx vendor --fetch lowrisc_ibex
ROOT=$PWD
FIXTURE=$ROOT/tests/fixtures/soc/ibex_boot
mkdir -p workspace
LAB=$(mktemp -d "$PWD/workspace/ibex.XXXXXX")
RUN="$LAB/run"
fx config --init --name demo_soc --kind soc --ws "$RUN"
cd "$RUN"
cp "$FIXTURE/settings.json" "$RUN/.fx/settings.json"
fx config --validate
ITF=tlul
fx config --itf "$ITF"
fx soc --setup --itf "$ITF" --ip uart0=uart/1.0.0 \
    --ip gpio0=gpio/1.0.0 --ip timer0=rv_timer/1.0.0 --host uart0
cp "$FIXTURE/soc.hjson" "$FIXTURE/xbar.hjson" "$RUN/design/soc/"
fx soc --import --library "$ROOT/hw/ips"
fx soc --show
```

Review the imported instance scope and source closure before building ROM.
Do not confuse a verified package import with qualification of the instantiated CPU/system.

<a name="build-actual-firmware-and-generate-the-soc"></a>

## 🖥️ Build actual firmware and generate the SoC

> **🔎 Engineering checkpoint.** Inspect the linker map and ROM input before running the SoC generator. The firmware and the hardware address map must agree.

This tutorial uses the firmware's externally observed checks on the actual CPU RTL as its verification workload. It does not claim an independent instruction-set Model or an IP-style L1 qualification. The processorless tutorial contains the separate system Model and Model Tests workflow.

The explicit build renders the BSP from the authored address map, uses the
imported GPIO, timer and UART register definitions, and compiles the actual
CSR-generated C driver sources from the selected packages. The fixture uses
`imports.json` to select and verify the recorded driver `.c`, matching `.h`
and register header. It does not regenerate them, copy them into another
library, or use a separate MMIO implementation. It writes generated BSP files
in `sw/bsp/` and an ELF and linker map in `sw/build/`, then publishes ROM words.
The ROM image must exist before SoC validation.

```bash
python "$FIXTURE/build.py" --ws "$RUN"
fx soc --validate
fx soc --run
fx flist --run
fx flist --validate
fx graph --run
fx graph --validate
fx graph --show
fx lint --run --tool all
fx lint --validate
fx sdc --run
fx sdc --show
```

Inspect the actual Graph and timing intent. Run independent system screens:

```bash
fx sdc --validate
SDC="design/rtl/interfaces/$ITF/sdc/demo_soc.sdc"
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

 Diagnose technical failures; a complete structural report is not
physical signoff. The firmware scenario below is a separate verification
objective, not a way to override a structural failure.

<a name="optional-application-scaffold"></a>

## 💻 Optional application scaffold

The existing fixture build above compiles the authored regression C source.
It is not a mandatory application framework or a new `fx` stage. For a user
application, an optional starter layout is:

```text
RUN/
  design/rtl/dependencies/packages/<ip>/<version>/design/rtl/csr/sw/
  sw/
    bsp/       # startup.S, linker.ld, soc.h
    apps/
      demo/    # user-authored main.c and additional sources
    build/     # user-selected compiler outputs
```

After selecting a SoC, explicitly render the starter with the existing
FlexSoC template engine (the operation preserves existing files):

```bash
python - "$RUN" <<'PYAPP'
from pathlib import Path
import sys
from flexsoc.templates.engine import templates

path = Path(sys.argv[1]) / "sw/apps/demo/main.c"
templates.write("design/soc/sw/app/main.c.j2", path, app_name="demo")
print(path)
PYAPP
```

The starter includes `soc.h` and an empty `main`; edit it freely. Add the
headers and link the `.c` files from the actual imported packages you use.
For example, current `fx csr --sw` generates `gpio.h`, `gpio.c`, and
`gpio_regs.h`. A historical release may instead contain `gpio_mmio.h` and
`gpio_mmio.c`. Use the actual imported header/source pair, not both. The
following example assumes the current generated driver:

```c
#include "soc.h"
#include "gpio.h"  /* Use the actual imported driver header. */
#include "gpio_regs.h"

int main(void)
{
    gpio_device_t gpio;
    gpio_init(&gpio, SOC_GPIO0_BASE);
    gpio_write32(&gpio, GPIO_DIRECT_REG_OFFSET,
                 (5u << GPIO_DIRECT_GPIO_O_OFFSET) |
                 (GPIO_DIRECT_GPIO_OE_MASK << GPIO_DIRECT_GPIO_OE_OFFSET));
    return 0;
}
```

Compile your application with the generated BSP and selected driver C files
using your own build system. The existing Ibex BSP reserves the regression
signature area and supplies a default trap handler; these are not a general
SDK or an OS. Publish the resulting ROM words as the explicit SoC input;
`elf_rom_words` in the tutorial build is an example of ELF extraction. Do not
use `build.py` as a general application build tool: it builds the regression
fixture and configures its serial timing. App scaffolding is never performed
implicitly by `fx soc --import`, `--validate` or `--run`.

<a name="execute-firmware-on-the-rtl"></a>

## 🏗️ Execute firmware on the RTL

> **🔎 Engineering checkpoint.** Record actual external observations and check counts. The optional smoke test is a diagnostic, not a substitute for the full boot workload.

```bash
fx tb --setup --period-ns 10
fx tb --validate
fx rtest --setup
SCENARIOS=dv/rtl/functional/scenarios
rm "$RUN/$SCENARIOS/functional.py"
cp "$FIXTURE/$SCENARIOS/"{ibex_boot.py,ibex_smoke.py,_uart_timing.py} \
  "$RUN/$SCENARIOS/"
cp "$ROOT/tests/fixtures/soc/uart_tlul/$SCENARIOS/host_system.py" \
  "$RUN/$SCENARIOS/_uart_peer.py"
fx rtest --validate
# Optional quick diagnostic; it is not a substitute for ibex_boot.
# fx rtest --run --test ibex_smoke
fx rtest --run --test ibex_boot --coverage
fx rtest --show --test ibex_boot
fx rtest --report --test ibex_boot
fx rtest --view --test ibex_boot
fx coverage --run
fx coverage --summary
fx evidence --summary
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

Inspect `sw/build/boot.elf`, `boot.map`, `design/soc/rom.hex`, generated
RTL and `dv/rtl/functional/interfaces/tlul/results/ibex_boot/run.json` under
`RUN`. Require actual PASS, nonzero checks and no failed checks. CPU execution
is independently observed via timer IRQ, GPIO and UART master RAM reads.
The firmware tests timer interrupt handling, ECALL, unmapped loads and ROM
store faults in addition to boot, compute and memory. Native results
and waveforms are owned by RTest. The E2E selects the same authored fixture
for TL-UL, RegIface and AXI4-Lite, each direct and buffered:

```bash
cd "$ROOT"
python -m pytest -s -v -rs --require-eda tests/e2e/soc/processor/test_soc_ibex_boot.py
python -m pytest -v -rs --require-eda tests/e2e/soc/processorless/test_soc_tlul_multi.py
```

This is a development boot profile, not a qualified CPU or SoC. Require
native PASS on each fabric and inspect actual check counts. The firmware
links the imported CSR drivers; the external peer observes actual serial
transactions. CPU UART console operation in peripheral mode and instruction
tracing are different verification objectives.

<a name="native-lint-diagnostics"></a>

## 🔬 Native lint diagnostics

Inspect the original tool output, not only aggregate counts:

```bash
fx lint --show --priority P0
cat "$RUN/dv/rtl/lint/tlul/verilator/tool.log"
```

Do not skip the failed tool or waive errors to reach RTest. The RAM/ROM
and adapter sources are imported from `hw/ips/prim/`; use a new workspace
after changing the source library.

<a name="observe-a-long-native-run"></a>

## 🖥️ Observe a long native run

Run one configuration first (`test_ibex_boot[tlul-False]`) with pytest `-s`.
Every public CLI invocation and firmware compilation reports its elapsed time.
RTest writes the native simulator transcript while Make is running, including
Cocotb's boot/IRQ/GPIO and individual UART operation messages. The test prints
the exact output directory; in a second shell use `tail -F` on its `sim.log`.
`control.jsonl` remains the incremental record of actual simulation operations
and simulation time, independent of the textual messages.

<a name="serial-timing-and-regression-scope"></a>

## 📊 Serial timing and regression scope

The native regression requires at least 1128 actual checks and zero failed
checks. Measure simulated time and wall-clock duration on the selected run;
these depend on the serial timing, host and toolchain.
The current profile connects the existing UART configuration CSR at
`0x80002000` (32 bytes). Firmware writes and reads back its NCO field on each
boot using the imported `uart_regs.h`. The serial peer still drives RX and
samples TX; it never forces RTL state. Host mode retains exclusive ownership
of the UART data FIFOs. The current crossbar connectivity exposes the CSR to
all hosts; only CPU software configures it in this fixture. There is no
new access-control policy or new UART qualification claim.

`tests/fixtures/soc/ibex_boot/dv/rtl/functional/scenarios/_uart_timing.py`
is the single authored test timing input used both by the native firmware
build and the physical UART peer. The default NCO=8192 yields 128 cycles
per bit (781250 baud at 100 MHz). To use the original nominal 115200 baud,
set NCO=1208 in that file **before** building and setting up a fresh run.
Do not change only the scenario's copy after compiling the ROM.
The faster rate reduces nominal serial bit time by a factor of 868/128;
actual wall-clock improvement must be measured in WSL. Processorless UART
scenarios keep their original default timing.

`ibex_smoke` observes the IRQ, GPIO and one actual serial RAM-signature
read. `ibex_boot` remains the mandatory complete regression, including
reset, traps, memory bounds, GPIO and timer readback, and all original
serial checks (at least 1128). The automated E2E disables waveform capture for runtime efficiency; the
manual lab keeps it for debug. Functional checks and native timeouts remain
active in both. Require current native results against the selected firmware
and release inputs; do not reuse historical results.

<a name="workload-profiling-native-execution"></a>

## 📊 Workload profiling (native execution)

> **🔎 Engineering checkpoint.** Separate observed wall time and simulated cycles from any claim about processor or system qualification.

The full `ibex_boot` scenario also reads the firmware's cycle and retired
instruction deltas from its actual RAM via the serial master. The signature
keeps the original eight words; its authored object adds two words at offsets
32 and 36. The BSP linker keeps the authored `.signature` section and reserves
at least 32 bytes for default-trap diagnostics; no extra driver or build stage
is needed.

The C workload is measured from entry to `main` through the final
GPIO readback, including the timer interrupt and expected exceptions, but not
startup, final signature publication, idle or serial traffic. Counter reads
add a small boundary overhead. Unsigned 32-bit deltas are appropriate for the
bounded regression, not arbitrary long-running workloads.

The existing RTest `check_measurement` records `ibex.workload_cycles` and
`ibex.workload_retired` in `control.jsonl` and checks positive counts and the
single-issue bound. CPI and IPC are printed to the existing `sim.log`; use
`grep 'C workload:' "$OUT/sim.log"` where `OUT` is the scenario results
folder. Use the existing functional report to view the measurements. Compare
only equivalent workloads/compiler settings. These are CPU workload metrics,
not per-bus latency, instruction trace or whole-system wall-clock throughput.

Instruction tracing is a separate task: the selected upstream tracer uses
RVFI, which requires explicit, consistently propagated compile definitions
and sealed trace artifacts. The current Filelist producer accepts source and
include paths but not global defines. Do not equate fetch addresses or static
ELF disassembly with retired instruction tracing. Do not enable RVFI secretly
in the synthesis design or bypass Filelist/Graph to compile it.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. What can a valid ELF fail to establish about the hardware address map?
2. Why is an observed timer interrupt stronger evidence than a software-only calculation?
3. What additional evidence would a Linux-capable CPU/system require beyond this bare-metal exercise?

[↑ Return to the tutorial index](readme.md)
