# ▶️ Reference IP workflow runner

`run_ip_flow.py` is the single IP workflow entry point. It executes the actual
`fx` CLI with explicit workspace selection and `--isolated`, using the authored
profiles under `tests/fixtures/`. It does not implement a stage, bypass the
Executor, download tools, fabricate results or repair a broken workspace.

<a name="start-here"></a>

## 🚀 Start here

From the repository root, activate the installed environment, inspect the
native toolchain and read the actual help:

```bash
source .venv/bin/activate
fx doctor
python scripts/run_ip_flow.py -h
```

Profiles: `single`, `multi`, `gpio`, `rv_timer`, `uart`, `ethernet`.
The interface scope defaults to `all` (`reg_iface`, `tlul`, `axi_lite`).

| Flow | Workspace | Operations |
| --- | --- | --- |
| `l1` | Fresh | Config, Spec, Model, Model Tests, Trace, Qualification, Save, Load |
| `l2` | Existing current L1 | CSR, RTL, Filelist, Graph, SDC, Lint, CDC/RDC, TB, RTest, Coverage, Formal |
| `full` | Fresh, then restored L1 | L1 Save/Load, followed by RTL and DV in the restored workspace; Formal with `--formal` |
| `rtl` | Fresh | Independent CSR/RTL through SDC, optional structural checks |
| `both` | Fresh | L1 and RTL development in the original workspace, with separate L1 checkpoint and optional DV |
| `publish` | Existing current L1/L2 development run | Structural review gates, Formal eligibility, L2 qualification, candidate Save/Load, official Save/Load |
| `check` | Fresh | Load a current L2 release, inspect qualification and rerun native Model Tests, Lint, RTL scenario and Coverage |

<a name="complete-staged-lifecycle"></a>

## 🔄 Complete staged lifecycle

Choose new workspace names. The L1 checkpoint library must be separate from
an existing L2 library; Package refuses replacement across scopes or levels.

```bash
ROOT="$PWD/workspace/gpio_review"
python scripts/run_ip_flow.py --profile gpio --flow l1 \
    --run "$ROOT/l1" --library "$ROOT/checkpoints"
python scripts/run_ip_flow.py --profile gpio --flow l2 \
    --run "$ROOT/l1_l1_reloaded"
```

L2 does not reauthor L1. The clock period fallback is applied before L1 is
sealed (10 ns unless overridden). Authored periods take precedence; the
fallback is an example, not a timing-signoff target. A qualified L1 with
missing timing intent may need an explicit Config edit and L1 requalification
before L2. Graph is produced before TB; CDC/RDC and SDC reuse it.

Review every selected interface using `fx cdc --show`, `fx rdc --show` and
`--debug`. Record justified decisions through the stage CLI, or provide
`--review-reason` to the publication command after reviewing all eligible
open targets in its scope. A generic justification is not an engineering
proof, and technical FAIL cannot be accepted.

```bash
python scripts/run_ip_flow.py --profile gpio --flow publish \
    --run "$ROOT/l1_l1_reloaded" --library "$ROOT/releases"
python scripts/run_ip_flow.py --profile gpio --flow check \
    --run "$ROOT/check" --library "$ROOT/releases"
```

Publication requires a current L1, closed CDC/RDC, eligible Formal and all L2
qualification gates. It verifies a separate candidate before writing the
requested library and reloads the actual published release. `--force` is
explicitly required to replace an existing same-identity, same-scope release.
The check always uses a new workspace and cannot mutate the published release.
The default restored RTL scenario is `smoke`, or `reset_defaults` for Ethernet;
use `--test` to choose another accepted scenario. All selected interfaces are
exercised. New native results can make the working copy's attestation stale.

To automate the same lifecycle in one invocation after review authorization:

```bash
python scripts/run_ip_flow.py --profile gpio --flow full \
    --run "$ROOT/fresh" --library "$ROOT/fresh_checkpoints" \
    --publish --release-library "$ROOT/fresh_releases"
```

Without a recorded closure, publication fails at the review gate unless an
explicit `--review-reason` is supplied. `--publish` includes Formal and requires
simulation/coverage. Without `--publish`, `full` stops after production and
inspection; it never silently accepts a review or publishes an L2 release.

<a name="partial-development-and-model-selection"></a>

## 🧮 Partial development and model selection

```bash
python scripts/run_ip_flow.py --profile multi --flow rtl --cdc --rdc
python scripts/run_ip_flow.py --profile multi --flow both --dv-setup
python scripts/run_ip_flow.py --profile multi --itf reg_iface --formal
```

The default model languages are all complete authored pairs: Python, C and
GNU Octave for Single/Multi, Python for the peripheral profiles. `--languages`
selects conventional Model Tests entry points, not helper files or opaque data.
DV requires Python. Missing tools are not a reason to silently omit tests.
`--no-coverage` and `--dv-setup` are development options, not qualification.

<a name="results-and-limitations"></a>

## 📊 Results and limitations

Every command is printed before execution. The invocation records the actual
workspace, command, exit code, elapsed time and written bytes in
`.flexsoc/workflow_summary.json` of the final active workspace. For `full`,
this is the L1-restored workspace (or the final L2-restored check workspace
with `--publish`). Measurements are not qualification Evidence. Checkpoints
and restored workspaces are kept for inspection; remove only known disposable
workspaces after verification. Existing destinations are refused. The runner
stops on failures; inspect the native log instead of forcing the next stage.

UART default structural/formal scope elaborates `EnableHost=0`; authored
functional scenarios may exercise `EnableHost=1`. Do not generalize a recorded
qualification to an unverified parameter configuration. Structural review and
L2 qualification are not synthesis, physical timing or silicon signoff.

See [CDC](../docs/dv/rtl/cdc/readme.md), [RDC](../docs/dv/rtl/rdc/readme.md),
[Qualification](../docs/core/qualify/readme.md), [Package](../docs/core/package/readme.md),
and [tests](../tests/readme.md) for technical details and native regression.

## ASIC technical flow

Use `--flow asic` with a single interface and an existing authored workload.
Select the technology with `--pdk nangate45` (default), `sky130` or `ihp-sg13g2`.
Set `ORFS_ROOT` to the installed flow; see [PDK](../docs/core/pdk/readme.md).
The `fsm` profile is supported here with `reg_iface`. An existing workspace
resumes the ASIC stages without reauthoring RTL or DV. See the
[complete example and recovery instructions](../docs/e2e/ip/asic.md).
