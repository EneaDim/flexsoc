# 📦 RTL packaging contract

An IP version is one qualified release, not a separate release for each bus.
The manifest identifies the exact logical files and the qualified interface
scope. Alternative top-level RTL views must not be compiled together.

## Logical workspace layout

```text
spec/                         # Authored specification and requirements
design/
  model/                      # Reference model
  rtl/
    csr/                      # Authored register map and generated collateral
    core/                     # Shared authored functional RTL
    interfaces/<itf>/         # Selected top, filelist, graph and constraints
dv/                           # Model and RTL verification sources and results
.flexsoc/                     # Config, Evidence, Trace and Qualification
```

Only files included in the qualification inventory are published. The CSR
register map describes offsets, fields and register semantics; the SoC
composition owns absolute address mapping. The shared core is not duplicated
for different register transports. Each interface has its own generated top,
source closure and verification results. External dependencies are tracked
by their fingerprints rather than silently copied into every IP.

## Physical release storage

New releases keep the manifest, qualification metadata and distribution
notices directly accessible. The remaining logical files are stored in one
lossless ZIP payload. Package Load reconstructs the logical workspace; SoC
Import verifies the release and restores only the selected integration
closure. Historical directory releases remain readable. See the
[Package guide](../../core/package/readme.md) for save, load and explicit conversion,
and the [SoC guide](../soc/readme.md) for composition and import.
