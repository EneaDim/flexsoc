# 🐳 FlexSoC deployment

One Linux/amd64 engineering image, `ghcr.io/eneadim/flexsoc/flexsoc-1.0.0`,
provides the native and Python environment for IP, processorless and processor-based
SoC development. The image is independent of the current source checkout and
qualified IP library. It includes the pinned RTL, formal, synthesis, timing and
implementation tools, GNU Octave and the RV32-capable bare-metal GNU compiler.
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

Use the **FlexSoC toolchain image** GitHub Actions workflow on `main`. It checks the
input fingerprint, builds only when required (or explicitly forced), runs native
version and workload smoke checks, then publishes and records a registry digest.
The project CI is dispatched after the lock is committed. A missing/stale lock
fails CI explicitly. A forced rebuild is not a replacement for pin updates.
The workflow requires GHCR write access and permission for the bot to commit the
lock on `main`; if branch protection prevents that commit, apply the uploaded
verified lock through a reviewed change. Do not invent a digest.

A full native build can exhaust standard GitHub runner disk or time limits.
Inspect the actual build log and runner resources; a larger runner may be required.
Local builds are optional and need substantial temporary space:

```bash
docker buildx build --platform linux/amd64 --load \
  -f deploy/dockerfile -t flexsoc-1.0.0:local .
docker run --rm flexsoc-1.0.0:local bash /opt/flexsoc/verify-toolchain.sh
```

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
