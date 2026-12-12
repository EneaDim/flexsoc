# Engineering reference

Read the [fundamentals](../readme.md) before selecting a technical domain.
A reference chapter describes the actual inputs, operations, native tools,
outputs and limitations of the owning stage. The [tutorials](../tutorials/readme.md)
show how to combine those operations on a complete project.

```mermaid
flowchart LR
    C[Intent and Config] --> A[Authored design]
    A --> V[Verification]
    V --> R[Scoped release]
    E[Evidence] --- A
    E --- V
    E --- R
```

## Reference chapters

1. [Lifecycle and Evidence](01_lifecycle_and_evidence.md)
2. [Specification](02_specification.md)
3. [Reference model and Model Tests](03_model_and_model_tests.md)
4. [RTL design, register integration and structural elaboration](04_rtl_design.md)
5. [Structural verification: Lint, CDC and RDC](05_structural_verification.md)
6. [Functional verification: TB, RTL Tests and Coverage](06_functional_verification.md)
7. [Formal verification](07_formal_verification.md)
8. [Technology, synthesis and PPA exploration](08_technology_and_synthesis.md)
9. [Physical implementation](09_physical_implementation.md)
10. [Timing and power](10_timing_and_power.md)
11. [Gate verification and signoff](11_gate_verification_and_signoff.md)
12. [Trace, qualification, release and reporting](12_trace_qualification_release_and_reporting.md)
13. [SoC integration](13_soc_integration.md)

The [documentation index](../readme.md) provides navigation. The numbered reference owns technical contracts; tutorials own complete worked sequences; [development](../development/readme.md) owns framework internals and testing. Link directly to the owning chapter or section.

## Upstream references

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
