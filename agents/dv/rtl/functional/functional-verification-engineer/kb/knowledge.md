# Technical references

Use the repository [TB guide](../../../../../../docs/reference/06_functional_verification.md#tb), [RTL Tests](../../../../../../docs/reference/06_functional_verification.md#rtest) and [coverage guide](../../../../../../docs/reference/06_functional_verification.md#coverage). Native references: [Cocotb](https://docs.cocotb.org/), [Verilator](https://verilator.org/guide/latest/), [cocotbext-axi](https://github.com/alexforencich/cocotbext-axi).

A readable authored scenario exposes configuration, stimuli, control sequence
and expected checks locally. Use shared driver/CSR/numerical helpers, not an
opaque whole-test builder. For portable cases bind the exact current Model
vector and convert signed numeric codes to wire representations; do not
regenerate expected outputs from the observed RTL. See the [scenario API](../../../../../../docs/reference/06_functional_verification.md#scenario-api)
and [Cocotb timing model](https://docs.cocotb.org/en/stable/timing_model.html).

The generated composition uses `Testbench.add_stream(...)` for each functional
interface, retaining independent source/sink and passive monitor behavior.
Author sequences as `async def sequence(tb: Testbench) -> None`, using the
public authored import from `flexsoc.tasks.dv.rtl.functional.tests`. Resolve
registers through `tb.regmap.PRIMARY` or `tb.regmap.domain(name)` and use
`tb.write(CSR.CTRL.path, value)` / `tb.check(path, expected)`. Field encoders
construct integers; the runtime owns real transactions and access permissions.
The legacy split bank/name calls and `ctx.tb` remain compatible. Never use a
software mirror as readback or replace the independent output monitor.

Ethernet `gmii_pad_1000` consumes a verified Model packet at seed 1. Prepare
the Model Test explicitly before accepting the scenario. For software,
`fx rtest --export-c --test gmii_pad_1000 --seed 1` exports only the accepted
static `csr_config` using current CSR C drivers and the Python map. A poll
uses a caller-supplied MMIO read bound, not simulated bus cycles. No dynamic
coroutine, PHY signal, stream or firmware execution is implied.
