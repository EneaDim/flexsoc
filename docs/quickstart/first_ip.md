# 🔧 First IP: a qualified GPIO functional contract

This quickstart uses the completed [GPIO authored fixture](../../tests/fixtures/gpio/README.md).
The runner creates a new workspace, executes real `fx` commands and prints each
step. It does not invent model results or run RTL. The manual engineering
exercise is [GPIO](../e2e/ip/gpio.md).

From the repository root, after [installation](installation.md):

```bash
mkdir -p workspace
LAB=$(mktemp -d "$PWD/workspace/first-ip.XXXXXX")
python scripts/run_ip_flow.py --profile gpio --flow l1 --itf all \
    --run "$LAB/gpio" --library "$LAB/checkpoints"
export FLEXSOC_WS="$LAB/gpio_l1_reloaded"
fx mtest --show --isolated
fx trace --show --level L1 --isolated
fx qualify --show --level L1 --itf all --isolated
fx evidence --summary --isolated
```

Observe the actual executed Model Tests, not merely the authored case list.
Trace links the observations to requirements. Qualification should report
`QUALIFIED` for L1/all. The checkpoint under
`$LAB/checkpoints/gpio/1.0.0` includes a manifest and compact payload. The
separate restored workspace is a regular editable directory, not an archive
mount. These are functional results, not RTL verification or physical signoff.

A missing or failed test must be investigated before proceeding. Inspect
`$FLEXSOC_WS/dv/model/results/` and the qualification blockers. Do not edit
recorded Evidence. The [L1 engineering tutorial](../tutorials/qualification/readme.md)
explains the acceptance and freshness model. Next, follow the manual E2E to
learn the authoring decisions that the runner automates.
