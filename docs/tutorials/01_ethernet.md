<a name="01--ethernet-mac-from-packet-contract-to-verified-multi-clock-ip"></a>

# 🌐 01 — Ethernet MAC: from packet contract to verified multi-clock IP

[📚 Documentation](../readme.md) · [🎓 Tutorials](readme.md) · [📖 Engineering reference](../reference/readme.md)

*Digital networking · Multi-clock RTL · L1/L2*

## 🎯 Laboratory overview

| Learning profile | Details |
| --- | --- |
| Difficulty | Intermediate / advanced |
| Engineering focus | Packet contract, CRC, register access and asynchronous-domain verification. |
| Preparation | [Installation](../01_installation.md) · [Workspace and Config](../03_workspace.md) |
| Evidence to retain | Authored inputs, native observations, reports and scoped decisions where applicable. |

**🎓 Learning objectives**

- Explain the independent TX/RX model and the packet stream contract.
- Identify the CSR and PHY clock/reset domains and review crossings.
- Relate observed RTL scenarios and CSR proofs to a scoped L2 decision.

> [!IMPORTANT]
> Use a fresh workspace and follow the selected variant only. Keep the fixture read-only and stop on unexpected results. The lab describes an engineering exercise, not a guarantee of qualification.

> [!TIP]
> The command blocks are written for an activated Bash environment. In Docker, follow [Installation](../01_installation.md) to synchronize and activate the container-specific environment first; omit native `source .venv/bin/activate` lines if that environment is already active. For GUI actions in a headless container, use the generated report or waveform on the host. Do not treat a viewer launch failure as a passing or failing technical check.

## 🧭 Laboratory checkpoints

| Boundary | Review before continuing |
| --- | --- |
| **1–4 · Functional contract** | Accepted Spec, Model Tests, Trace and L1 decision; record the selected scope. |
| **5–6 · Hardware structure** | CSR/RTL, Filelist, Graph, SDC and structural review; explain clock relationships. |
| **7–8 · Verification** | Observed scenario checks, coverage, CSR proof and L2 decision. |
| **9–11 · Handover** | Save and restore the qualified scope, inspect Evidence and run the prescribed regression. |

**Project:** `ethernet/1.0.0`. **Goal:** develop and review a digital
10/100/1000 Mb/s MAC with a software-visible CSR bank and separate packet
streams. Aim for scoped L1 and L2 release; do not assume either is achieved.
Use the [authored fixture](../../tests/fixtures/ethernet/README.md), not a
prebuilt release. The specification remains an engineering draft, not customer
approval or IEEE compliance. The PHY analog interface, MDIO, autonegotiation,
DMA, packet FIFO integration, half-duplex and physical signoff are outside scope.

<a name="contents"></a>

## 🧭 Contents

1. [Environment and Config](#1-environment-and-config)
2. [Establish the specification and allocations](#2-establish-the-specification-and-allocations)
3. [Implement an independent functional model and its tests](#3-implement-an-independent-functional-model-and-its-tests)
4. [Trace, qualify and checkpoint L1](#4-trace-qualify-and-checkpoint-l1)
5. [Design the register contract and RTL microarchitecture](#5-design-the-register-contract-and-rtl-microarchitecture)
6. [Elaborate, constrain and inspect every selected interface](#6-elaborate-constrain-and-inspect-every-selected-interface)
7. [Build the verification boundary and run authored scenarios](#7-build-the-verification-boundary-and-run-authored-scenarios)
8. [Formal verification and L2 decision](#8-formal-verification-and-l2-decision)
9. [Publish a private release and prove it is reusable](#9-publish-a-private-release-and-prove-it-is-reusable)
10. [Engineering handover](#10-engineering-handover)
11. [Automated regression after manual review](#11-automated-regression-after-manual-review)

<a name="design-architecture-and-scope"></a>

## 🏗️ Design architecture and scope

```mermaid
flowchart LR
    CPU[CSR transport] --> CSR[CSR domain]
    CSR <--> M[Configuration mailbox and event crossings]
    M <--> TX[TX datapath]
    M <--> RX[RX datapath]
    IN[Packet byte stream] --> TX --> PHY[Digital PHY boundary]
    PHY --> RX --> OUT[Received byte stream]
```

<a name="1-environment-and-config"></a>

## ⚙️ 1. Environment and Config

Start at the repository root in an activated Bash shell. Check the toolchain:

```bash
source .venv/bin/activate
fx doctor --show
```

**Init → Validate → Show — Config**

```bash
fx config --init --name ethernet --version 1.0.0 --ws workspace/ethernet_fx
cd workspace/ethernet_fx
fx config --validate
fx config --show
```

Choose a fresh workspace if that directory already exists. The current directory
selects the workspace; no environment variable is required. Inspect
`.fx/settings.json` for the project identity. Clock periods, resets and RTL
ports are introduced only in section 5. This tutorial starts with TL-UL;
an aggregate qualification is an optional extension, not a physical interface.
Use Vim for manual edits and stop on any unexpected status.

<a name="2-establish-the-specification-and-allocations"></a>

## 🌐 2. Establish the specification and allocations

**Setup → Edit → Validate → Show — Spec**

```bash
fx spec --setup
cp -a ../../tests/fixtures/ethernet/spec/. spec/
fx spec --validate
fx spec --show
```

Read CDS, TDS, requirements and testplan in that order. Draw a block diagram,
identify interfaces and exceptions, select numerical representation and define
observable acceptance criteria. A Testplan item allocates a requirement to a
model or RTL case or an existing L2 gate; it is not an observed result.

Select
one requirement from this tutorial and follow it into a test source.
Do not confuse an implementation detail with a measurable requirement. See
[Specification tutorial](../reference/02_specification.md#specification).

<a name="3-implement-an-independent-functional-model-and-its-tests"></a>

## 🧠 3. Implement an independent functional model and its tests

**Setup → Edit → Validate → Show — Model**

```bash
fx model --setup --lang python
cp -a ../../tests/fixtures/ethernet/design/model/. design/model/
fx model --validate
fx model --show
```

**Setup → Edit → Validate → Run → Show — Model Tests**

```bash
fx mtest --setup --lang python
cp -a ../../tests/fixtures/ethernet/dv/model/. dv/model/
fx mtest --validate
fx mtest --run
fx mtest --show
fx mtest --report
fx mtest --view
```

The Model defines logical state transitions or numerical transformations;
verify it using independent known-answer vectors, boundary conditions and
stateful sequences. Keep algorithm controls separate from CSR encodings and
RTL timing. The model may specify sample-count semantics where required, but
it is not a bus transaction model. The Python Model runner must produce the
intended case outcomes. Inspect `dv/model/results/` and the recorded result.

The report is saved as `dv/model/reports/index.html`. `--report` generates
it without opening a browser; `--view` generates it and requests browser
opening. Neither reruns the Model Tests. If no browser is available, open
the reported HTML path manually. Use `--view` alone when you want both steps.
The [Model tutorial](../reference/03_model_and_model_tests.md#reference-model)
explains how to construct and test a numerical oracle.

Read the [TDS](../../tests/fixtures/ethernet/spec/tds.md), requirements and
Testplan before accepting Spec. Trace `REQ-TX-02` through `TP-PKT-gmii_pad_1000`
to the Model padding tests and `gmii_pad_1000` RTL scenario. Trace `REQ-CDC-03`
to the PHY reset scenario and structural obligations. A register-level
requirement is not proved by an algorithmic configuration model.

At the packet level, preamble is seven `55` octets followed by `D5` SFD;
minimum body length with padding is 60 octets before the four-octet FCS.
CRC-32 uses reflected bit order; ASCII `123456789` gives `0xCBF43926`,
transmitted as `26 39 F4 CB`. The Model accepts packet bodies, rather than
inventing MAC addresses or parsing higher layer protocols.

At MII, the low
nibble of each byte is sent first; IFG counts octet-times (two nibble cycles
per octet in MII). The RX stream strips preamble/FCS and reports errors;
there is no RX ready/backpressure signal in the fixture contract. The
external sink must consume at line rate; overflow buffering is a separate
design decision.

Read `ethernet_model.py` and `ethernet_model_tests.py`. The nine named packet
scenarios cover minimum, padded, long, no-pad, bad-FCS, configurable IFG,
MII at both speeds and PHY error. The direct tests additionally cover
known-answer CRC, independent crosschecks, invalid nibbles, counter wrap and
configuration state. Inspect current `fx mtest --show --json`.
The direct pytest check is useful for focused diagnosis but does not publish
FlexSoC Model Evidence:

```bash
PYTHONPATH="../../tests/fixtures/ethernet/design/model${PYTHONPATH:+:$PYTHONPATH}" \
    python -m pytest -q ../../tests/fixtures/ethernet/dv/model/ethernet_model_tests.py
```

<a name="4-trace-qualify-and-checkpoint-l1"></a>

## 🛡️ 4. Trace, qualify and checkpoint L1

> **🔎 Engineering checkpoint.** Record the L1 decision and trace scope. If it is not qualified, diagnose the reported blockers before beginning RTL.

**Run → Show — Trace**

```bash
fx trace --run --level L1
fx trace --show --level L1
fx evidence --summary
```

Trace L1 displays the nine packet-level L1 allocations in this fixture. With
current passing Model Tests, expect `Testplan items: 9` and
`Current model covered: 9 / 9`. RTL allocations remain in the authored
Testplan for later work but do not appear in the L1 view or its denominator.
A Model-only Testplan does not need any RTL test declarations. Inspect global
unmapped or missing required Model cases; a passing Model alone is not L1
qualification.

**Run → Show — Qualification**

```bash
fx qualify --run --level L1 --itf tlul
fx qualify --show --level L1 --itf tlul
```

Require a current `QUALIFIED` result before publishing. Draft specification
approval is still an external product decision.

**Save → Load — Package**

```bash
fx package --save --level L1 --itf tlul --library ../ethernet_fx_l1
fx package --load ../ethernet_fx_l1/ethernet/1.0.0 --ws ../ethernet_fx_restored --level L1 --itf tlul
cd ../ethernet_fx_restored
fx config --show
fx qualify --show --level L1 --itf tlul
fx evidence --summary
```

Require `QUALIFIED` after loading as well. Evidence lists the six discovered
L1 records (`config`, `spec`, `design/model`, `dv/model`,
`dv/model/accepted`, `trace`), all CLEAN for this checkpoint. There is no
missing RTL row: Evidence is an inventory, not a qualification policy.
Choose unused library and restore paths; do not overwrite existing work. If the original workspace was given
another name, adjust the library and restored paths consistently. The L1
package isolates functional engineering inputs and observed results. Keep
L1 and L2 libraries separate, since both use the same name/version path.
**All remaining steps operate on the L1-restored workspace.** See
[Qualification and reuse](../reference/12_trace_qualification_release_and_reporting.md#qualification).

<a name="5-design-the-register-contract-and-rtl-microarchitecture"></a>

## 🏗️ 5. Design the register contract and RTL microarchitecture

The following hardware intent is reviewed in section 5, not at project initialization.
The remaining examples use TL-UL. Set the scope and catalogue interface list
once for the optional multi-interface loops later in the tutorial:

```bash
SCOPE=tlul
INTERFACES=(tlul)
```

For an aggregate L2 release, first qualify and publish L1 for `all` instead
of `tlul` in section 4, then set `SCOPE=all` and
`INTERFACES=(reg_iface tlul axi_lite)` here. Select each physical interface
individually for interface-specific operations.

| Config domain | Input clock | Reset | Period intent |
| --- | --- | --- | --- |
| main | `clk_i` | `rst_ni` active low | 10 ns lab choice; absent in fixture |
| phy_gtx | `phy_gtx_clk_i` | `phy_rst_i` active high | 8 ns |
| phy_rx | `phy_gmii_rx_clk_i` | `phy_rst_i` active high | 8 ns |
| phy_mii_tx | `phy_mii_tx_clk_i` | `phy_rst_i` active high | 40 ns |

The remaining pairs are already explicit in the fixture. The three PHY
periods remain nominal (8/8/40 ns). `--period` is shared by simulation defaults,
SDC generation and SYN's ABC target; a relaxed ASIC experiment is not a
nominal Ethernet qualification.

Do not overwrite the fixture's protocol
periods merely to obtain timing closure. Review actual scenario overrides
and generated SDC before changing any target. Editing only accepted SDC can
change STA constraints, but does not change SYN's current Config-derived ABC
target. Use a separate implementation experiment and report its timing scope.

The configured input clocks have pairwise asynchronous relationships. The
DUT-produced `tx_clk_o`, `rx_clk_o` and `phy_gmii_tx_clk_o` are observed,
not independently driven. MII scenarios select actual speed-specific periods;
2.5 MHz and 25 MHz convey four bits per clock at 10 and 100 Mb/s, while
125 MHz GMII conveys eight bits at 1000 Mb/s. Scenario overrides do not change
the accepted static timing intent or prove every mode physically safe.



**Hardware intent — Edit → Validate → Show.** In this fixture-based lab copy
only the authored hardware configuration now. In a real project declare
clocks and resets with `fx config --clock DOMAIN PORT` and
`fx config --reset DOMAIN PORT low` (or `high`), set periods with
`fx config --period DOMAIN NS`, and declare known pairwise relationships with
`fx config --async DOMAIN DOMAIN` or `fx config --sync DOMAIN DOMAIN`.
The existing JSON remains editable for CSR banks and stream bindings.

```bash
cp ../../tests/fixtures/ethernet/config/settings.json .fx/settings.json
```

Set the unspecified main clock period to the lab target:

```bash
fx config --period main 10
```

Review and accept the current hardware intent:

```bash
fx config --show
fx config --validate
fx qualify --run --level L1 --itf "$SCOPE"
fx qualify --show --level L1 --itf "$SCOPE"
fx config --itf "$SCOPE"
```

10 ns is a lab target, not a measured limit. Preserve the other authored
fixture periods for nominal protocol verification. Config Evidence currently covers
all settings bytes; accepting the hardware settings requires a new L1
attestation for the restored workspace.

Spec/Model/Model Tests do not need
reruns merely because hardware settings were added when their Evidence is
still CLEAN/VERIFIED. If any gate is stale, investigate and repeat only the
necessary stage operations. The sealed L1 checkpoint remains unchanged.

**CSR and RTL — Setup → Edit → Validate → Produce → Show**

```bash
fx csr --setup
cp -a ../../tests/fixtures/ethernet/design/rtl/csr/. design/rtl/csr/
fx csr --validate
fx csr --rtl
fx csr --sw
fx csr --doc
fx csr --export
fx csr --py
fx csr --show
fx rtl --setup
cp -a ../../tests/fixtures/ethernet/design/rtl/core/. design/rtl/core/
fx rtl --validate
fx rtl --show
```

HJSON fixes the software-visible register map and field access; RegGen produces
register RTL and collateral. Inspect offsets, widths, access modes, reset values,
write strobes, status updates and software drivers. The core connects local
register structures to state machines and datapaths; it does not depend on a
specific CSR transport.

Separate combinational next-state, sequential updates,
clock/reset ownership and handshake semantics. Evaluate widths, overflow,
latency, storage and backpressure before accepting the source. Generated tops
bind actual core ports to transport wrappers; never hand-copy generated
register RTL to a second source of truth. See [CSR and RTL tutorial](../reference/04_rtl_design.md#rtl-design).

Inspect `ethernet.hjson` and `ethernet_core.sv` before running CSR generation.
Follow CTRL enable, IFG, STATUS, error counters, sticky W1C interrupt state
and interrupt enable from HJSON to generated reg2hw/hw2reg to core logic.
Inspect `ethernet_tx.sv` (preamble, padding, CRC, IFG, abort),
`ethernet_rx.sv` (frame extraction and error classification),
`ethernet_phy_if.sv` (PHY clock and mode boundary), and the LFSR and I/O helpers.
The CSR top changes with the transport; the byte streams do not.

`TX_ENABLE_PADDING` and `PHY_MII_MODE` are elaboration parameters; inspect
scenario overrides separately from the default structural analysis. A static
report on one parameterization cannot establish all variants. Read Filelist,
Graph and SDC before reviewing Lint, CDC and RDC. A correct mailbox transfers
one coherent configuration and acknowledges it; independently synchronizing
each bit is insufficient. Event transport must preserve bursts and reset epochs.
PHY-only reset clears PHY-domain counters, retains CSR configuration and sticky
interrupt state, and replays pending configuration. Check actual ownership and
reset release guards; do not accept a crossing based on its name or a generic
waiver. Use the [engineering review procedure](../reference/05_structural_verification.md#engineering-review-closure)
for each actual finding and obligation. A native structural FAIL is a blocker.

<a name="6-elaborate-constrain-and-inspect-every-selected-interface"></a>

## 🌐 6. Elaborate, constrain and inspect every selected interface

> **🔎 Engineering checkpoint.** Compare the Graph clock/reset observations with the authored Config. Review generated SDC before acceptance; do not use timing exceptions to hide unexplained crossings.

```bash
itf="${INTERFACES[0]}"
fx config --itf "$itf"
fx rtl --top
fx flist --setup
fx flist --run
fx flist --validate
fx graph --run
fx graph --validate
fx graph --show
```

Review Graph clock/reset candidates and diagnostics before proceeding. If a
primary clock or unambiguous reset association is absent, use
`fx config --discover tlul` (or the selected physical interface), inspect
and complete the authored intent, then validate Config, renew L1 qualification
and refresh affected RTL, Filelist and Graph results. Do not copy inferred
frequencies or assume asynchronous relationships. With a complete reviewed
fixture there is no need to run discovery. SDC leaves unknown pairs timed.

```bash
fx sdc --run
fx sdc --show
# Review the generated SDC; edit with Vim if needed before acceptance.
fx sdc --validate
fx lint --run --tool slang
fx lint --validate
SDC="design/rtl/interfaces/$itf/sdc/ethernet.sdc"
fx cdc --run --itf "$itf" --sdc "$SDC"
fx cdc --validate --itf "$itf"
fx rdc --run --itf "$itf" --sdc "$SDC"
fx rdc --validate --itf "$itf"
```

Inspect actual Slang source closure and hierarchy. Verify configured clocks
against elaborated input ports and reset guards; review generated SDC clock
and I/O assumptions. Lint success does not imply absence of warnings. CDC/RDC
`REVIEW` is not technical PASS or automatic closure. A genuine failure must
be fixed and the affected producers rerun. In the next block set `itf` to one
of the selected interfaces and repeat the inspection for each.

```bash
itf="${INTERFACES[0]}"
fx flist --show --itf "$itf"
fx graph --show --itf "$itf"
fx sdc --show --itf "$itf"
fx lint --show --tool slang --itf "$itf"
fx cdc --show --itf "$itf"
fx rdc --show --itf "$itf"
```

### Inspect pre-scan DFT independently

CDC, RDC and DFT consume the same persisted Slang Graph (`graph.json` and
`ast.json.gz`). The selected SDC is a separate, explicit intent input; none
of these stages regenerates Graph or executes another analysis. Review the
clock/reset roots, crossing endpoints, rule findings, timing-exception audit
and residual obligations before drawing conclusions. A timing exception is
not a CDC/RDC waiver.

```bash
fx dft --run --itf "$itf" --sdc "$SDC"
fx dft --validate --itf "$itf"
fx dft --show --itf "$itf"
fx dft --summary --itf "$itf"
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

For an aggregate release, repeat section 6 for every physical interface in
`INTERFACES`, selecting each via `fx config --itf` before the commands.

Review every eligible finding or obligation using its actual identity and
source trace. Record a justified decision only for a reviewed target; see
[Structural verification](../reference/05_structural_verification.md#engineering-review-closure) for the
review procedure. Do not use a generic acceptance to hide unresolved design
errors. A current closure is required on every selected interface before L2.

<a name="7-build-the-verification-boundary-and-run-authored-scenarios"></a>

## 🔬 7. Build the verification boundary and run authored scenarios

```bash
fx config --itf "${INTERFACES[0]}"
fx tb --setup
fx tb --validate
fx rtest --setup
# Only remove the untouched generic starter in this new lab.
rm dv/rtl/functional/scenarios/functional.py
cp -a ../../tests/fixtures/ethernet/dv/rtl/functional/. dv/rtl/functional/
fx rtest --validate
fx rtest --show --interfaces
fx rtest --list
```

### Inspect the autonomous verification workspace

```bash
FUNCTIONAL="$PWD/dv/rtl/functional"
ls "$FUNCTIONAL/support"
find "$FUNCTIONAL/scenarios" -name '*.py' -print
ls "$FUNCTIONAL/interfaces/$itf/tb/cocotb"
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

For an aggregate release, repeat TB setup and validation for each physical
interface before running the catalogue.

The generated harness is based on the observed Graph, not guessed clock or
port names. Model predictions and accepted scenario inputs are independent
of the generated wrapper. Inspect the profile scenario factory, reset and
configuration sequence, stimulus, expected transactions and timeout.

Logical fields map to real pins and the generated CSR map; accepted transfers
obey the configured handshake. Each scenario must perform real checks, not
just wait for simulation completion.

### Read the testbench and a scenario

Open the generated `<top>_tb.py` under the selected interface's `tb/cocotb/`
folder. It binds clocks, resets, CSR masters and named functional streams.
Each `add_stream` declaration retains a separate passive monitor.

Open `dv/rtl/functional/scenarios/control_rw.py` next. The authored coroutine
receives `Testbench` directly. Its register map is the module produced by
`fx csr --py`, loaded by the runner before simulation:

```python
from support import Testbench


async def sequence(tb: Testbench) -> None:
    CSR = tb.regmap.PRIMARY
    await tb.drive("clk_i", phy_speed_i=2, phy_speed_valid_i=1)
    for tx, rx in ((1, 0), (0, 1), (1, 1), (0, 0)):
        control = CSR.CTRL(TX_ENABLE=tx, RX_ENABLE=rx)
        status = CSR.STATUS(SPEED=2, SPEED_VALID=1, TX_ENABLED=tx,
                            RX_ENABLED=rx, CFG_PENDING=0)
        await tb.write(CSR.CTRL.path, control)
        await tb.check(CSR.CTRL.path, control)
        await tb.poll(CSR.STATUS.path, status, mask=CSR.STATUS.mask, timeout_cycles=1000)
```

The first check verifies storage; the poll verifies the effective acknowledged
configuration in the two MAC domains. `CSR.STATUS(...)` only encodes the
expected value, not a write to the read-only status register. The same test
uses the selected native TL-UL, AXI-Lite or register-interface driver.

Each GMII/MII packet case now declares its own configuration, stimulus,
expected frames and functional sequence in its own file. `common.py` shares
only packet encoding, link configuration and counter checks. The ordered
static `csr_config` uses explicit raw register values so the plan can be
inspected without a generated map; the real CONFIG accesses still resolve
through that map. Most packet cases keep their independent RTL oracle;
`gmii_pad_1000` explicitly replays the verified Model case at seed 1.

### 🔄 Replay the checked Model packet

The Model exports the original 42-byte stimulus, padded body, complete
GMII frame and functional link configuration only after independent checks.
It does not know the CSR map. The RTL scenario maps the functional intent
to `PHY_MII_MODE`, `TX_ENABLE_PADDING`, `CTRL` and `IFG` and retains its
hardware-specific polling and counter checks.

For a workspace restored from an older L1 release, update the authored
Model Test file explicitly (preserving local edits), then regenerate its
Evidence and the L1 qualification before accepting RTL scenarios:

```bash
fx mtest --validate
fx mtest --run
fx trace --run --level L1
fx qualify --run --level L1 --itf tlul
```

Inspect the exported packet and the actual RTL consumer:

```bash
python -m json.tool dv/model/results/python/vectors/gmii_pad_1000-1.json
cat dv/rtl/functional/scenarios/gmii_pad_1000.py
fx rtest --validate
itf="${INTERFACES[0]}"
fx rtest --run --test gmii_pad_1000 --seed 1 --coverage --itf "$itf"
fx rtest --show --test gmii_pad_1000 --itf "$itf"
RESULT="dv/rtl/functional/interfaces/$itf/results/gmii_pad_1000"
python -m json.tool "$RESULT/run.json"
python -m json.tool "$RESULT/config.json"
cat "$RESULT/control.jsonl"
find "$RESULT" -maxdepth 2 -type f | sort
```

The scenario imports `read_vectors` and `wire_records` from `support.export`.
The local reader validates the JSON data and the seed; the backend independently
checks the Model seal and freshness. No extra import command or generated
oracle is needed. The consumer rejects missing, stale or altered Model
Evidence. It never runs Model Tests implicitly or regenerates the expected
packet. Compare planned, requested and accepted input data against observed
outputs and the independently expected packet; inspect the control changes
and final checks separately.

### 💻 Reuse the CSR configuration in embedded C

After generating current C and Python CSR collateral and accepting the scenario:

```bash
fx rtest --export-c --test gmii_pad_1000 --seed 1
```

Open `dv/rtl/functional/software/ethernet_gmii_pad_1000_1_configure.c`.
It contains the ordered `CTRL` and `IFG` writes and readback checks, using
`ethernet_write32` and `ethernet_read32` from the generated CSR driver.
The external PHY configuration, packet transfer and counters observed by the
Python sequence remain outside the exported C function. Link the generated
pair with the CSR driver in an authored firmware application; this export
neither runs the firmware nor proves that the external PHY is configured.
See the [C configuration contract](../reference/06_functional_verification.md#csr-configuration-c-export).

For an existing workspace, `fx tb --setup` preserves authored testbench files.
Do not overwrite local edits: migrate stream declarations explicitly if desired.
Revalidate the edited scenario sources before simulation.

First run one case:

```bash
SMOKE=reset_defaults
itf="${INTERFACES[0]}"
fx rtest --run --test "$SMOKE" --coverage --itf "$itf"
fx rtest --show --test "$SMOKE" --itf "$itf"
fx rtest --report --test "$SMOKE" --itf "$itf"
fx rtest --view --test "$SMOKE" --itf "$itf"
```

`--view` generates the HTML report from the saved simulation and requests
browser opening; it never compiles or simulates. Use `--wave` separately for waveform inspection.
Study `run.json`, native JUnit and `sim.log`, `control.jsonl` and the recorded
waveform. Require positive checks and no failures. An empty scenario or failed
native compilation is not verification. Then use the actual accepted catalogue
(including nested DSP scenarios) for full closure, without guessing names.

After TB setup, accepted RTest catalogue and the first `reset_defaults` run,
execute selected cases individually before the complete catalogue. Use the
`itf` variable set above. Check the actual results after each
case, including native logs, positive check counts and no failed checks.

```bash
fx rtest --run --test gmii_pad_1000 --coverage --itf "$itf"
fx rtest --show --test gmii_pad_1000 --itf "$itf"
fx rtest --run --test mailbox_update --coverage --itf "$itf"
fx rtest --show --test mailbox_update --itf "$itf"
fx rtest --run --test reset_pending --coverage --itf "$itf"
fx rtest --show --test reset_pending --itf "$itf"
```

| Scenario group | Actual scenarios | Engineering observation |
| --- | --- | --- |
| CSR | `smoke`, `reset_defaults`, `control_rw`, `ifg_rw`, `irq_enable_rw` | register checks and defaults; no packet vector required |
| GMII | `gmii_min_1000`, `gmii_pad_1000`, `gmii_no_pad`, `gmii_long`, `gmii_ifg_20`, `gmii_bad_fcs` | octet order, frame and FCS boundaries, error flags and IFG |
| MII | `mii_10`, `mii_100`, `mii_phy_error` | nibble order, speed-specific clock and PHY error |
| Concurrency | `gmii_full_duplex`, `mii_full_duplex`, `enable_isolation` | simultaneous RX/TX and independent enables |
| Fault recovery | `event_burst`, `tx_underflow`, `mailbox_update`, `reset_pending` | exact event counts, abort, pending configuration and reset replay |

`mailbox_update` submits distinct IFG values while a long frame is in flight;
inspect pending state and later frame spacing rather than requiring instantaneous
configuration. `reset_pending` first injects bad FCS, observes counter/IRQ
state, writes IFG 24 and sees pending, resets only PHY while streams are idle,
then verifies CTRL/IFG retention, cleared counters, retained sticky IRQ,
W1C and good full-duplex traffic. It is not a reset-in-flight stream test.

```bash
OUT="dv/rtl/functional/interfaces/$itf/results/reset_pending"
cat "$OUT/run.json"
tail -n 80 "$OUT/sim.log"
fx rtest --report --test reset_pending --itf "$itf"
fx rtest --view --test reset_pending --itf "$itf"
fx rtest --wave --test reset_pending --itf "$itf"
```

Use native JUnit and `control.jsonl` to distinguish a compile failure, simulated
timeout, wrong expected value, missing input acceptance or scoreboard mismatch.
Do not change the oracle to match an incorrect observed stream. Run the full
catalogue and Trace/Coverage steps below. The authored inventory
contains 21 named scenarios (63 interface/case combinations for `all`).

All
21 names are allocated in the current Testplan, but that does not establish
complete requirement closure. The existing functional E2E deliberately does
not require an issue-free Ethernet L2 Trace; inspect the real Trace blockers
and fix actual omissions before making a qualification claim.

```bash
(
    set -euo pipefail
    catalogue=$(fx rtest --show --all --json)
    names=$(python -c 'import json,sys; d=json.load(sys.stdin); t=d["tests"]; assert t and set(t)==set(d["scenarios"]); assert all(d["scenarios"][n]=="CLEAN" for n in t); print("\n".join(t))' <<< "$catalogue")
    mapfile -t SCENARIOS <<< "$names"
    for itf in "${INTERFACES[@]}"; do
        for scenario in "${SCENARIOS[@]}"; do
            fx rtest --run --test "$scenario" --coverage --itf "$itf"
        done
        fx rtest --summary --all --itf "$itf" --rich
        fx trace --run --level L2 --itf "$itf"
        fx trace --show --level L2 --itf "$itf"
        fx coverage --run --itf "$itf"
        fx coverage --validate --itf "$itf"
        fx coverage --show --itf "$itf"
    done
)
```

The full catalogue loop is optional automation of the same public commands,
not a different verification procedure. The initial smoke is intentionally repeated in the full matrix so the
qualification run executes the complete catalogue under one explicit selection.
Code coverage measures exercised RTL points, not correctness or requirement
coverage. Trace must record current results for every selected interface.
See [Functional verification](../reference/06_functional_verification.md#rtest) and
[Coverage](../reference/06_functional_verification.md#coverage).

<a name="8-formal-verification-and-l2-decision"></a>

## 🛡️ 8. Formal verification and L2 decision

> **🔎 Engineering checkpoint.** Read functional checks and formal results separately. An accepted CSR proof does not establish packet correctness.

```bash
fx formal --setup
cat dv/rtl/formal/formal.json
fx formal --validate
fx formal --run --scope csr --itf "$SCOPE"
fx formal --summary --scope csr --itf "$SCOPE" --require-eligible
fx formal --show --scope csr --itf "$SCOPE"
```

The default CSR proof inventory checks generated register-core, transport and
top-connectivity objectives. Inspect assumptions, proof and cover modes,
actual tool provenance and witness results; it is not a proof of the complete
MAC protocol. The optional authored IRQ checker is a separate objective, not a replacement for the required CSR proof targets.
See [Formal tutorial](../reference/07_formal_verification.md).

First run the required generated CSR proof scope and review its eligible
results. Optionally, after reviewing the CSR results, copy the authored IP checker and bind
into the scaffold after inspecting them:

```bash
fx formal --setup
cp ../../tests/fixtures/ethernet/dv/rtl/formal/vip/ethernet_irq_assert_fpv.sv dv/rtl/formal/vip/
cp ../../tests/fixtures/ethernet/dv/rtl/formal/tb/ethernet_irq_bind_fpv.sv dv/rtl/formal/tb/
fx formal --validate
fx formal --run --scope ip --itf "$itf"
fx formal --show --scope ip --itf "$itf"
```

The three mask assertions compare IRQ outputs with the corresponding
`intr_state & intr_enable`; companion covers seek reachable interrupts.
These are not proofs of CDC coherence, CRC, reset delivery or Ethernet
compliance. Changing accepted formal sources can stale prior proofs;
rerun required CSR scope before evaluating L2. Continue with closure, private release and restored smoke below; if L2 is blocked, retain L1 and
report the exact missing/failed/current-but-open evidence. Do not waive it.

### Renew required CSR proof scope

```bash
fx formal --run --scope csr --itf "$SCOPE"
fx formal --summary --scope csr --itf "$SCOPE" --require-eligible
```

After completing genuine CDC/RDC reviews:

```bash
(
    set -e
    for itf in "${INTERFACES[@]}"; do
        fx cdc --summary --require-closed --itf "$itf"
        fx rdc --summary --require-closed --itf "$itf"
    done
    fx evidence --summary
    fx qualify --run --level L2 --itf "$SCOPE"
    fx qualify --show --level L2 --itf "$SCOPE"
)
```

Require a current `QUALIFIED` attestation, not merely CLEAN records. Review
all blockers and residual obligations; no qualification or publication may
silently rerun a stage. The L1 checkpoint remains independently meaningful.

<a name="9-publish-a-private-release-and-prove-it-is-reusable"></a>

## 📦 9. Publish a private release and prove it is reusable

> **🔎 Engineering checkpoint.** Save only the current qualified scope. Compare the restored release identity and inspect its Evidence before making further changes.

```bash
fx package --save --level L2 --itf "$SCOPE" --library ../ethernet_fx_l2
fx package --load ../ethernet_fx_l2/ethernet/1.0.0 --ws ../ethernet_fx_l2_restored \
    --level L2 --itf "$SCOPE"
cd ../ethernet_fx_l2_restored
fx qualify --show --level L1 --itf "$SCOPE"
fx qualify --show --level L2 --itf "$SCOPE"
fx evidence --summary
du -sh ../ethernet_fx_l1/ethernet/1.0.0 ../ethernet_fx_l2/ethernet/1.0.0
```

The Load must restore a current qualification on the matching environment;
`HISTORICAL` is not a current attestation. The manifest and ZIP cover the
qualified file inventory, not the entire workspace. Inspect the scope, logical
hashes and provenance; do not modify the package. Verify real native reuse
in the restored workspace only:

```bash
(
    set -e
    fx mtest --run
    fx mtest --show
    for itf in "${INTERFACES[@]}"; do
        fx lint --run --tool slang --itf "$itf"
        fx lint --show --tool slang --itf "$itf"
        fx rtest --run --test "$SMOKE" --coverage --itf "$itf"
        fx rtest --show --test "$SMOKE" --itf "$itf"
        fx coverage --run --itf "$itf"
        fx coverage --summary --itf "$itf"
    done
)
```

Rerunning tests can invalidate dependent Trace or qualification in this
working copy. That is correct: the original sealed release is unchanged.
To requalify a changed design, reaccept the affected inputs, rerun the
required producers and Trace, then evaluate the exact scope again. Never
replace a shared release merely because a smoke test passes.

<a name="10-engineering-handover"></a>

## 📦 10. Engineering handover

Deliver reviewed specifications, model and RTL source, the register contract,
interface/clock/reset requirements, measured scenario results, structural and
formal limitations, and the scoped package manifest. Explain which checks are
functional, which are structural, and which establish a specific proof
objective.

A qualified IP is not a qualified SoC or silicon signoff. Keep the
private checkpoint and release until reviewed; delete only known disposable
lab workspaces when they are no longer needed. For automated reproduction use
the [single IP runner](../../scripts/readme.md), not a second hand-written
orchestrator.

<a name="11-automated-regression-after-manual-review"></a>

## 🔬 11. Automated regression after manual review

```bash
cd ../..
python -m pytest -v -rs tests/e2e/ip/l1/test_l1_release_flow.py -k ethernet
python -m pytest -v -rs --require-eda tests/e2e/ip/l2/test_functional_flow.py -k ethernet
python -m pytest -v -rs --require-eda tests/e2e/ip/l2/structural/test_structural_workflow.py -k ethernet
python -m pytest -v -rs --require-eda tests/e2e/ip/l2/formal/test_workflows.py -k ethernet
```

These are distinct tests, not automatic engineering review or full native
closure. Record actual command, scope, tool versions, exit status, artifact
paths and remaining obligations. A passing test matrix is not silicon signoff.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Explain why a CRC known-answer test alone does not verify framing and error recovery.
2. Identify one data crossing and one control crossing; why are their safe structures different?
3. Pick a requirement and trace it to an observed test and qualification gate.

[↑ Return to the tutorial index](readme.md)
