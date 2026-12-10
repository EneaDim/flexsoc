# 🧪 Python Scenario API — native Cocotb sequences

Use `flexsoc.tasks.dv.rtl.functional.tests` from authored scenario modules.
There is no operation-list interpreter or separate runtime package. An authored
module exports `build(seed=1) -> Scenario`, which constructs data without a DUT.
The one generated TB entrypoint calls the common `ScenarioRunner`.

## Scenario structure

```python
from flexsoc.tasks.dv.rtl.functional.tests import Register, Scenario, StreamExpectation

NAME = "smoke"

async def sequence(ctx):
    """Execute a real transfer, then an ordered CSR checkpoint."""
    await ctx.send("samples_in")
    await ctx.wait_checked("samples_out")
    await ctx.check("main", "RESULT", 15)


def build(seed=1):
    """Build static data and attach the native functional sequence."""
    return Scenario(NAME, sequence, seed=seed,
        model_config={"mode": 0},
        csr_config=(Register("write", "main.CTRL", 1), Register("expect", "main.CTRL", 1)),
        inputs={"samples_in": ({"data": 10, "coeff": 5},)},
        expected={"samples_out": (StreamExpectation(({"data": 15},)),)})
```

This is the Single starter contract; real templates derive register values
and expected data from the generated RegGen map and L1 model. `rtl_parameters` contains structural RTL elaboration overrides and is available
as `ctx.rtl_parameters`. `model_config` is independent algorithm configuration
available as `ctx.model_config`. `csr_config` is the ordered hardware CONFIG
sequence; the authored scenario maps model intent into RegGen register values. `clock_periods` maps physical
clock signals to even picosecond periods. `requirements`, `timeout_us`, `seed`,
`drain_cycles` and `ignored_outputs` are optional authored policy. Every mapped
output must have expected frames (an empty tuple is an active, dynamic/zero
output policy), or an explicit ignore reason. Inputs and expected frame
records use logical field names and unsigned raw hardware bit patterns.

CONFIG is an ordered tuple of `Register(kind, name, value, mask=None,
timeout_cycles=100)`: `write`, `expect`, `poll`. The same physical CSR drivers
serve CONFIG and CONTROL. Polls are bounded. The register path is the existing
RegGen Python path, not a second map; masked writes reject unsafe RMW.

Use `fx rtest --show --interfaces` to discover record keys and bindings in the
selected workspace `.flexsoc/settings.json`. See the [step-by-step tutorial](scenario_tutorial.md).

## TestContext

| API | Contract |
|---|---|
| `await ctx.send(interface, records=None)` | Wait for actual source acceptance; default to planned inputs |
| `ctx.expect(interface, records, min_idle_cycles=0, contiguous=False)` | Register expected FIFO block and return a completion ticket |
| `await ctx.wait_checked(ticket)` | Wait for that specific expected block; interface name selects its latest ticket |
| `ctx.subscribe(interface)` / `await ctx.receive(queue)` | Independent passive observation queue; subscribe before traffic |
| `await ctx.read(interface, register)` | Return actual register value |
| `await ctx.write(interface, register, value, mask=None)` | Ordered write with response checking |
| `await ctx.check(interface, register, expected, mask=None)` / `poll(...)` | CSR comparison / bounded polling |
| `await ctx.read_at(clock, cycle, interface, register)` / `check_at(...)` / `write_at(...)` | Absolute functional falling edge, then real CSR transaction on that clock; reject missed deadline or contention |
| `await ctx.at_cycle(clock, cycle)` / `wait_cycles(clock, cycles)` | Absolute cycle / relative active edges |
| `await ctx.drive(clock, **signals)` / `sample(clock, *signals)` / `check_signals(clock, **expected)` | Explicit signal-level operations on unowned inputs / DUT outputs |
| `await ctx.wait_event(clock, signal, value=1, timeout_cycles=1024)` | Bounded signal condition |
| `await ctx.set_backpressure(interface, ready)` / `hold(interface, cycles)` | Sink owns ready; check stable valid and payload during stall |
| `await ctx.parallel(*coroutines)` | Native tasks; propagate failures and cancel siblings |
| `await ctx.reset(selector="all", cycles=5)` | Quiescent reset, reject pending checks/active transfers |

Absolute cycle zero is the first falling edge of each declared clock after
CONFIG. Timed CSR operations refer to transaction initiation (AXI-Lite native
master schedules the actual channel handshake), not response or DUT state at
that cycle. A normal sequential CSR read returns the data only after the actual
response. Clock references in the current API are physical signal names.

Static expectations are registered after reset and before CONFIG. Dynamic
expected blocks must be registered before their stimulus. For an online model,
subscribe to accepted-input observations before sending and consume the queue
independently of the output scoreboard. The provided Single/Multi examples
compute expected data independently from the authored inputs and active model
configuration, then independently compare accepted inputs against the requested
payload. Ethernet uses its independently calculated packet/FCS expectations.

The runtime starts monitors before reset, suppresses transfer checking during
reset, initializes sinks, serializes each physical CSR master and observes
all mapped output transfers through a bounded drain. Missing/extra/mismatched
transfers, uncompleted expected blocks, monitor failures, source conflicts,
timeouts and no functional stimulus or comparison fail the scenario.
This implementation is FIFO ordered and bit-exact (CSR masks supported); tagged
matching, arbitrary numeric tolerance, reset-in-flight policies, and new
protocol plugins are not implemented. Drain cannot prove absence of output
beyond its configured finite observation window.

Stream checking is FIFO transaction-based: valid-only samples valid at the
active edge; ready-valid samples valid and ready. Pipeline depth and bubbles
do not change functional expected order. Use cycle-exact methods only for
explicit timing requirements; frame policies and finite timeouts remain active.

## Measured acceptance criteria

`ctx.check_measurement(name, actual, minimum=..., maximum=...)` compares an
observed integer against inclusive bounds and records a `measurement` event
with the actual value and both bounds in `control.jsonl`. It uses the same
scoreboard as other checks and fails the scenario on an out-of-range value.
The author owns the unit (include it in the name), observation point and
budget. The helper does not infer a rate or latency, drive clocks, or generate
measurements from expected vectors. For the actual edge measurements see
Single `protocol/latency.py` and Multi `timing_recovery/throughput.py`.
