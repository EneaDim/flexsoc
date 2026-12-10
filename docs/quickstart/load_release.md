# 📦 Load and inspect a qualified release

Use a published L2/all GPIO 1.0.0 in the checkout, with the same external
source fingerprints and native tool versions as the release. Save is not
needed to inspect an existing package. From the repository root:

```bash
mkdir -p workspace
LAB=$(mktemp -d "$PWD/workspace/load-gpio.XXXXXX")
RUN="$LAB/restored"
fx package --load "$PWD/hw/ips/gpio/1.0.0" --ws "$RUN" \
    --level L2 --itf all --isolated
export FLEXSOC_WS="$RUN"
fx qualify --show --level L1 --itf all --isolated
fx qualify --show --level L2 --itf all --isolated
fx evidence --summary --isolated
fx lint --show --tool slang --itf tlul --isolated
fx rtest --show --itf tlul --isolated
```

Inspect both the Load decision and current qualification. `LOADED` with
`HISTORICAL` is not a current qualification; investigate tool versions,
external dependency fingerprints and reported gates. A corrupt payload must
be rejected. Do not repair it by rewriting the manifest. See the [Package
reference](../core/package/readme.md).

The published directory is unchanged. The restored workspace contains the
logical files, including native logs and recorded tests, so engineers can
investigate or resume development. Use [First simulation](first_simulation.md)
for a native execution on the restored snapshot. New results can invalidate
its original attestation; they do not modify the published package.
