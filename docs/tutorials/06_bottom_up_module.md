# 06. Bottom-up module design

Develop and characterize an independent eight-bit saturated adder before composing the final IP. The authored module is the elaboration top; no CSR, generated bus wrapper, release or implementation is needed. Use a fresh workspace and stop on unexpected failures. Run `make doctor` in the FlexSoC checkout first.

## 1. Configure the authored boundary

```bash
WS="$HOME/flexsoc-labs/sat8"
fx config --init --name sat8 --ws "$WS" --isolated
cd "$WS"
```

In this new workspace, replace `.fx/settings.json` with the following explicit contract (retain any required local workspace identity fields):

```json
{
  "name": "sat8",
  "version": "1.0.0",
  "kind": "ip",
  "rtl_core": {"file": "arithmetic/sat8.sv", "module": "sat8"},
  "csr_banks": {},
  "clock_domains": [],
  "functional_ports": {
    "a_i": {"direction": "input", "width": 8},
    "b_i": {"direction": "input", "width": 8},
    "y_o": {"direction": "output", "width": 8}
  },
  "verification_interfaces": {
    "operands": {"direction": "input", "fields": {"a": "a_i", "b": "b_i"}},
    "result": {"direction": "output", "fields": {"y": "y_o"}}
  },
  "sdc_defaults": {"clock_period_ns": 100, "input_delay_ns": 1, "output_delay_ns": 1}
}
```

```bash
fx config --validate --ws "$WS" --isolated
fx model --setup --lang python --ws "$WS" --isolated
```

The 100 ns virtual timing reference reserves 1 ns each for external launch and capture; it leaves a 98 ns mapping budget. It is not a physical clock. The intentionally relaxed example is a characterization constraint, not a measured frequency target.

## 2. Verify and export the independent Model

Author `design/model/sat8.py`:

```python
def saturate(a, b):
    """Return the unsigned eight-bit saturated sum."""
    return min(a + b, 255)
```

```bash
fx model --validate --ws "$WS" --isolated
fx mtest --setup --lang python --ws "$WS" --isolated
```

Replace `dv/model/sat8_model_tests.py` with the independent known-answer test below. The vector case matches the pytest case identifier, including the `test_` prefix. The test only exports after checking its reference.

```python
import json
import os
from pathlib import Path
from sat8 import saturate


def test_basic():
    # Independent known answers, then export the checked data.
    inputs = [{"a": 2, "b": 3}, {"a": 250, "b": 15}]
    expected = [{"y": 5}, {"y": 255}]
    assert [{"y": saturate(**record)} for record in inputs] == expected
    fmt = {"width": 8, "signed": False}
    data = {"schema": 1, "case": "test_basic", "seed": 1, "configuration": {},
            "inputs": {"operands": {"fields": {"a": fmt, "b": fmt}, "records": inputs}},
            "expected": {"result": {"fields": {"y": fmt}, "records": expected}}}
    path = Path(os.environ["FLEXSOC_MODEL_ARTIFACTS"]) / "vectors/test_basic-1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
```

```bash
fx mtest --validate --ws "$WS" --isolated
fx mtest --run --ws "$WS" --isolated
cat dv/model/results/python/vectors/test_basic-1.json
```

## 3. Author RTL and inspect the same Graph

```bash
fx rtl --setup --ws "$WS" --isolated
```

Replace `design/rtl/core/arithmetic/sat8.sv`:

```systemverilog
module sat8(input logic [7:0] a_i, b_i, output logic [7:0] y_o);
    wire [8:0] sum = {1'b0, a_i} + {1'b0, b_i};
    assign y_o = sum[8] ? 8'hff : sum[7:0];
endmodule
```

```bash
fx rtl --validate --ws "$WS" --isolated
fx flist --run --itf direct --ws "$WS" --isolated
fx graph --run --itf direct --ws "$WS" --isolated
fx sdc --run --itf direct --ws "$WS" --isolated
fx sdc --validate --itf direct --ws "$WS" --isolated
SDC="$WS/design/rtl/interfaces/direct/sdc/sat8.sdc"
cat "$SDC"
for stage in cdc rdc dft; do
    fx "$stage" --run --itf direct --sdc "$SDC" --ws "$WS" --isolated
    fx "$stage" --validate --itf direct --ws "$WS" --isolated
    fx "$stage" --summary --itf direct --ws "$WS" --isolated
done
fx lint --run --tool slang --itf direct --ws "$WS" --isolated
```

Inspect the Graph and diagnostics. Clockless automation deliberately accepts the supported continuous-assignment subset with observed output drivers and acyclic dependencies. Procedural logic, unresolved events, opaque constructs and ambiguous drivers require review rather than assuming a combinational design. The virtual clock is timing intent only. No CDC, RDC or DFT result is a physical signoff claim.

## 4. Replay the Model vectors on RTL

```bash
fx rtest --setup --itf direct --ws "$WS" --isolated
```

In this fresh lab only, remove the generated placeholder `dv/rtl/functional/scenarios/functional.py`. Author `dv/rtl/functional/scenarios/test_basic.py`:

```python
from pathlib import Path
from support import Scenario, StreamExpectation
from support.export import read_vectors, wire_records


async def sequence(tb):
    for record in tb.inputs["operands"]:
        await tb.drive_pins("operands", record)
        await tb.sample_pins("result", settle_ps=1000)


def build(seed=1):
    run = Path(__file__).resolve().parents[4]
    vector = read_vectors(run, "test_basic", seed)
    return Scenario("test_basic", sequence, seed=seed, model_vector=vector,
                    inputs={"operands": wire_records(vector.data["inputs"]["operands"])},
                    expected={"result": (StreamExpectation.from_vector(vector.data["expected"]["result"]),)})
```

```bash
fx rtest --validate --itf direct --ws "$WS" --isolated
fx tb --setup --itf direct --ws "$WS" --isolated
fx tb --validate --itf direct --ws "$WS" --isolated
fx rtest --run --itf direct --test test_basic --ws "$WS" --isolated
cat dv/rtl/functional/interfaces/direct/results/test_basic/actual/result.vec
cat dv/rtl/functional/interfaces/direct/results/test_basic/applied/operands.jsonl
```

The independent expectation is `05`, `ff`. The pin group is sampled after a positive authored settling interval; there is no handshake. The export distinguishes applied input values from accepted stream transactions. The generated TB uses only its local support. For a clocked resetless module, author its actual clock domain and bind the groups to it; `drive_pins` then drives before the active edge and `sample_pins` samples at the active edge (omit `settle_ps`). Parameterized modules use the matching Graph boundary; change the authored parameter defaults and elaborate again in a separate workspace for a different specialization.

## 5. Optional mapped characterization (no placement or routing)

Install and configure an existing supported technology such as Nangate45 before continuing. Use the existing PDK and native tool setup. Each operation is explicit; inspect the authored settings before validation and the result after execution.

```bash
fx pdk --setup --name nangate45 --ws "$WS" --isolated
fx pdk --validate --ws "$WS" --isolated
for action in setup validate run; do
    fx syn --"$action" --itf direct --ws "$WS" --isolated
done
for stage in sta power_estimate; do
    for action in setup validate run; do
        fx "$stage" --"$action" --stage post_syn --itf direct --ws "$WS" --isolated
    done
    fx "$stage" --show --stage post_syn --itf direct --ws "$WS" --isolated
done
for stage in gls power_analysis; do
    for action in setup validate run; do
        fx "$stage" --"$action" --stage post_syn --itf direct --test test_basic --ws "$WS" --isolated
    done
    fx "$stage" --show --stage post_syn --itf direct --test test_basic --ws "$WS" --isolated
done
```

Synthesis uses logical mapping only in `direct`. GLS reuses the same checked scenario on the mapped netlist; power analysis consumes its recorded gate-level VCD, not an unmapped RTL trace. Vectorless power is an assumption-based estimate. Inspect timing diagnostics, annotation coverage, activity window and model limitations. Do not equate these early results with post-layout signoff.

Keep the original top in a separate source unit from helper declarations needed by the TB during GLS. This lab uses a single self-contained module. There is no `direct` qualification bus variant, physical implementation, EQY or aggregate signoff scope; the ordinary IP flow is unchanged. For a second module create a new workspace, rather than overwriting evidence for this one.
