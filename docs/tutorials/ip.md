# 1. Develop and release an IP

Build the reference GPIO from authored files, qualify it, and reload the
release. The same lifecycle applies to other CSR-based IPs.

**Prerequisites:** [installation](../quickstart/installation.md), pinned native
EDA tools, and the repository's Python environment. Run all blocks in the
same Bash shell at the repository root; stop on an unexpected failure.

## 1. Read the contract

Open [the GPIO fixture](../../tests/fixtures/gpio/README.md). Its `spec/`
defines behavior and verification requirements; `design/model/` is the
independent reference; `design/rtl/` contains the CSR contract and core;
`dv/` contains authored tests. Review these inputs before accepting them.

## 2. Run L1 and develop L2

```bash
source .venv/bin/activate
fx doctor --show
LAB=$(mktemp -d)
python scripts/run_ip_flow.py --profile gpio --flow full --formal \
    --itf tlul --run "$LAB/gpio" --library "$LAB/l1"
export FLEXSOC_WS="$LAB/gpio_l1_reloaded"
```

The runner invokes real `fx` commands in this order:

| Phase | Stages | Inspect |
| --- | --- | --- |
| L1 | Config, Spec, Model, MTest, Trace, Qualify, Package Save/Load | Accepted inputs, model checks and L1 checkpoint |
| RTL | CSR generation, RTL, Filelist, Graph, SDC | Register map, source closure, elaborated hierarchy and constraints |
| Structural DV | Lint, CDC, RDC | Native diagnostics and review obligations |
| Functional DV | TB, RTest, Coverage, Trace | Scoreboard checks, waveforms, measured coverage and allocations |
| Formal | CSR proof/cover | Real proof records and eligibility |

For explicit setup/edit/validate/run commands and source edits, follow the
[manual lifecycle](../e2e/ip/lifecycle.md). The runner is not an alternative
implementation: it exercises the same public stages.

## 3. Inspect and close engineering reviews

```bash
fx config --show
fx mtest --show
fx trace --show --level L2 --itf tlul
fx cdc --show --itf tlul
fx rdc --show --itf tlul
fx coverage --summary --itf tlul
fx formal --summary --scope csr --itf tlul
```

Read the reported crossing identifiers and source traces. Resolve design
problems and rerun affected stages; use the [review procedure](verification/structural.md)
for justified individual decisions. Do not blanket-accept reviews.

```bash
fx cdc --summary --require-closed --itf tlul
fx rdc --summary --require-closed --itf tlul
fx formal --summary --scope csr --itf tlul --require-eligible
```

## 4. Qualify, publish and check the restored release

```bash
python scripts/run_ip_flow.py --profile gpio --flow publish --itf tlul \
    --run "$FLEXSOC_WS" --library "$LAB/l2"
python scripts/run_ip_flow.py --profile gpio --flow check --itf tlul \
    --run "$LAB/check" --library "$LAB/l2"
```

The publisher requires L2 qualification, verifies a private candidate by
Save/Load, and publishes only the accepted release. The check runs native
Model Tests, lint, RTL simulation and coverage in a separate restored workspace.
The shared `hw/ips` library is unchanged.

**Done when:** both levels are qualified for `tlul`, the restored test passes,
required allocations are covered and reviews are closed. L2 is not STA or
physical signoff. To start another IP, edit authored sources in a new lab
and repeat the lifecycle. See the [FSM example](../e2e/ip/fsm.md) for an
optional generator and the current CSR-free L2 limitation.

## 5. Continue to ASIC implementation

Set `ORFS_ROOT` to the actual installation and select a technology using
[PDK](../core/pdk/readme.md). For the mapped and routed netlist workflow, follow the [ASIC IP worked project](../e2e/ip/asic.md).
The workspace uses `syn/`, `impl/`, and `signoff/`. It executes synthesis, post-synthesis analysis, implementation and post-implementation
analysis in one retained workspace. It does not promote L3/L4 packages or claim
physical signoff.
