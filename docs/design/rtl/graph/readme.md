# 🕸️ RTL graph — elaborated interface hierarchy

`fx graph` consumes one **already CLEAN filelist** and invokes Slang to
elaborate that interface's top. The same native invocation emits a temporary CST
for symbolic boundary declarations. It records the raw AST and a compact structural
boundary index, without duplicating the RTL source tree.

```bash
fx graph --run --itf reg_iface
fx graph --summary --itf reg_iface
fx graph --show --itf reg_iface
fx graph --show --json --itf reg_iface
fx graph --validate --itf reg_iface
```

TL-UL, AXI-Lite and AXI Full use the identical workflow for IP or SoC.
Set `fx config --itf <interface>` once to omit repeated interface flags.
`--force` on `--run` replaces only this graph. `--ws RUN` overrides the run
selection, and `--project-root` selects the repository's vendor dependencies.

Outputs live in `RUN/design/rtl/interfaces/<itf>/graph/`: `ast.json`,
`graph.json`, `slang.log`. Graph Evidence lives at
`RUN/.flexsoc/evidence/design/rtl/graph/<itf>/`.

`--show`, `--summary` and `--validate` are **read-only**; only `--run` invokes
Slang. A changed filelist/source yields `STALE`, missing output yields
`MISSING`, and changed AST bytes yield `CORRUPT`. The boundary index reports
elaborated ports, instances, sequential events, and unresolved associations
where supported by the Slang AST analysis. Symbolic port types, unpacked
dimensions, module parameters and imports are normalized from the CST and joined
to the AST port inventory; the CST itself is not published. Unsupported symbolic
boundaries retain structural observations and an explicit boundary diagnostic,
not a guessed scaffold. Historical indices remain readable.

**Limitations:** boundary roles and inferred clock/reset events do not
constitute CDC/RDC, lint, formal or SDC sign-off. These analyses belong to
later Design RTL/DV RTL stages and must be evaluated against the selected
interface and complete technical results.

Reading clock/reset intent never triggers re-elaboration: Graph consumes the
actual Filelist, while SDC and TB share clock/reset reconciliation against the
observed ports and events. Current Filelist and Evidence freshness rules still
apply after Config changes. Neither reruns Slang for the bare DUT. TB validation elaborates its
separate wrapper top against the current Filelist.

The full raw AST is retained with Slang instance caching disabled for
structural fidelity. Hashing uses bounded blocks and the AST object is
released after indexing. Large SoC elaborations may still require substantial
RAM; resource exhaustion is an analysis failure, not a coverage claim.

For the structural index, I/O cones and inference limits, see [Graph analysis](analysis.md).
