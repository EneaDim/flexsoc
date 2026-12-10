# 🧪 Generated Python CSR access in RTL scenarios

## Ownership and prerequisites

The authored HJSON in `design/rtl/csr/` is the register contract. `fx csr
--validate` accepts it; `fx csr --rtl` produces register hardware and `fx csr
--py` produces `design/rtl/csr/py/<top>_regmap.py`. The Python artifact has its
own Evidence and is not generated implicitly by `rtest`. Regenerate and
revalidate downstream stages after a CSR change. The three bus variants all
consume the same IP-local register offsets and field definitions.

The generator lives in `src/flexsoc/tasks/design/rtl/csr/csr.py` and renders
`src/flexsoc/templates/design/rtl/csr/regmap.py.j2`. The generated file contains
`Field`, `Register`, `RegisterDomain`, `DOMAINS`, `PRIMARY`, `domain()` and
an optional register-level `CSR` adapter with a caller-provided async bus.
The register encoder validates field widths and permissions; it returns a
packed integer, not a bus transaction.

## Authored scenario

The Single fixture's `dv/rtl/functional/scenarios/common.py` imports
`demo_regmap`, then selects `CSR = demo_regmap.PRIMARY`. For example:

```python
from flexsoc.tasks.dv.rtl.functional.tests import Register
import demo_regmap

CSR = demo_regmap.PRIMARY
controls = CSR.CTRL(EN=1, ADAPT=1)
config_op = Register("write", CSR.CTRL.path, controls)
```

The scenario factory returns these operations in `Scenario.csr_config`.
During a sequence the same encoder is used with the runtime API:

```python
await ctx.poll(CSR.name, "STATUS", 0, mask=3)
await ctx.write(CSR.name, "COMMAND", CSR.COMMAND(SNAPSHOT=1))
await ctx.check(CSR.name, "TAP_ACTIVE_0", expected_tap & 0x3ffff)
```

The expected tap comes from the independent fixed-point model. The first
read after a snapshot write is intentional: it must work for all three CSR
transports without an arbitrary delay. COMMAND is a write-only external
RegGen register, so the core sees its qualified strobe at the write edge.
Do not read back a write-only command.

Multi selects `ADC = demo_regmap.domain("adc")` and
`DSP = demo_regmap.domain("dsp")`; these names are bound to different bus
masters and clocks in the workspace Config. `DSP.LOOP_GAIN(KP_SHIFT=2,
KI_SHIFT=9)` encodes the loop gains; `ADC.CTRL(EN=1, LOOPBACK=1)` encodes
source selection. The configuration is committed in the documented order.

## Actual runtime path

The implementation is in `src/flexsoc/tasks/dv/rtl/functional/tests.py`:

1. `load_scenario()` adds the workspace's model and CSR Python directories
   to the temporary import path, isolates workspace-specific modules and
   executes the authored `build()` factory during validation/execution only.
2. The RTL execution passes `FLEXSOC_REGMAP` (the absolute generated file)
   to Make/Verilator/Cocotb. `ScenarioRunner.run()` loads that file into
   `Testbench.regmap` before initialization. The generated `build_tb()`
   registers the appropriate physical drivers for each CSR bank.
3. `TestContext.write/read/check/poll()` call `Testbench.csr()`, which calls
   `Testbench.register()` to resolve the named register and actual bank
   driver. It validates access and safe masks, serializes requests per bank,
   then calls `driver.write(register.offset, value)` or
   `driver.read(register.offset)`. The real CSR slave responds in RTL.
4. Accesses are recorded in the control trace. `ctx.check()` compares the
   observed value with the authored expected value through the scoreboard.
   No software register mirror substitutes for hardware readback.

The optional generated `CSR(bus)` adapter is for consumers that own their
bus object. RTL scenarios use `TestContext` rather than bypassing the runtime
through that adapter, so locking, trace and scoreboard ownership stay clear.

## Inspect the actual generated map

After selecting a prepared workspace, run:

```bash
RUN=/absolute/path/to/workspace
PYTHONPATH="$RUN/design/rtl/csr/py" python3 - <<'PY'
import demo_regmap
for name, bank in demo_regmap.DOMAINS.items():
    print(name)
    for register in bank:
        print(f"  {register.name:24s} 0x{register.offset:04x}")
PY
```

Inspect `dv/rtl/functional/interfaces/<itf>/results/<scenario>/control.jsonl`
for the real accesses and comparison outcomes. Inspect `run.json`, native
JUnit, `sim.log` and the waveform for failed executions. Clean Evidence
establishes freshness/integrity; the execution status establishes PASS/FAIL.
