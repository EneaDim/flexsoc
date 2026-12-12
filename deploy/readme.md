# 🐳 FlexSoC deployment

One Linux/amd64 engineering image, `ghcr.io/eneadim/flexsoc/flexsoc-1.0.0`,
provides the native and Python environment for IP, processorless and processor-based
SoC development. The image is independent of the current source checkout and
qualified IP library. It includes the pinned RTL, formal, synthesis, timing and
implementation tools, GNU Octave, Graphviz and the RV32-capable bare-metal GNU compiler.
PDKs and technology-specific qualification remain external. Installed tools do
not imply that L3–L5 qualification is implemented or complete.

<a name="build-and-verification"></a>

## 🛠️ Build and verification

The native versions come from the engineering `toolchain.lock`. Deployment-only
Python, uv and RISC-V package versions are in `runtime.lock`. Ubuntu 24.04 and
its remaining OS dependencies are not individually snapshot-pinned; the verified
OCI digest identifies the exact published image, not a byte-reproducible rebuild.
OpenSTA is an explicit exception: the existing engineering source ref declares
2.7.0 while its expected version is 3.1.0. The deployment pins the official
3.1.0 source commit `d80b36c2905d664b99c96251a54909a57c77f638` and checks
its declared version and actual version banner. The engineering lock is unchanged
because its whole-file digest is an L2 Formal input. Reconcile this source pin
when introducing L3 rather than invalidate current qualified releases.

Source builds verify the recorded revisions or archive hashes. Transitive build
dependencies are resolved by the upstream projects. The final image does not
contain source/build trees, project workspaces, IP releases or the Python checkout.

### Build and resume on GitHub Actions

Push to `main` or run **FlexSoC toolchain image** manually. The workflow first
checks the frozen image, then preflights missing checkpoint inputs (archive
checksums and direct source revisions). Compilation is split into independent
jobs and the result of each completed target is pushed to GHCR before any
consumer can use it. The final candidate is persisted before native verification.

| Checkpoint | Contents / dependency |
|---|---|
| `rtl` | Slang, Verilator, Verible, Icarus |
| `formal` | Yosys, SBY, EQY and solvers |
| `analysis` | CUDD, OpenSTA, GTKWave, Surfer |
| `sv2v` | SV2V |
| `implementation-deps` | ORFS/OpenROAD source checkout and build dependencies |
| `openroad` | Installed OpenROAD and ORFS flow, from `implementation-deps` |
| `runtime` | Complete candidate, from all five installed-tool checkpoints |

Checkpoint tags are `checkpoint-<stage>-<input-sha256>` in the same GHCR
repository. Their identities include the resolved Ubuntu base digest, relevant
recipe/pins and build settings, and any parent image digests. OCI metadata must
match the expected identity and Linux/amd64 platform. Consumers use immutable
registry references, not mutable checkpoint tags. BuildKit also exports a separate
`buildcache-<stage>` registry cache in `mode=max`; cache-export failure alone does
not invalidate a successfully published checkpoint. No cache is required to reuse
an already published checkpoint. Preserve checkpoint tags when cleaning GHCR.

CUDD 3.0.0 moved to a GitHub release asset. `runtime.lock` contains the deployment
URL; the engineering lock and original archive SHA-256 remain unchanged. The
preflight verifies direct downloads and source commits; upstream recursive and
transitive dependencies, apt availability and actual builds can still fail.

To diagnose and resume a failed run:

```bash
gh run list --workflow toolchain-image.yml --branch main --limit 5
read -r -p 'Failed run ID: ' RUN_ID
gh run view "$RUN_ID" --log-failed
gh run rerun "$RUN_ID" --failed
```

A retry uses the same commit. After a source fix, push the reviewed change to
an explicit development branch and manually dispatch that branch (see below),
or merge it to `main`. Matching checkpoints are reused automatically.
Look for `SAVED` and `REUSE` in job logs. A failed stage with no completed
checkpoint may have to rebuild; individual compiler object files are not
checkpointed. Native jobs run independently, so one failure does not cancel the
other native groups. The first run after migration may rebuild existing tools
because older runs did not publish these checkpoints. A new Ubuntu base digest
also invalidates native checkpoints. Ubuntu packages and upstream transitive
sources are not fully snapshot-pinned; the final digest identifies what was built.

The image verifier is self-contained: it checks tool versions and pinned revisions,
compiles and runs Verilator FST and VCD workloads, exercises Cocotb/VPI, formal
solvers, RV32 compilation, Octave and the ORFS floorplan smoke. It does not
install FlexSoC or fetch project vendors. All project fixture tests (including
Single TL-UL Cocotb closure) remain in the separate `ci.yml` suites.
A failed project regression does not invalidate an already verified image digest.

If verification fails, the candidate stays in GHCR and `image.lock` is not
updated. Rerunning failed jobs reuses the candidate. A successful verify job
promotes the exact tested digest, freezes `image.lock`, and commits it to `main`.
Project CI is dispatched only after a successful publish or if the frozen image
was already current. A moved branch prevents the lock commit. If branch protection
blocks the commit, use the uploaded verified lock through a reviewed change.
Never invent or manually substitute a digest.

Use a normal manual dispatch to resume automatically. The `force_rebuild` flag
bypasses the frozen-image check and rebuilds the runtime candidate, preserving
compatible native checkpoints. It is not a request to discard all native builds.

```bash
gh workflow run toolchain-image.yml --ref main -f force_rebuild=false
```

### Preview a corrected deployment without updating main

The workflow accepts manual dispatches on remote branches. Push only the reviewed
fixes to a branch and select it explicitly:

```bash
gh workflow run toolchain-image.yml --ref deploy/fix -f force_rebuild=false
gh run list --workflow toolchain-image.yml --branch deploy/fix --limit 5
```

To preserve the base identity of a failed run even if the Ubuntu tag has moved,
copy its exact `UBUNTU_IMAGE` value and supply it using `-f base_image=...`.
The workflow rejects unpinned or unavailable base references. If `base_image`
is empty, it resolves the current Ubuntu 24.04 digest as before. Branch preview
runs always check and assemble/reuse the matching candidate, then run native
verification. The verified digest appears in the Verify job summary. Preview
runs never promote a release tag, freeze or commit `deploy/image.lock`, or
dispatch production CI. They do publish reusable content-addressed checkpoints
to the same GHCR repository. Builds across branches are serialized to prevent
concurrent writes to the shared checkpoint tags. Only `main` can publish the
verified release. A manual dispatch must select a pushed commit; a rerun does
not include local edits.

GTKWave requires Tk development headers in the Analysis builder and the Tk
runtime library in the assembled image. SV2V uses a deployment-only pinned
Stack 3.9.3 binary with the updated Hackage trust keys; its archive is verified
in preflight and again before use. The original source revision of SV2V and
all engineering tool pins remain unchanged. Hackage signature verification
remains enabled. The old distribution Stack package in the shared native base
is intentionally unchanged for checkpoint compatibility and is not used by
SV2V.

### Local build

A complete local build is optional and needs substantial disk space. It uses the
same Dockerfile but does not publish checkpoints:

```bash
docker buildx build --progress=plain --platform linux/amd64 --load \
  -f deploy/dockerfile -t flexsoc-1.0.0:local .
docker run --rm flexsoc-1.0.0:local bash /opt/flexsoc/verify-toolchain.sh
```

For authenticated GHCR checkpoint builds, use the same host-side script as CI
with Bash, Python 3, jq, Git, curl and a Buildx builder. It prints an immutable
reference on stdout; diagnostics go to stderr. For example:

```bash
export UBUNTU_IMAGE=$(bash deploy/scripts/build.sh base)
bash deploy/scripts/build.sh preflight
DEPS=$(bash deploy/scripts/build.sh build implementation-deps)
bash deploy/scripts/build.sh build openroad "$DEPS"
```

These commands publish internal checkpoints, not the verified release. Do not
freeze a candidate before the self-contained native smoke tests have passed.

<a name="consume-the-verified-image"></a>

## 📦 Consume the verified image

From the repository root, after successful publication:

```bash
IMAGE=$(bash deploy/scripts/image.sh resolve)
docker pull "$IMAGE"
docker run --rm -it -v "$PWD:/workspace" "$IMAGE" bash
```

Inside the container:

```bash
cd /workspace
uv sync --locked
fx doctor --show
fx -h
```

The mounted checkout is the source of truth. The image is a dependency environment,
not a frozen FlexSoC application distribution. Container-created files in the bind
mount may be owned by root; do not run the container with access to unrelated home
or system paths. Use a disposable checkout for CI. Project Unit, Integration and
E2E jobs use separate runners and `--require-eda`, with regression logs retained as
GitHub artifacts. No stage is replaced by a mocked native tool.

### Formal release metadata

SBY and EQY derive their version banners from Git tags. The formal builder fetches the exact release tags and checks their peeled commits against the engineering lock before installation. It verifies both installed version banners before publishing the formal checkpoint. The runtime verifier retains strict version checks and reports the expected version on mismatch. Other native checkpoints are unaffected by this recipe change.

### Formal builder release identity

SBY and EQY compatibility tags may share a commit. The builder checks the peeled
release tags against the pinned source commits and supplies the corresponding
release banner through the upstream Makefile variable. The Formal builder alone
installs the system Python Click package; frontend import and SBY version checks
run before compiling Yosys. The assembled runtime retains strict version checks
and runs both SBY and a bounded EQY proof using Bitwuzla. These checks are
installation smokes, not evidence of equivalence for a user design.

### SV2V release identity

The SV2V builder fetches the exact release tag, verifies its peeled commit
against the engineering lock, and compiles with the existing pinned Stack
bootstrap. The installed banner must name the locked release, not an untagged
commit abbreviation. The runtime verifies real conversion to Verilog-2005
and simulates the converted design against the same smoke testbench. This
changes the SV2V checkpoint and runtime assembly, not the other native groups.
