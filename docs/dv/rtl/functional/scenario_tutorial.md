# 🧪 Tutorial: author an RTL verification scenario

The verification designer owns the functional intent, independent predictions,
and control sequence. FlexSoC owns structural binding, protocol transport,
clock/reset, simulation lifecycle, checking and Evidence. This tutorial uses
real authored fixture sources and the production runtime; no alternative BFM
or simulator is needed. See the [API reference](python_scenario_api.md) for the
method contracts and [Coverage](coverage.md) for code coverage.

## 1. Prepare and inspect a real workspace

From the repository root with the pinned toolchain and Python environment:

```bash
uv sync --locked
source .venv/bin/activate
RUN_ROOT="$(mktemp -d "$HOME/flexsoc-scenario.XXXXXX")"
python3 scripts/run_ip_flow.py --flow both --profile single \
    --run "$RUN_ROOT/single" --period-ns 10 --lint --dv-setup
export FLEXSOC_WS="$RUN_ROOT/single"
fx rtest --show --interfaces
fx rtest --show --interfaces --json
fx rtest --list
```

The runner discovers authored model/test language pairs by default; `--languages python`
is an optional filter for a Python-only tutorial.

`--dv-setup` builds and accepts the TB and scenarios but does not execute RTL
functional simulation. For an authored IP, use its own workspace instead of a
fixture. `fx rtest --setup` initializes an incomplete scenario scaffold;
complete it before `--validate`. Setup never overwrites authored edits.

The functional interface configuration lives in **`.flexsoc/settings.json`**
inside the selected workspace, in `verification_interfaces`. The original
fixture configuration is `tests/fixtures/<profile>/config/settings.json`.
Clock/reset domains and CSR bank bindings live in the same settings file.

```bash
cat "$RUN_ROOT/single/.flexsoc/settings.json"
cat "$RUN_ROOT/single/dv/rtl/functional/interfaces/reg_iface/tb/cocotb/demo_tb.sv"
cat "$RUN_ROOT/single/dv/rtl/functional/interfaces/reg_iface/tb/cocotb/demo_tb.py"
cat "$RUN_ROOT/single/dv/rtl/functional/scenarios/smoke.py"
cat "$RUN_ROOT/single/dv/rtl/functional/scenarios/common.py"
```

`fx rtest --show --interfaces` prints each logical interface, direction,
protocol, physical clock and handshake signals, logical-to-HDL payload mapping,
and an example record. `--json` returns `interface_contract` with these data,
the source Config path, clock domains and CSR banks. `--plain` is available for
terminal scripts. This read does not import scenarios, modify the workspace,
run Slang or simulate. It reports the configured contract; actual HDL widths
and directions are checked by structural binding and runtime validation. Example
zeros are placeholders, not predictions.

## 2. Understand the interface mapping

Single defines the following `verification_interfaces`:

```json
{
  "samples_in": {
    "direction": "input", "clock": "clk_i", "valid": "sample_valid_i",
    "ready": "sample_ready_o", "fields": {"sample": "sample_i"}
  },
  "samples_out": {
    "direction": "output", "clock": "clk_i", "valid": "result_valid_o",
    "ready": "result_ready_i", "fields": {"result": "result_o"}
  }
}
```

Directions are relative to the DUT, not the testbench. A record for `samples_in`
is `{"sample": 16384}` (0.5 in S(16,15)). The output record is
`{"result": 16384}` for an impulse coefficient of one. Use the logical
field names, not HDL pin names, and unsigned raw bit patterns that fit
actual HDL widths. Signed samples are encoded as `sample & 0xFFFF`.

Handshake pins are not payload fields. With no `ready`, valid qualifies a
transfer on each active edge. With a `ready` mapping, both valid and ready
must be asserted at the edge. For outputs with backpressure the generated sink
owns ready. A DUT-produced clock is observed, not driven; specify its period in
the interface binding and use its physical name for clock operations. Scenario
`clock_periods` overrides are even picoseconds, not nanoseconds.

## 3. Keep the three configuration namespaces separate

| Scenario field | Owner | Meaning |
| --- | --- | --- |
| `model_config` | Reference model / designer | Algorithm controls, independent of CSR names and encodings |
| `rtl_parameters` | RTL designer | Integer module parameter overrides at elaboration; empty uses defaults |
| `csr_config` | Scenario / designer | Ordered hardware writes, readback checks and polls after reset |

A package constant is not automatically an overridable module parameter. Only
parameters exposed through the generated top can be overridden. A model setting
can map to several registers, an RTL parameter, or neither. Do not copy CSR
bit positions into the reference model. Single uses `EqualizerConfig` and `FixedAdaptiveEqualizer`;
its authored `configuration()` helper maps algorithm settings into the
register encoders in `demo_regmap.py`. Multi uses `TimingConfig`, with
independent ADC and DSP banks. See [CSR access](csr_access.md) for the actual
runtime path. No register map is needed for an IP without CSR.

CONFIG consists of ordered `Register(kind, name, value, mask=None,
timeout_cycles=100)` operations (`write`, `expect`, `poll`). Use generated
qualified paths such as `CSR.COMMAND.path`, not hand-coded offsets. Readback
is a real bus transaction; unsafe masked RMW is rejected.

## 4. Write a complete Single scenario

Save this as `dv/rtl/functional/scenarios/frozen_fir.py` in the Single workspace.
The fixture helper produces fixed-point expected samples, programs the CSR
shadow state, and verifies a coherent snapshot after the last result.

```python
"""Check a frozen two-tap FIR with no fixed-latency assumption."""
from .common import EqualizerConfig, build_case


def build(seed=1):
    """Check the signed impulse response of the configured FIR."""
    return build_case("frozen_fir", (16384, 0, 0, -8192, 0),
                      cfg=EqualizerConfig(taps=2, adapt=False),
                      initial=(32768, -16384), seed=seed)
```

```bash
fx rtest --list
fx rtest --validate
fx rtest --run --itf reg_iface --test frozen_fir
fx rtest --show --itf reg_iface --test frozen_fir
```

Modules with a top-level `build()` are discovered recursively under
`scenarios/`. Each containing directory must be a Python package with
`__init__.py`. The filename stem is the stable scenario ID across the entire
package; duplicates are rejected, and moving a case does not change its CLI
ID, testplan reference or result directory. `common.py` and nested utilities
without a factory are authored dependencies, not runnable scenarios. The factory can
compute vectors with ordinary Python, and use the supplied seed. Editing any
tracked dependency invalidates scenario Evidence.

## 5. Synchronization: functional transfers versus cycle requirements

The scoreboard is FIFO ordered and bit-exact. Static expected records are
armed after reset and before CONFIG. The driver reports acceptance, not
completion of the DUT algorithm. The independent monitor observes real
transfers and compares them against the next expected record, on the clock
associated with that interface. Sampling uses pre-edge protocol values and
records the actual rising-edge transfer. No absolute output cycle is inferred
from the input index.

| Mode | Transfer condition | Effect of deeper pipeline |
| --- | --- | --- |
| Valid-only | `valid == 1` at an active edge | Same expected sequence |
| Ready-valid | `valid && ready` at an active edge | Same expected sequence, including stalls |
| Cycle-exact signal check | Explicit authored clock/cycle | Fails if specified timing changes |

A two-stage or five-stage in-order pipeline produces the same predictions.
`await ctx.send()` waits for actual input acceptance; `await ctx.wait_checked()`
waits for the corresponding output block. Bubbles are allowed unless the
scenario explicitly requests a frame/timing constraint. A missing output times
out or leaves pending expectations; extra or incorrect output fails. A finite
`timeout_us` and final `drain_cycles` bound observation. Increase these bounds
if justified by an IP's maximum latency; they are not an assumed latency.
The FIFO checker is not a tagged out-of-order matcher.

Only when a requirement explicitly specifies cycle timing, write a check such as:

```python
# In an async sequence, after CONFIG and before the requested cycle:
await ctx.at_cycle("clk_i", 12)
await ctx.check_signals("clk_i", valid_o=1)
```

Cycle zero is the first functional falling edge after CONFIG for that clock;
`check_signals` samples settled outputs on the next active edge. `read_at`,
`write_at`, and `check_at` initiate a bus operation on the absolute functional
falling edge; a response may arrive later. Missed deadlines and contention
are errors. Do not use absolute cycles to approximate an ordinary data arrival.
For raw signal protocols, `drive(clock, **signals)` drives unowned inputs at a
falling edge and `sample(clock, *signals)` observes settled outputs after a
rising edge. Never drive pins owned by a clock, reset, stream driver or sink.

## 6. Concurrent independent streams and clocks

For multiple fields of a single input stream, use one record. For independent
input streams, declare separate logical interfaces. The executable integration
example `tests/integration/dv/rtl/functional/test_generic_rtl_flow.py` defines a CSR-less DUT with
`input_a`/`output_a` on `clk_a_i` (valid-only) and `input_b`/`output_b` on
`clk_b_i` (ready-valid). Each output has its own FIFO. Its scenario sends two
streams concurrently and stalls one sink, using the same functional expected
records for RTL depths 1 and 5. Read the actual test for the full Config, RTL
and scenario. A typical sequence for this exact contract is:

```python
async def release_b(ctx):
    """Wait for an output to become valid, then release the stall."""
    await ctx.wait_event("clk_b_i", "b_valid_o")
    await ctx.hold("output_b", 3)
    await ctx.set_backpressure("output_b", True)

async def sequence(ctx):
    """Run independent sources and the reactive sink concurrently."""
    await ctx.set_backpressure("output_b", False)
    await ctx.parallel(ctx.send("input_a"), ctx.send("input_b"), release_b(ctx))
    await ctx.wait_checked("output_a")
    await ctx.wait_checked("output_b")
```

```bash
python3 -m pytest tests/integration/dv/rtl/functional/test_generic_rtl_flow.py \
    -k two_streams_ignore_pipeline_depth --require-eda -v -rs
```

The test uses the real public CLI, Slang and Verilator/Cocotb. It checks both
actual vectors and that the observed first valid-only transfer latency changes
with DEPTH. The scenario itself does not use this latency. `parallel` propagates
errors and cancels siblings. Concurrent sends on the same driver are not
allowed. `await` one send after another if ordering between sources is required.

## 7. Dynamic control and predictions

Read `tests/fixtures/multi/dv/rtl/functional/scenarios/` for the
`source_switch`, `adc_overflow`, and `backpressure` examples. A source change
is accepted only after coordinated reset. Arm each new output block before
sending its input. The following fragment is suitable after a fresh reset and
`await program(ctx, cfg, False)` with a matching complete gearbox word count:

```python
from .common import FixedTiming, encode

reference = FixedTiming(cfg)
samples = [(1000*k, -500*k) for k in range(12)]
expected = tuple(encode(y) for x in samples for y in reference.compute(x))
ticket = ctx.expect("symbols_out", expected)
await ctx.send("adc_in", tuple(encode(x) for x in samples))
await ctx.wait_checked(ticket)
```

The `expected` entry for a dynamically armed output can be `()`; it does not
ignore output. An output without a pending expectation is unexpected. To
ignore an output deliberately, use `ignored_outputs={name: "specific reason"}`
instead of an expected entry. Every output needs one of these policies.
`wait_checked(interface)` waits for its latest registered block; use the ticket
for a specific block. The independent monitor keeps checking during CONTROL.

Use `ctx.write`, `ctx.read`, `ctx.check` and `ctx.poll` during traffic. The
model's active configuration must change when the new setting actually takes
effect, not merely when the bus returns a response. A CDC may require a status
poll, an explicit completion event or a documented quiescent boundary. The
Multi source-switch example drains the prior epoch and resets before
programming new controls. It does not claim arbitrary in-flight CDC behavior. If the DUT changes that contract, update the scenario
synchronization according to its specification. For an online model, use
`ctx.subscribe("adc_in")` before traffic and consume accepted records with
`await ctx.receive(queue)` in an independent coroutine. Do not use the DUT's
unchecked output as its own golden answer. There is no automatic generic
online model engine.

## 8. Backpressure, frames, reset and timing

A sink owns its ready signal. `set_backpressure(interface, False)` stalls it;
`hold(interface, cycles)` explicitly checks stable valid and payload while
ready is low. Release the sink concurrently if the source cannot finish until
the sink accepts output; otherwise sequential code can deadlock. The Multi
`backpressure.py` fixture intentionally queues a bounded payload before release.

Ethernet `common.py` illustrates packet and wire transactions, with separate
`packet_tx`, `wire_tx`, `wire_rx`, and `packet_rx` bindings. Inspect `gmii_min_1000`,
`gmii_bad_fcs`, `gmii_ifg_20` and `mii_100` for frame, error and clock examples.
The model computes packet/FCS data independently. Structural overrides such as
`PHY_MII_MODE` and `TX_ENABLE_PADDING` belong in `rtl_parameters`. Clock periods
and frame policies are explicit; `StreamExpectation(..., contiguous=True)`
checks consecutive valid transfers (ready-low stalls are not extra frame gaps);
`min_idle_cycles` checks the minimum valid-low gap between expected frames.
These are intentional protocol timing checks, unlike an accidental DSP pipeline
latency assumption.

The runner initializes and resets before CONFIG. `ctx.reset(selector="all",
cycles=5)` is available only for quiescent reset, with no pending checks or
active transfer; arbitrary reset-in-flight semantics are not implemented.
Use explicit clock names and `wait_cycles` for relative waits, and bounded
`wait_event` for actual status transitions.

## 9. Execute, debug and reproduce

```bash
fx rtest --validate
fx rtest --run --itf axi_lite --test addition --seed 42 --coverage
fx rtest --show --itf axi_lite --test addition
fx rtest --summary
fx coverage --run --itf axi_lite
```

Use `fx rtest -h` for options including process timeout and waveform viewing.
The latest attempt is retained under
`dv/rtl/functional/interfaces/<itf>/results/<test>/`. Inspect `config.json` for
separate `model_config`, `rtl_parameters` and `csr_config`, clocks, reset, seed
and checking policy; `control.jsonl` for timestamped accepted and observed
transfers and CSR control; `inputs/`, `requested/`, `accepted/`, `expected/` and
`actual/` for per-interface vectors. Scalar vectors use hexadecimal `.vec`;
structured records use JSONL. `results.xml`, `sim.log` and `run.json` contain
real simulation outcomes. Waveform and code coverage are simulator products.
The source/model/config and generated products are tracked by Evidence.

Use deterministic Python random generators seeded from `build(seed=...)`.
A PASS requires actual functional stimulus and checks, completed expectations,
no runtime errors, and a valid native simulation result. Unit tests alone are
not qualification. Run all repository gates with the real WSL toolchain:

```bash
python3 -m pytest tests/unit tests/integration tests/e2e --require-eda -v -rs
```

Use the same workflow with `--profile multi` or `--profile ethernet` and a new
workspace for those examples. To run the entire regression matrix use
`--dv --coverage` instead of `--dv-setup`. See [RTL Tests](readme.md)
for the complete artifact/lifecycle contract.
