# ASIC IP workflow through post-implementation analysis

Use the existing authored IP fixtures. Start with `single`, then `fsm`,
`multi`, `uart`, and `ethernet`. This technical E2E is separate from L2 review
and formal L3/L4 release qualification. It stops before physical signoff.

## Run and inspect

Activate the pinned environment and set `ORFS_ROOT` to the installed ORFS
checkout (the container default is `/opt/flexsoc/toolchain/share/orfs`).
The selected technology must contain the actual platform and physical views.
See [PDK selection and relocation](../../core/pdk/readme.md).

```bash
source .venv/bin/activate
fx doctor --show
fx pdk --list
yosys -p 'slang_version; help read_slang'
python scripts/run_ip_flow.py -h
RUN="$HOME/flexsoc-workspaces/single-asic"
python scripts/run_ip_flow.py --profile single --flow asic --pdk nangate45 --itf tlul --run "$RUN"
```

The runner creates a fresh workspace, exercises L1, prepares RTL, SDC and DV,
executes the chosen RTL workload, sets up and accepts the selected PDK in a
new selection, then invokes all four ASIC phases through
`fx`. Signoff runs STA, Power Estimate, GLS, Power Analysis, Fusion, then EQY.
Independent analyses continue after a failure, and Implementation can proceed
with a valid mapped netlist even when post-synthesis signoff fails. The final
runner exit is nonzero if any signoff failed. It does not waive L2 structural reviews or qualify L3/L4. Inspect the
workspace and its `.flexsoc/workflow_summary.json` even if an operation fails.

```bash
fx pdk --show --ws "$RUN" --json
fx syn --show --ws "$RUN" --itf tlul --json
fx signoff --show --ws "$RUN" --stage post_syn --itf tlul --json
fx impl --show --ws "$RUN" --itf tlul --json
fx signoff --show --ws "$RUN" --stage post_impl --itf tlul --json
```

Use the reported artifact paths to inspect the mapped and routed netlists,
ODB, SPEF, timing reports, SDF, GLS VCD and power reports. The reports are
native measurements, not fixed expected values. Open the VCD in a waveform
viewer and inspect the same workload on both netlists.

## Resume after a failure

Inspect the failed stage log, correct its authored inputs if needed and run
its explicit validation. Invoke the same runner command with the same workspace
and workload. Successful current stage/analysis records are reused. Existing
PDK settings are never overwritten or implicitly revalidated. For an older
workspace, follow the explicit migration in the [PDK guide](../../core/pdk/readme.md). For a
failure before RTL/DV prerequisites were accepted, complete those stages using
the public CLI first. The runner does not reauthor an existing workspace.
The [stage guides](../../syn/readme.md) describe recovery and outputs.

## Migrate an existing ASIC workspace

The public command names now also name the workspace directories: `syn/` and
`impl/`. Keep all old outputs and evidence intact; copy only authored settings
into the new paths and validate explicitly. For example, from a PDK-enabled
single-clock workspace:

```bash
export FLEXSOC_WS="$HOME/flexsoc-workspaces/single-asic"
mkdir -p "$FLEXSOC_WS/syn/tlul"
cp -n "$FLEXSOC_WS/synthesis/tlul/settings.json" "$FLEXSOC_WS/syn/tlul/settings.json"
fx syn --validate --itf tlul
```

If an old `implementation/tlul/settings.json` exists, copy it similarly to
`impl/tlul/settings.json` and validate with `fx impl --validate --itf tlul`.
Inspect and edit `signoff/post_syn/tlul/settings.json` (`proof_depth: 5` for the
new default), then explicitly validate. Do not move or relabel recorded
netlists or evidence; one synthesis rerun is necessary because the producer
and template identities changed. L1/L2 and PDK need not be recreated.

## Native regression

```bash
python -m pytest -v -rs -s --require-eda tests/e2e/ip/asic -k "single and nangate45"
python -m pytest -v -rs -s --require-eda tests/e2e/ip/asic
```

The test checks actual outputs, proof and scoreboard results, timing status,
activity annotation, fusion matches and unchanged evidence on repeat execution.
No missing native tool counts as a pass. Physical signoff, L3/L4 promotion,
SDF simulation and system-level implementation remain outside this revision.

The two additional single-clock cases select SKY130 HD and IHP SG13G2. Run
these individually after Nangate45 is stable:

```bash
python -m pytest -v -rs -s --require-eda tests/e2e/ip/asic -k sky130
python -m pytest -v -rs -s --require-eda tests/e2e/ip/asic -k ihp
```
GF180MCU and ASAP7 remain catalogue-only; the test does not silently substitute
another technology if views are missing.
