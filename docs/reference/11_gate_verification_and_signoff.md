<a name="gate-verification-and-signoff"></a>

# 🛡️ Gate verification and signoff

[📚 Documentation](../readme.md) · [📖 Reference](readme.md)

*Gate simulation · Equivalence · Scoped signoff*

**🎯 At a glance.** Check the behavior and equivalence of a selected implementation and review independent analysis results.

**🎓 Learning objectives.** Distinguish gate simulation from equivalence proof; inspect workload activity and netlist provenance; interpret signoff without confusing it with final technology signoff.

## 🧭 In this chapter

- [🛡️ GLS](#gls)
  - [Compilation benchmark](#compilation-benchmark)
  - [Gate activity tracing](#gate-activity-tracing)
  - [Authored GLS settings](#authored-gls-settings)
- [🛡️ EQY](#eqy)
  - [Authored EQY settings](#authored-eqy-settings)
- [🛡️ Signoff](#signoff)
  - [Analysis guides and source ownership](#analysis-guides-and-source-ownership)
  - [Result interpretation](#result-interpretation)
  - [Remaining limitations](#remaining-limitations)
  - [Explicit gate verification exercise](#explicit-gate-verification-exercise)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **GLS** | Run an authored workload on the selected gate-level netlist. |
| **EQY** | Prove the selected abstraction relationship under the native proof contract. |
| **Signoff** | Read the independent analysis results for the selected scope; do not infer missing checks. |

> [!IMPORTANT]
> Each operation has its own inputs, result and acceptance boundary. Follow the actual lifecycle and inspect Evidence; the map does not imply automatic execution or qualification.

Read [the independent analysis lifecycle](10_timing_and_power.md#independent-analysis-lifecycle)
for the common settings, scope, Evidence and attempt contract. GLS and EQY
are different checks: simulation samples actual workload behavior; equivalence
proves the selected abstraction relationship within the native proof contract.
Neither substitutes for timing closure or physical signoff.

```mermaid
flowchart TD
    R[Specialized RTL] --> E[Post-SYN EQY]
    S[Mapped netlist] --> E
    S --> G[Post-SYN GLS]
    S --> Q[Post-IMPL EQY]
    I[Implemented netlist] --> Q
    I --> H[Post-IMPL GLS]
    G --> P[Workload power]
    H --> P2[Post-IMPL workload power]
```

<a name="gls"></a>

## 🛡️ GLS

`GlsTask` consumes the selected mapped or routed netlist, functional cell
models and the already accepted RTL DV harness and Scenario. Use the
[common lifecycle](10_timing_and_power.md#independent-analysis-lifecycle) with `fx gls --stage post_syn --itf tlul
--test smoke`. The synthesized parameters must match the authored Scenario.
The optional Liberty cell-model generation script belongs to GLS. The
existing authored DUT wrapper is specialized only at its mapped DUT
instantiation; it is not replaced by a newly fabricated testbench.

GLS reports compilation and simulation separately using the pinned Cocotb
Verilator Makefile's `Vtop` and results XML targets. Compilation uses the
shared `FLEXSOC_JOBS` CPU budget and records `compile.log` and `sim.log`.
The authored settings select `build_profile` (`balanced` by default):

| Profile | Verilator generated fast C++ | Intended use |
|---|---|---|
| `fast_build` | `OPT_FAST=-O0` | Short smoke tests and rapid iteration |
| `balanced` | `OPT_FAST=-O1` | General development |
| `fast_sim` | `OPT_FAST=-O2` | Long simulations, after benchmarking |

`OPT_SLOW=-O0` is explicit in every profile; runtime library options retain
Verilator defaults. The profile does not change RTL, test assertions, VCD
scope, or tracing options. Seed-only existing settings resolve to `balanced`
without an implicit file edit. Edit `settings.json`, validate, and use
`--run --new-attempt` to benchmark a different profile. QoR records the
requested profile and Make variables; inspect `compile.log` to verify the
native compiler invocation. Native speedups depend on the design and toolchain.
See [Verilator benchmarking and optimization](https://verilator.org/guide/latest/simulating.html).

The complete successful workload Result remains eligible for `--reuse`;
compiled executable reuse across distinct workloads is not yet a contract.
GLS records executed/failed checks, JUnit case count and the actual VCD
window; zero-delay GLS is not a timing simulation. The workload and stage
remain distinct Evidence scopes. Compiled reuse across different workloads
and SDF back-annotation are not implemented.

### Compilation benchmark

Use `fx gls --show` (or `--show --json`) to inspect measured compilation and
simulation times for preserved numeric attempts. The history is operational
telemetry, not a second Evidence store. Unavailable or ambiguous measurements
remain unknown; old logs from a relocated workspace may not match.

Benchmark one workspace and workload at a time: hold the netlist, cell models,
DV inputs, seed, toolchain, tracing and `FLEXSOC_JOBS` constant. Set
`build_profile` successively to `fast_build`, `balanced` and `fast_sim` in the
same GLS settings file, run `fx gls --validate` and
`fx gls --run --new-attempt` after each change. Check PASS, executed checks,
VCD window and compile options for every attempt. Keep the final selected
profile accepted and renew dependent Power Analysis and Fusion explicitly.
Do not benchmark in a workspace whose current GLS Evidence must be preserved.
Build-written bytes describe the measured invocation, not physical disk usage.
The pinned Verilator summary also exposes elaboration, conversion, internal
build and generated C++ file count. `Remaining Make` is the measured compile
invocation minus the reported Verilator wall time, when both are available.
It includes external C++ compilation, linking and Make overhead; it is not
an independently measured linker or compiler time. Multiple native summaries
are ambiguous. See the [Verilation summary report](https://verilator.org/guide/latest/verilating.html#verilation-summary-report).

### Gate activity tracing

The VCD harness enables `--trace-underscore` because Yosys/ABC mapped netlists
frequently use underscore-prefixed instance names. The normal RTL FST path
is unchanged. An older accepted Makefile without this option must be updated
and validated explicitly before a new GLS run; the producer never overwrites
authored testbench sources. `trace_underscore_requested` describes the policy,
not the actual observed pin coverage.

Check the compile log, VCD declarations
and OpenSTA annotation in `fx power_analysis --show`. The native impact on
build time, waveform size and annotation must be measured, not assumed.
See [Verilator trace options](https://verilator.org/guide/latest/exe_verilator.html#cmdoption-trace-underscore).

### Authored GLS settings

```json
{"seed": 1, "build_profile": "balanced"}
```

Seed is a positive integer; the build profile must be one of the three above.

<a name="eqy"></a>

## 🛡️ EQY

Use `fx eqy --stage post_syn --itf tlul` with the explicit actions from the
[common lifecycle](10_timing_and_power.md#independent-analysis-lifecycle). `EqyTask` renders the EQY configuration and
cell-library input commands from its own templates. It does not run synthesis.

EQY uses the specialized RTL versus mapped netlist, then mapped versus routed
netlist. Its settings are `proof_depth` (default 5), `proof_timeout` (300 s
wall time for GNU timeout, plus five seconds termination grace), and
`partition_timeout` (30 s). One EQY job by default and one SBY/Bitwuzla strategy are used.
The native partition inventory, proven/failed/unproven counts, recorded status
per partition and elapsed wall time are retained, even for an incomplete run.
An incomplete or timed-out proof is not a PASS or evidence of inequivalence.
Limits bound runtime but not peak memory or proof complexity.

EQY uses the independent `FLEXSOC_FORMAL_JOBS` budget (default one), in
addition to the wall-clock and partition limits. Formal RTL DV and netlist
equivalence are distinct activities. Deferring EQY is not a proof.

### Authored EQY settings

```json
{"proof_depth": 5, "proof_timeout": 300, "partition_timeout": 30}
```

All three fields are positive integers. A proof PASS requires the native PASS marker, a nonempty partition inventory and every partition proven.

<a name="signoff"></a>

## 🛡️ Signoff

The same native engines support `post_syn` (mapped netlist and accepted SDC)
and `post_impl` (implemented netlist, final SDC and extracted SPEF). Each
public analysis owns its settings, Evidence, attempts and read-only views.
The runner defines ordering; no Task invokes another analysis implicitly.

```bash
fx sta -h
fx sta --setup --stage post_syn --itf tlul
# Edit signoff/post_syn/tlul/sta/settings.json if needed.
fx sta --validate --stage post_syn --itf tlul
fx sta --run --stage post_syn --itf tlul
fx sta --show --stage post_syn --itf tlul
fx sta --show --stage post_syn --itf tlul --log
```

Use the same lifecycle for the other analyses, and repeat with
`--stage post_impl` after implementation. Liberty and corners come from the
accepted [PDK](08_technology_and_synthesis.md#pdk).

| Command | Native producer | Result |
| --- | --- | --- |
| `fx sta` | OpenSTA | Setup/hold, WNS/TNS, constraint diagnostics; optional SDF |
| `fx power_estimate` | OpenSTA | Vectorless internal/switching/leakage estimates |
| `fx gls` | Verilator + Cocotb | One zero-delay workload, JUnit, VCD |
| `fx power_analysis` | OpenSTA | Gate VCD-based power and annotation percentage |
| `fx fusion` | Recorded STA and Power Analysis | Exact instance identity correlation; no external tool |
| `fx eqy` | EQY / Yosys | Native proof marker and partition diagnostics |

`fx gls` defaults to the authored `smoke` Scenario. Select another workload
with `--test NAME`. The same explicit workload selector is accepted by
`power_analysis`, `fusion` and the read-only signoff summary. An omitted test uses the remembered workspace selection in interactive mode
(default `smoke` when no preference exists). `--isolated` uses the declared
default unless explicitly overridden. The Scenario
parameters must match the synthesized specialization; its authored RTL DV
Evidence must be accepted. Power Analysis and Fusion require a current passing
GLS result for the selected workload. Fusion requires current constrained
STA and current Power Analysis at the same setup corner and physical context.
It reads sealed native path JSON and leaf-instance power rows; it does not
run OpenSTA or any other tool.

```bash
fx gls --setup --stage post_syn --itf tlul --test latency
fx gls --validate --stage post_syn --itf tlul --test latency
fx gls --run --stage post_syn --itf tlul --test latency
fx signoff --summary --stage post_syn --itf tlul --test latency
```

`fx signoff` is read-only and has no production actions. It aggregates
independent records. `COMPLETE` requires current verified STA/GLS PASS and
all three power/correlation results GENERATED. EQY is optional only when no
execution exists; a recorded failure, stale or corrupt proof is not waived.
`COMPLETE` is not a qualified level. Use `fx qualify --run --level L3` for an
explicit post-SYN attestation. Pre-CTS hold violations are reported as
`ADVISORY` and do not lower the aggregate STA status; post-implementation
setup/hold violations fail. Other constraint and electrical reviews remain visible. Power measurements do not certify an unspecified budget. Review actual
annotation coverage and paths.

The settings for each analysis live in
`signoff/<stage>/<interface>/<analysis>/settings.json`. GLS, Power Analysis
and Fusion add `<test>/` before `settings.json`. Attempts are numeric and
stage/workload-specific. Explicit `--run` replaces the current numeric attempt;
`--new-attempt` keeps it and creates the next number; `--reuse` reuses a matching current verified PASS, GENERATED or REVIEW result or executes otherwise. Historical hash-named directories
are not deleted. The runner explicitly uses `--reuse`. Old aggregate settings
and records are not relabeled: use the new setup commands, review any custom
values, and validate them explicitly.

### Analysis guides and source ownership

| Analysis | Public types | Guide |
| --- | --- | --- |
| STA | `StaRequest`, `StaResult`, `StaTask`, `StaAPI` | [Timing](10_timing_and_power.md#sta) |
| Power Estimate | `PowerEstimateRequest`, `PowerEstimateResult`, `PowerEstimateTask`, `PowerEstimateAPI` | [Vectorless power](10_timing_and_power.md#power-estimate) |
| GLS | `GlsRequest`, `GlsResult`, `GlsTask`, `GlsAPI` | [Gate simulation](#gls) |
| Power Analysis | `PowerAnalysisRequest`, `PowerAnalysisResult`, `PowerAnalysisTask`, `PowerAnalysisAPI` | [Activity power](10_timing_and_power.md#power-analysis) |
| Fusion | `FusionRequest`, `FusionResult`, `FusionTask`, `FusionAPI` | [Correlation](10_timing_and_power.md#fusion) |
| EQY | `EqyRequest`, `EqyResult`, `EqyTask`, `EqyAPI` | [Equivalence](#eqy) |

Each analysis has its own `tasks/signoff/<analysis>/<analysis>.py` and
`api/signoff/<analysis>/api.py`. Import the concrete API and request from
`flexsoc.api.signoff.<analysis>`. `SignoffRequest`, `SignoffResult` and
`SignoffTask` are only the read-only aggregate contract; no generic request
selects a native producer. The shared `tasks/core/asic.py` lifecycle and
`tasks/signoff/common.py` preserve the existing Evidence mechanism. OpenSTA
context, invocation and power parsing are shared where actually consumed.
Native analysis scripts live in `templates/signoff/<analysis>/`; the common
OpenSTA header, link/constraint setup, routed context and completion marker
live in `templates/signoff/opensta/`. Fusion has no external script or
synthetic template. The same renderer and public commands are preserved.

### Result interpretation

Each completed analysis records `qor.json` in its attempt directory. `--show`
prints a compact table; `--json` exposes the recorded quantities and identities.
Power uses watts, VCD duration uses seconds, and estimated trace-window energy
uses joules. Measurement success is not a qualification decision.

`fx signoff --show --stage post_impl --itf tlul` displays a timing comparison
only for current verified constrained pre/post results at matching corners.
The comparison reflects ideal versus propagated/extracted models, not identical
physical constraints. It does not rerun STA. Missing metrics are not zero.

### Remaining limitations

GLS currently does not share compiled netlists across different workload
attempts. Legacy reset normalization, temporal GLS, multi-mode corner closure,
hard-macro signoff and foundry-level physical signoff remain
outside this iteration. See the [complete IP workflow](../development/02_testing_and_regression.md#asic-ip-workflow-through-post-implementation-analysis).

### Explicit gate verification exercise

Use the selected TL-UL candidate workspace, with accepted DV inputs and a
Scenario whose parameters match synthesis. For example, with smoke selected:

```bash
fx gls --setup --stage post_syn --itf tlul --test smoke --isolated
fx gls --validate --stage post_syn --itf tlul --test smoke --isolated
fx gls --run --stage post_syn --itf tlul --test smoke --new-attempt --isolated
fx gls --show --stage post_syn --itf tlul --test smoke --json --isolated
fx eqy --setup --stage post_syn --itf tlul --isolated
fx eqy --validate --stage post_syn --itf tlul --isolated
fx eqy --run --stage post_syn --itf tlul --new-attempt --isolated
fx eqy --show --stage post_syn --itf tlul --json --isolated
```

For GLS, review actual executed checks and JUnit results, compile and simulation
logs, VCD scope and time window. For EQY, inspect the native log, partition
inventory, proof states and timeout diagnostics.

A missing proof is not a
passing proof; a timeout is not proof of inequivalence. These commands do not
launch power analysis. Execute the independent producers in the timing and
power chapter before inspecting the aggregate:

```bash
fx signoff --summary --stage post_syn --itf tlul --test smoke --isolated
fx signoff --show --stage post_syn --itf tlul --test smoke --json --isolated
```

The aggregate returns FAIL for failed, blocked or timed-out required analyses;
NOT_RUN for entirely absent records; COMPLETE for the exact expected current
verified outcomes; otherwise PARTIAL. The read action does not itself rerun
any native tool. Repeat the explicit gate steps for post_impl only after
implementation exists. A zero-delay GLS result cannot demonstrate hold,
setup, clock tree or SDF timing behavior.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why can passing GLS miss an equivalence failure?
2. What must match when replaying an RTL workload on a mapped netlist?
3. What changes between post-synthesis and post-implementation analyses?
4. Why does a successful scoped signoff review not establish final physical signoff?

[↑ Return to the chapter index](readme.md)
