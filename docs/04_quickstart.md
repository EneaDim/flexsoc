<a name="04--quickstart"></a>

# 🚀 04 — Quickstart

[📚 Documentation](readme.md) · [📖 Engineering reference](reference/readme.md)

*First lab · Functional model and RTL simulation*

**🎯 At a glance.** Execute a small functional contract, preserve a qualified release and inspect a native simulation.

**🎓 Learning objectives.** Observe a real passing Model Test, current trace and qualification, then compare the restored and newly executed results.

Start with [installation](01_installation.md). Choose a fresh workspace for every exercise. Stop on any failed command or unexpected technical status. These exercises demonstrate an actual functional contract, release restoration and native simulation; they do not establish silicon signoff.

## 🧭 In this chapter

- [🚀 First IP: a qualified GPIO functional contract](#first-ip-a-qualified-gpio-functional-contract)
- [📦 Load and inspect a qualified release](#load-and-inspect-a-qualified-release)
- [🏗️ First native RTL simulation](#first-native-rtl-simulation)

---

<a name="first-ip-a-qualified-gpio-functional-contract"></a>

## 🚀 First IP: a qualified GPIO functional contract

This quickstart uses the completed [GPIO authored fixture](../tests/fixtures/gpio/README.md).
The commands create a fresh workspace and execute real Model Tests, without running RTL. The manual engineering
exercise is [Ethernet](tutorials/01_ethernet.md).

From the repository root, in the activated environment selected during [installation](01_installation.md). If using Docker, stay inside the container.

### 1 · Initialize the workspace

```bash
fx doctor --show
FIXTURE="$PWD/tests/fixtures/gpio"
LAB="$PWD/workspace/quickstart_gpio"
fx config --init --name gpio --version 1.0.0 --ws "$LAB/authored"
cd "$LAB/authored"
fx config --validate
```

### 2 · Author and accept the specification

Config establishes project identity; Spec establishes the authored product intent.

```bash
fx spec --setup
cp -a "$FIXTURE/spec/." spec/
fx spec --validate
```

### 3 · Develop and verify the reference model

The fixture provides the authored model and tests; validation accepts the current sources, while execution produces observations.

```bash
fx model --setup --lang python
cp -a "$FIXTURE/design/model/." design/model/
fx model --validate
fx mtest --setup
cp -a "$FIXTURE/dv/model/." dv/model/
fx mtest --validate
fx mtest --run
fx mtest --show
```

### 4 · Trace requirements and qualify L1

The trace and qualification operations evaluate existing observations. Inspect the returned scope and decision before saving.

```bash
fx trace --run --level L1
fx trace --show --level L1
fx qualify --run --level L1 --itf all
fx qualify --show --level L1 --itf all
```

### 5 · Save and restore the qualified IP

Save only a current qualified result. Load the complete sealed release into a separate workspace.

```bash
fx package --save --level L1 --itf all --library "$LAB/checkpoints"
fx package --load "$LAB/checkpoints/gpio/1.0.0" --ws "$LAB/restored" --level L1 --itf all
cd "$LAB/restored"
fx qualify --show --level L1 --itf all
fx evidence --summary
```

Observe the actual executed Model Tests, not merely the authored case list.
Trace links the observations to requirements. Qualification should report
`QUALIFIED` for L1/all. The checkpoint under
`$LAB/checkpoints/gpio/1.0.0` includes a manifest and compact payload. The
separate restored workspace is a regular editable directory, not an archive
mount. These are functional results, not RTL verification or physical signoff.

A missing or failed test must be investigated before proceeding. Inspect
`dv/model/results/` and the qualification blockers. Do not edit
recorded Evidence. The [qualification reference](reference/12_trace_qualification_release_and_reporting.md#qualification)
explains the acceptance and freshness model. Next, follow the [manual E2E](tutorials/01_ethernet.md) to
learn the complete RTL engineering and verification workflow.

<a name="load-and-inspect-a-qualified-release"></a>

## 📦 Load and inspect a qualified release

Use a published L2/all GPIO 1.0.0 in the checkout, with the same external
source fingerprints and native tool versions as the release. Save is not
needed to inspect an existing package. From the repository root in a fresh shell (or return there after the first exercise):

```bash
mkdir -p workspace
LAB=$(mktemp -d "$PWD/workspace/load-gpio.XXXXXX")
RUN="$LAB/restored"
fx package --load "$PWD/hw/ips/gpio/1.0.0" --ws "$RUN" \
    --level L2 --itf all
cd "$RUN"
fx qualify --show --level L1 --itf all
fx qualify --show --level L2 --itf all
fx evidence --summary
fx lint --show --tool slang --itf tlul
fx rtest --show --itf tlul
```

Inspect both the Load decision and current qualification. `LOADED` with
`HISTORICAL` is not a current qualification; investigate tool versions,
external dependency fingerprints and reported gates. A corrupt payload must
be rejected. Do not repair it by rewriting the manifest. See the [Package
reference](reference/12_trace_qualification_release_and_reporting.md#package).

The published directory is unchanged. The restored workspace contains the
logical files, including native logs and recorded tests, so engineers can
investigate or resume development. Use [First simulation](#first-native-rtl-simulation)
for a native execution on the restored snapshot. New results can invalidate
its original attestation; they do not modify the published package.

<a name="first-native-rtl-simulation"></a>

## 🏗️ First native RTL simulation

Complete [Load a release](#load-and-inspect-a-qualified-release) in the same shell and require a
current L2/all GPIO attestation before proceeding. The accepted RTL, Filelist,
Graph, TB, model, CSR map and scenarios are already restored. This exercise
proves that the snapshot is reusable without regenerating upstream artifacts.
Use a matching Slang/Verilator/Cocotb toolchain.

```bash
fx lint --run --tool slang --itf tlul
fx lint --show --tool slang --itf tlul
fx rtest --run --test smoke --coverage --itf tlul
fx rtest --show --test smoke --itf tlul
fx rtest --report --test smoke --itf tlul
fx coverage --run --itf tlul
fx coverage --summary --itf tlul
```

The smoke scenario checks reset, drives GPIO inputs, writes the register
through TL-UL and checks the output, output enable and readback. Inspect the
recorded native outcome, positive functional check count and zero failed
checks. The report is derived from actual recorded results; it is not itself
an execution. Coverage merges eligible instrumented databases, including any
other current restored runs; a smoke test alone is not full verification.

If compilation fails, inspect the reported `sim.log` and Filelist/Graph
freshness. Do not treat a simulator exit as a functional check. If a viewer is
installed, consult the [waveform guide](reference/06_functional_verification.md#result-reports). For
complete scenario and closure methodology, follow [Functional verification](reference/06_functional_verification.md#rtest).

---

## 🎓 Check your understanding

1. Why is a restored historical attestation different from a current one?
2. Why does one smoke scenario not demonstrate complete RTL verification?

**➡️ Continue:** [Next guide](tutorials/readme.md).
