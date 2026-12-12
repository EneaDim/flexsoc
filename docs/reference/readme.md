<a name="engineering-reference"></a>

# 📖 Engineering reference

**The technical handbook for FlexSoC's independent engineering operations.**

Use the reference to understand why a stage exists, what it consumes, how to invoke it, what it produces and how to interpret the result. Read the [fundamentals](../readme.md) first if you are new to FlexSoC; use the [tutorials](../tutorials/readme.md) for complete worked projects.

```mermaid
flowchart LR
    C[Intent and Config] --> A[Authored design]
    A --> V[Verification]
    V --> R[Scoped release]
    E[Evidence] --- A
    E --- V
    E --- R
```

Arrows indicate engineering relationships, not automatic stage execution.

<a name="reference-chapters"></a>

## 🧭 Reference chapters

### 📝 Foundations and design

| Chapter | Engineering focus |
| --- | --- |
| [01. Lifecycle and Evidence](01_lifecycle_and_evidence.md) | Explicit operations, provenance, freshness and integrity. |
| [02. Specification](02_specification.md) | Product intent, measurable requirements and test allocation. |
| [03. Reference model and Model Tests](03_model_and_model_tests.md) | Independent numerical oracles, scenarios and portable vectors. |
| [04. RTL design, register integration and structural elaboration](04_rtl_design.md) | CSR, FSM, RTL, Filelist, Graph and SDC. |

### 🔍 Verification

| Chapter | Engineering focus |
| --- | --- |
| [05. Structural verification: Lint, CDC and RDC](05_structural_verification.md) | Native diagnostics, clock/reset crossings and review closure. |
| [06. Functional verification: TB, RTL Tests and Coverage](06_functional_verification.md) | Testbench, native simulation, scenarios, waveforms and coverage. |
| [07. Formal verification](07_formal_verification.md) | Properties, assumptions, proofs and bounded results. |

### 🏭 ASIC implementation

| Chapter | Engineering focus |
| --- | --- |
| [08. Technology, synthesis and PPA exploration](08_technology_and_synthesis.md) | Technology views, mapping and candidate comparison. |
| [09. Physical implementation](09_physical_implementation.md) | Floorplanning, placement, CTS and routing. |
| [10. Timing and power](10_timing_and_power.md) | Timing paths, activity and power analysis. |
| [11. Gate verification and signoff](11_gate_verification_and_signoff.md) | Gate-level simulation, equivalence and scoped analyses. |

### 📦 Qualification and system integration

| Chapter | Engineering focus |
| --- | --- |
| [12. Trace, qualification, release and reporting](12_trace_qualification_release_and_reporting.md) | Requirement closure, policy decisions and reusable packages. |
| [13. SoC integration](13_soc_integration.md) | System composition, interfaces, firmware and verification. |

> [!TIP]
> The reference owns technical contracts; tutorials own complete worked sequences; the [development guide](../development/readme.md) owns framework internals and testing. Link directly to the owning chapter or section.

<a name="upstream-references"></a>

## 🔗 Upstream references

These links were checked on 2026-12-12. Upstream documentation may track a
newer release; the installed toolchain lock and actual CLI help determine
available features.

| Topic | Upstream reference |
| --- | --- |
| Verification methodology | [OpenTitan DV methodology](https://opentitan.org/book/doc/contributing/dv/methodology/index.html) |
| Elaboration | [Slang](https://www.sv-lang.com/) |
| Simulation scheduling | [Cocotb timing model](https://docs.cocotb.org/en/stable/timing_model.html) |
| Synthesis optimization | [Berkeley ABC](https://github.com/berkeley-abc/abc) |
| Tracing and compiler options | [Verilator v5.050](https://github.com/verilator/verilator/blob/v5.050/docs/guide/exe_verilator.rst) |
| Formal equivalence | [EQY](https://yosyshq.readthedocs.io/projects/eqy/en/latest/) |
| Physical settings | [ORFS flow variables](https://openroad-flow-scripts.readthedocs.io/en/latest/user/FlowVariables.html) |
| Routing | [Global routing](https://openroad.readthedocs.io/en/latest/main/openroad/grt/README.html), [detailed routing](https://openroad.readthedocs.io/en/latest/main/openroad/drt/README.html) |
| STA and activity-based power | [OpenSTA examples](https://github.com/The-OpenROAD-Project/OpenSTA/blob/master/doc/Examples.md) |
