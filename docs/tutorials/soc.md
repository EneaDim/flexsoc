# 2. Build and verify a SoC

Compose released UART, GPIO and RV Timer into a TL-UL system. UART is the
hardware bus master; the testbench drives its physical serial pins, not a
backdoor into the crossbar.

**Prerequisites:** [installation](../quickstart/installation.md), pinned EDA
tools and the existing `hw/ips` releases. Run all blocks in the same Bash
shell at the repository root; stop on unexpected failure.

## 1. Define the system

```bash
source .venv/bin/activate
fx doctor --show
REPO=$PWD
FIXTURE="$REPO/tests/fixtures/soc/uart_tlul"
export FLEXSOC_WS=$(mktemp -d)
fx config --init --name demo_soc --kind soc
cp "$FIXTURE/settings.json" "$FLEXSOC_WS/.flexsoc/settings.json"
fx config --validate
fx config --itf tlul
fx soc --itf tlul --setup --ip uart0=uart/1.0.0 --ip gpio0=gpio/1.0.0 \
    --ip timer0=rv_timer/1.0.0 --host uart0
cp "$FIXTURE/soc.hjson" "$FIXTURE/xbar.hjson" "$FLEXSOC_WS/design/soc/"
fx soc --import --library "$REPO/hw/ips"
fx soc --validate
```

Review `soc.hjson` for instances, parameters and connections; `xbar.hjson`
for endpoints and address windows. UART reaches GPIO at `0x80000000` and
RV Timer at `0x80001000`. The imported IP library is read-only.

## 2. Establish independent system behavior

```bash
fx model --setup --lang python
fx model --validate
fx mtest --setup
cp "$REPO/tests/fixtures/soc/model_tests.py" \
    "$FLEXSOC_WS/dv/model/demo_soc_model_tests.py"
mkdir -p "$FLEXSOC_WS/dv/model/scenarios"
cp "$FIXTURE/dv/model/scenarios/functional.py" \
    "$FLEXSOC_WS/dv/model/scenarios/functional.py"
fx mtest --validate
fx mtest --run
fx mtest --show
```

Inspect the authored scenario and actual model checks. A valid composition
alone does not establish correct system behavior.

## 3. Generate and inspect hardware

```bash
fx soc --run
fx flist --itf tlul --run
fx graph --itf tlul --run
fx lint --itf tlul --run --tool all
fx lint --itf tlul --validate
fx sdc --itf tlul --run
fx sdc --itf tlul --validate
fx cdc --itf tlul --run
fx cdc --itf tlul --validate
fx rdc --itf tlul --run
fx rdc --itf tlul --validate
```

Inspect the generated fabric, elaborated hierarchy and constraints. Review
CDC/RDC findings using the [same procedure as for an IP](verification/structural.md).
An open review remains open until the design or its evidence resolves it.

## 4. Verify the actual RTL

```bash
fx tb --itf tlul --setup --period-ns 10
fx tb --itf tlul --validate
fx rtest --itf tlul --setup
SCENARIOS="$FLEXSOC_WS/dv/rtl/functional/scenarios"
mv "$SCENARIOS/functional.py" "$SCENARIOS/host_system.py"
cp "$FIXTURE/dv/rtl/functional/scenarios/host_system.py" "$SCENARIOS/host_system.py"
fx rtest --validate
fx rtest --run --itf tlul --test host_system --coverage
fx rtest --show --itf tlul --test host_system
fx coverage --run --itf tlul
fx coverage --validate --itf tlul
fx rtest --report --all --itf tlul
```

Read the scoreboard and observed transactions. To inspect the recorded
waveform with an installed viewer, run:

```bash
fx rtest --wave --itf tlul --test host_system
```

**Done when:** Model Tests and RTL scenario pass, scoreboard checks are
nonzero with no failures, coverage is measured, and remaining structural
obligations are explicitly documented. This is system verification, not an
IP-style SoC qualification or a physical signoff claim.

## 5. Extend the system

The detailed [processorless project](../e2e/soc/processorless.md) explains
RegIface and AXI-Lite variants, buffering and fabric internals. For a memory
system follow [AXI4 Full](../e2e/soc/axi_memory.md); for a real processor and
firmware use [Ibex](../e2e/soc/ibex.md). These are variants of the same tutorial
flow, not separate prerequisites. Automated regression:

```bash
python -m pytest -v -rs --require-eda tests/e2e/soc
```
