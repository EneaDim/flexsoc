# Signoff (`fx signoff`)

One set of native analysis engines serves two explicit netlist abstractions.
`post_syn` consumes the mapped netlist and accepted SDC; `post_impl` consumes
the implemented netlist, final SDC and extracted SPEF. No producer runs implicitly.

```bash
fx signoff -h
fx signoff --setup --stage post_syn --itf tlul
# Edit signoff/post_syn/tlul/settings.json (workload and analysis controls).
fx signoff --validate --stage post_syn --itf tlul
fx signoff --run --stage post_syn --itf tlul
fx signoff --show --stage post_syn --itf tlul
```

Repeat with `--stage post_impl` after implementation. Liberty and setup/hold
corners come from the accepted [PDK](../core/pdk/readme.md). Select an
accepted Scenario name and seed, proof depth,
and vectorless activity/duty assumptions. The Scenario parameters must match
the synthesized specialization. See [the complete IP workflow](../e2e/ip/asic.md).

| Analysis (`--analysis`) | Native producer | Result |
| --- | --- | --- |
| `sta` | OpenSTA | Setup/hold reports, WNS/TNS, constraint diagnostics and SDF |
| `power_estimate` | OpenSTA | Vectorless internal/switching/leakage estimates |
| `gls` | Verilator + existing Cocotb Scenario | Zero-delay workload checks, JUnit, VCD |
| `power_analysis` | OpenSTA | Gate VCD-based power and actual annotation percentage |
| `fusion` | OpenSTA + correlation | Timing paths and matched instance power |
| `eqy` | EQY / Yosys | Passing proof marker and partition diagnostics |

Default `--run` executes the six analyses in the order shown above. A failed
analysis does not stop independent analyses. Power Analysis and Fusion require
a current passing GLS result; otherwise they report `BLOCKED`. The overall
command exits nonzero if any requested analysis fails or is blocked. Run a
single analysis in any technically valid order with `--analysis NAME`. Results are recorded independently under `signoff/<stage>/<interface>`.
Repeat `--run` to reuse current passing/generated records. Summary/Show are
read-only. `COMPLETE` means recorded analyses finished, not a qualified level.
`REVIEW` for pre-CTS hold violations is advisory; post-implementation setup
and hold violations fail. Missing constraints, missing artifacts, failed
proofs and failed scoreboard checks are errors. Power reports do not certify
an unspecified power budget. Review the annotation coverage and actual paths.

Current scope: zero-delay functional GLS only (functional Verilog cell models,
or Yosys Liberty-derived models); SDF is produced but not back-annotated.
EQY uses the specialized RTL versus mapped netlist, then mapped versus routed
netlist. The default proof depth is 5, with one EQY job and one SBY/Bitwuzla
strategy, limited to 300 seconds per partition. The setting `proof_depth` is
editable; an existing setting of 20 is not silently changed. Non-passing native
proof markers and partition statuses are diagnostic, not proof of inequivalence.
The legacy reset normalization is not ported. No multi-mode corner
closure, hard-macro signoff, physical signoff or foundry certification is claimed.
L3/L4 Qualification and Package policies are not changed in this iteration.
