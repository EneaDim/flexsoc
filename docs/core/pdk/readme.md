# Technology selection (`fx pdk`)

Select one digital technology for the ASIC stages. RTL and its verification
remain independent of PDK installation. No synthesis, implementation or
signoff command installs technology files implicitly.

## Locate the installation

Set `ORFS_ROOT` to an existing OpenROAD-flow-scripts installation containing
`flow/Makefile` and the selected `flow/platforms/<platform>` directory.
The deployment image already sets this variable; on a host, use its actual
installation path. For example, on WSL:

```bash
export ORFS_ROOT="$HOME/OpenROAD-flow-scripts"
fx pdk --list
fx pdk --show --name nangate45
```

Optional authored functional cell models can be selected by root-relative
references such as `PDK_ROOT:models/cells.v` or `ORFS_ROOT:flow/platforms/.../cells.v`.
Set `PDK_ROOT` only if a `PDK_ROOT:` reference is used. Absolute filenames,
relative traversal and unknown corner names are rejected. Tool executables
are resolved via PATH, independently of PDK location.

| PDK | ORFS platform | Configured Liberty corners | Status |
| --- | --- | --- | --- |
| `nangate45` | nangate45 | typical | Academic reference, first native bring-up |
| `sky130` | sky130hd | typical | Open PDK preview, native E2E pending |
| `ihp-sg13g2` | ihp-sg13g2 | typical, slow, fast | Open PDK preview, native E2E pending |
| `gf180mcu` | gf180 | none | Catalogue only; multi-library mapping not ported |
| `asap7` | asap7 | none | Catalogue only; predictive technology |

Catalogue availability means required default views exist, not qualification.
The configured paths and standard-cell identities follow the ORFS platform
configuration at the revision pinned in `deploy/runtime.lock`. No guessed
corner or silent typical substitution is permitted.

To fetch an ORFS source/platform bundle into a **new** installation, use a
full commit. This does not build tools or install a separate foundry/Ciel PDK.
Never fetch over an existing installation. For example:

```bash
# Only when a new source installation is required:
export ORFS_ROOT="$HOME/flexsoc-orfs-source"
fx pdk --fetch --name nangate45 --revision 6101364b2d7909dd797e1e3e7f80695401cfa4e4
```

The fetch verifies the exact checked-out commit and required views before
publishing the directory. Host tools and their own version pins remain the
responsibility of the toolchain installation.

## Select, validate and inspect

In an initialized workspace:

```bash
fx pdk -h
fx pdk --setup --name nangate45
fx pdk --validate
fx pdk --summary
fx pdk --show --json
```

`pdk/settings.json` is authored. Setup preserves it. Example:

```json
{
  "pdk": "nangate45",
  "library": "NangateOpenCellLibrary",
  "mapping_corner": "typical",
  "setup_corner": "typical",
  "hold_corner": "typical",
  "cell_models": []
}
```

The catalogue owns the technology-specific driving, tie and buffer cells.
An empty `cell_models` list uses the existing Liberty-derived functional
models where supported. Explicit models must be complete inputs for the
selected technology. Validation checks required Liberty/LEF/GDS/RC views,
records hashes of the selected platform and native ORFS flow files, and
seals the selection and `pdk/views.json` through the shared Evidence store.
It records the observed source revision from a normal Git checkout or the
frozen toolchain's ORFS provenance marker, if available. A missing revision
is reported as null, not inferred. This validates inputs and content identity;
it is not a native library correctness or physical signoff test.

The inventory uses logical root-relative names, not host-specific paths.
Changing a view or source inventory makes PDK inspection and downstream ASIC
results stale. An identical installation at a different root can have the
same accepted PDK identity. Native attempts retain absolute execution paths
and require new execution on relocation, even if the old root still exists.
Do not edit `views.json` or native attempt files. Review changes and explicitly
validate new inputs before running downstream stages again. A plain shared
Evidence inspection checks the sealed workspace manifest; `fx pdk --show`
also compares the current external bytes.

Synthesis and Signoff use the same mapping and selected setup/hold corners.
Physical implementation uses the same mapped library and selected ORFS
corners. Stage settings contain only their own optimization, geometry or
workload options. See [the full ASIC example](../../e2e/ip/asic.md).

## Migrate a workspace created before centralized PDK selection

Existing L1/L2 artifacts and native logs can be retained. Do not remove the
workspace. Move technology intent to `pdk/settings.json`, check catalogue
cells, then remove only obsolete technology fields from the old stage
settings. The following explicit migration is for the default Nangate45
workspace only; inspect any customized values before proceeding.

```bash
export FLEXSOC_WS="$HOME/flexsoc-workspaces/single-asic"
export ORFS_ROOT="$HOME/OpenROAD-flow-scripts"
fx pdk --setup --name nangate45
fx pdk --validate
```

Back up the old `synthesis/tlul/settings.json`, or `syn/tlul/settings.json` in
a newer workspace. Follow the [ASIC migration guide](../../e2e/ip/asic.md) for
the directory name change. Preserve `profile`, `repair_jobs`,
and `parameters`, and remove `technology`, `driving_cell`, `tie_hi`, `tie_lo`,
and `min_buffer` after confirming they match the selected catalogue. If
Signoff settings already exist, back them up, preserve `test`, `seed`,
`proof_depth`, `activity`, and `duty`, and remove `corners`, `setup_corner`,
and `hold_corner` after transferring their intent to the PDK selection.
Revalidate each edited stage. No automatic migration or old-schema fallback
is provided. Resume the same runner command with `--pdk nangate45`.

The pinned Yosys 0.69 includes `read_slang` directly. Do not use `-m slang`:

```bash
yosys -p 'slang_version; help read_slang'
```

If the installed executable lacks the frontend, correct that installation;
do not silently choose another RTL frontend.
