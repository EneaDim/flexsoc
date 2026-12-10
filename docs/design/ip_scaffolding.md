# 🛠️ Authored IP structure: Single, Multi and Ethernet

FlexSoC generates **editable examples**, not a second verification framework. The
Single and Multi profiles show the same responsibilities with different clocks,
interfaces and algorithms. The Ethernet fixture demonstrates the same source
layout for a different protocol; the actual MAC Core and its submodules are
retained within the fixture itself, without the old bus-specific packaging.

## Canonical source tree

```text
spec/
  cds.md                 # Context, interfaces and assumptions
  tds.md                 # Architecture and design decisions
  requirements.yaml      # Traceable requirements
  testplan.yaml          # Verification cases and coverage intent
design/
  model/<top>_model.py   # Transaction-level ReferenceModel
  rtl/ip/core/<top>_core.sv  # Authored core or explicit upstream source reference
  rtl/csr/               # Authored CSR definitions; RegGen is upstream
dv/
  model/scenarios/<test>.py  # Independent known-answer Model cases
  model/<top>_model_tests.py  # Explicit test_* functions, real pytest
  rtl/functional/scenarios/<test>.py  # RTL scenario body per named test
  rtl/functional/scenarios/common.py # Optional authored shared helpers
```

Actual paths under `design/rtl/` and per-interface Cocotb output depend on the
established FlexSoC stage layout. Do not confuse the authored Core with the
generated CSR wrappers or bus-specific Top.

## Responsibilities and naming

| Layer | Common pattern | Design-specific content |
| --- | --- | --- |
| Spec | Four documents and stable requirement IDs | Clock/PHY/software contract |
| Model | `ReferenceModel`, configuration and typed transactions | Arithmetic or frame behavior |
| Model Scenarios | `scenarios/<test>.py`, deterministic known answers | DSP samples or Ethernet frames |
| Model Tests | `<top>_model_tests.py`, explicit `test_*` | Independent assertions |
| RTL Core | `<top>_core.sv` in `design/rtl/ip/core/` | Real synthesizable datapath and status |
| RTL Scenarios | `scenarios/<test>.py`: authored `build()` per case | Runtime CSR, handshake, traffic, timing |
| RTL Tests | `--list`, `--show --interfaces`, `--test` | Discover and validate Python Scenario objects |
| TB | Cocotb `tb.py`, drivers, monitors, scoreboard | Validated Config/Slang/CSR binding |

`Scenario` (RTL) and Model cases are ordinary authored Python data types. Their *fields*
may differ by protocol; forcing a packet to look like an integer DSP sample is
not standardization. A common source layout, explicit ownership, deterministic
catalogues and CLI semantics are the invariant.

### Model vs. RTL expected values

For Model Tests, each `scenarios/<test>.py` contains independent known-answer expectations.
For RTL Tests, an authored scenario may use the Python reference model to
*predict* outputs when building the Python scenario. That is not an independent
Model-vs-RTL cross-check and must not be reported as one. Cocotb executes
the authored scenario against the DUT that it actually simulates.

### Authoring a long scenario

Use ordinary Python loops and helpers in `dv/rtl/functional/scenarios/<test>.py`.
For example, a deterministic generator may create 100,000 transactions without
100,000 handwritten lines. Discovery and read-only views do not execute
scenario modules. `fx rtest --validate` builds authored scenarios;
`fx rtest --run` executes accepted, fresh scenarios using Cocotb.
See the [scenario tutorial](../dv/rtl/functional/scenario_tutorial.md).

### Adding another IP

1. Copy the *shape* of this source tree, not the Demo DSP arithmetic.
2. Define true interfaces, clock/reset domains, CSR windows and requirements.
3. Implement a behavioral oracle and independent Model known-answer tests.
4. Implement RTL Core and protocol-specific scenario data.
5. Validate the physical mapping with Config/Slang and RegGen.
6. Run Unit, real Integration and E2E gates. No mock RegGen, Slang or simulator;
   report an unavailable tool as SKIP and an unimplemented DUT as NOT_RUN.

### Ethernet status

`tests/fixtures/ethernet/` includes authored Spec, a functional packet Model,
Model Tests, actual MAC RTL Core with seven submodules, authored CSR HJSON,
and separate RTL Scenarios/Tests. It does not retain the old bus-specific
packaging or hand-authored Top. The RTL test scenarios remain NOT_RUN until
a generated Ethernet Top and real PHY/clock/CSR Cocotb binding have executed
real checks; Model-level PASS is not RTL qualification.

## Tests we maintain

Unit: domain logic, parsing and validation. Integration: actual stage lifecycle
and real CLI/API/Executor/Task/Result evidence. E2E: full supported flows for
Single, Multi and Ethernet. Do not add tests whose only purpose is to assert a
patch number, template filename or that a refactoring happened. Preserve
behavioral regression tests even when the implementation moves.

## Scenario packages (Python)

Both Model and RTL now keep editable scenario bodies in `scenarios/<test>.py`;
`scenarios/common.py` holds shared value types and helpers. RTL discovery
uses the top-level `build()` contract; no separate catalogue is needed. `fx mtest` and
`fx rtest` include every scenario source in SHA-256 Evidence so editing a
case invalidates the accepted group. Python Model cases continue to execute
directly under pytest. The RTL runtime executes these authored Python scenarios directly in Cocotb.
Real simulator execution is a separate gate and cannot be inferred from Unit tests.
