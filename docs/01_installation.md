# 01. Installation and engineering environment

FlexSoC orchestrates independent design, verification and ASIC implementation
operations. Installing the Python package makes the `fx` entry point available;
it does not install the native executables, technology data or licensed tools
that individual operations consume. Keep these four inputs independently
reproducible.

```mermaid
flowchart TD
    A[Repository and Python lock] --> P[Python environment]
    B[Native toolchain lock] --> N[Native executables]
    C[Vendor manifests and locks] --> V[Imported HDL and generators]
    D[Technology views and ORFS] --> T[Technology input]
    P --> F[FlexSoC CLI]
    N --> F
    V --> F
    T --> F
    F --> W[Independent engineering workspace]
```

## 1. Install the Python environment

Use a Linux checkout or WSL with a Linux filesystem for working directories.
The project supports Python 3.10 or later; the container selects its own Python
version. The distribution and its two equivalent entry points (`fx` and
`flexsoc`) are defined in `pyproject.toml`. The Python dependency resolution is
in `uv.lock`, including pytest, Cocotb, YAML/HJSON parsers, numerical libraries
and the reporting templates' dependencies.

With Git, uv and the required Python interpreter available, run from the
repository root:

```bash
uv sync --locked
source .venv/bin/activate
fx doctor --show
```

`make setup` is equivalent to the locked sync. `--locked` refuses an outdated
lock rather than silently updating the resolution. The environment is installed
from the selected checkout; do not install an unrelated copy of FlexSoC on top
of it. Confirm the selected interpreter and entry point with `command -v python`
and `command -v fx`.

## 2. Select the native environment

### Docker full toolchain

The recommended container environment separates the FlexSoC framework from its native toolchain.

The full image includes the native tools for:

- Functional modeling in Python, C and GNU Octave.
- SystemVerilog elaboration and structural verification.
- RTL simulation and functional verification.
- Formal verification and equivalence checking.
- Logic synthesis, timing and power analysis.
- Physical implementation with OpenROAD and ORFS.
- Bare-metal RISC-V firmware development.

Individual engineering operations consume only the tools they require. Installing the full environment does not introduce dependencies between independent stages.

Follow the Docker instructions in the [repository README](../README.md#get-started).

The launch command uses the following mounts:

| Container path | Purpose |
|---|---|
| `/workspace` | FlexSoC repository and engineering workspaces |
| `/state` | Persistent container-specific Python environment and user cache |
| `/exchange` | Optional directory for exchanging project inputs and IP releases |

Use a separate state directory for each independent checkout. The documented UID/GID mapping assumes conventional Linux or WSL Docker operation; rootless Docker may require different ownership mapping.

The `--rm` option removes the container after exit, but does not remove bind-mounted host files.

For reproducible execution, resolve the verified toolchain image from the repository root:

```bash
bash deploy/scripts/image.sh resolve
```

Use the returned immutable digest in place of the `full` tag when an exact environment is required.

### Updating FlexSoC

Exit the container and update the repository on the host:

```bash
git pull --ff-only
```

Restart the container and synchronize the locked Python environment.

Pull a new toolchain image when the deployment identity changes. Updating the framework does not inherently require rebuilding the native tools.

### Import and export project files

Files stored under `/workspace` are directly accessible from the host. Existing workspaces can be copied into the mounted repository before starting the container.

For example, a workspace copied to `workspace/ethernet` on the host is available inside the container at:

```bash
cd /workspace/workspace/ethernet
fx config --show
fx evidence --summary
```

Configuration is stored in `.fx/settings.json`. Preserve hidden files when transferring a complete workspace. Review environment-specific paths and verify evidence after moving between environments.

Copying a settings file alone transfers authored configuration, not accepted evidence or qualification.

### Import and export qualified IP releases

Use Package to publish and restore qualified IPs.

From a qualified Ethernet workspace inside the container:

```bash
fx package --save --level L1 --itf tlul \
    --library /workspace/workspace/releases
```

Restore the release into a new workspace:

```bash
fx package --load /workspace/workspace/releases/ethernet/1.0.0 \
    --ws /workspace/workspace/ethernet_restored \
    --level L1 --itf tlul
```

Verify the restored workspace:

```bash
cd /workspace/workspace/ethernet_restored

fx config --show
fx evidence --summary
fx qualify --show --level L1 --itf tlul
```

Transfer the complete release directory, including hidden files. Do not manually extract or modify its sealed payload. Package verifies and restores the release through its public interface.

Qualification remains subject to compatible framework, input and tool fingerprints.

### Reports and waveform visualization

Generated HTML reports and waveform files are stored in the workspace and remain accessible from the host.

Use the stage's `--report` action to generate reports. Open the generated HTML file with the host browser when the container has no graphical display.

Interactive report and waveform viewers require additional display integration. Headless execution does not require a graphical desktop.

## 3. Doctor: version and executable inspection

Doctor reads the lock under the selected repository and probes the following
executables. It uses a five-second timeout for each probe and inspects the
returned banner. A version match establishes the reported version, not an
executable checksum or the functionality of the complete toolchain.

| Executable | Lock key | Probe |
|---|---|---|
| `verilator` | `VERILATOR` | `--version` |
| `slang` | `SLANG` | `--version` |
| `verible-verilog-syntax`, `verible-verilog-lint` | `VERIBLE` | `--version` |
| `iverilog` | `IVERILOG` | `-V` |
| `yosys` | `YOSYS` | `-V` |
| `sby`, `eqy` | `SBY`, `EQY` | `--version` |
| `bitwuzla`, `boolector` | `BITWUZLA`, `BOOLECTOR` | `--version` |
| `sta` | `OPENSTA` | `-version` |
| `gtkwave`, `surfer`, `sv2v` | `GTKWAVE`, `SURFER`, `SV2V` | `--version` |
| `openroad` | `OPENROAD` | `-version` |
| `klayout` | `KLAYOUT` | `-v` |

| Option | Effect |
|---|---|
| `--summary` | Status counts only |
| `--show` (default) | Expected/found version, status and executable paths |
| `--project-root PATH` | Select the checkout containing the native lock |
| `--json` | Emit structured observations instead of a human table |

The shared presentation options are defined in [Workspace and Config](03_workspace.md#shared-cli-options).
Doctor does not need a workspace. It does not install software, accept Config,
fetch vendors, or create technical Evidence. For each probe, `OK` indicates a
recognized match; `MISMATCH` indicates an incompatible detected version;
`MISSING` means no executable was found; `UNKNOWN` means no reliable comparison
could be made (including a failed probe, an unrecognized banner or an
unresolved source ref). `UNKNOWN` is not a passed native test. The CLI fails for
missing or mismatched tools, while unknown probes may leave a zero exit status.
Inspect `UNKNOWN` explicitly rather than ignoring it. A headless GTKWave probe
may require a display; inspect the actual executable and its version output.

```bash
fx doctor --summary
fx doctor --show --json --isolated
```

The first command summarizes the environment; the second exposes the detailed
observations without changing saved CLI preferences. Doctor does not probe
Octave, the firmware compiler, PDK files, dynamic-link compatibility or the
Verilator C++ build. A native integration test is required to establish those
capabilities. In particular, compiling a simulator with FST tracing exercises
headers and libraries which a Verilator version probe cannot test.

## 4. Import vendor dependencies

Vendor sources belong to the repository, not to an engineering workspace.
`fx vendor` invokes the repository's content-verified importer with exactly one
checked-in manifest. It requires `vendor/NAME.vendor.hjson` and
`vendor/NAME.lock.hjson`, the bootstrap importer, and a destination that does
not yet exist. Network access may be required.

| Vendor name | Purpose |
|---|---|
| `opentitan_reggen` | Register generator and register metadata |
| `lowrisc_ip` | OpenTitan primitives and interface integration |
| `lowrisc_ibex` | Ibex processor source closure |
| `pulp_common_cells` | Common PULP interconnect building blocks |
| `pulp_axi` | AXI fabric components |
| `pulp_register_interface` | Register-interface components |

`opentitan_vendor` and `opentitan_tlgen` are checked-in content-pinned snapshots,
not additional `--fetch` targets. The importer validates the identifier
(lowercase letters, digits and underscores, beginning with a letter), rejects
symlinked inputs and existing destinations, and verifies its bootstrap snapshot.
It invokes the importer using the current Python with a 1200-second timeout;
its raw exit and captured output determine the import result. It never advances
an upstream pin automatically.

```mermaid
sequenceDiagram
    participant U as Engineer
    participant V as Vendor task
    participant L as Manifest and lock
    participant I as Pinned importer
    U->>V: fetch one dependency
    V->>L: Verify presence and destination safety
    V->>I: Execute importer with manifest
    I-->>V: Imported files and exit code
    V-->>U: Target path and diagnostics
```

For an empty dependency checkout, import only the dependencies required by the
intended flow. For example:

```bash
fx vendor --fetch opentitan_reggen
fx vendor --fetch lowrisc_ip
```

The required `--fetch NAME` selects one import; `--project-root PATH` overrides
the repository root. `--json` and shared presentation options control the
returned observation. There is no Vendor setup, validation or update action.
If the directory already exists, preserve it until you have checked its origin
and local changes. Do not delete it simply to make the command succeed.

## 5. Technology data and execution resources

For an ASIC flow, point the environment at the existing ORFS and technology
roots. These paths are examples of a local installation; they must exist.

```bash
export ORFS_ROOT="$HOME/OpenROAD-flow-scripts"
export PDK_ROOT="$HOME/flexsoc-pdks"
export FLEXSOC_JOBS=2
export FLEXSOC_FORMAL_JOBS=1
fx pdk --list
```

The job counts are explicit resource choices, not the universal defaults of
all native tools. Select them according to available memory and CPU resources.
PDK selection and validation occur in the workspace; a PDK listing does not
qualify the technology. See [PDK](reference/08_technology_and_synthesis.md#pdk) for providers and views.

## 6. Diagnose before beginning a project

If `fx` is unavailable, check activation and the locked Python installation. If
Doctor detects a mismatched native binary, check PATH order and the actual
resolved path. If native compilation fails although Doctor reports OK, inspect
the compiler transcript and development libraries. If vendor imports fail,
inspect the manifest, destination and importer exit rather than changing the
lock. A missing PDK view or ORFS platform requires a technology configuration
correction, not a change to the Python environment.

Run the relevant real tests from the repository before claiming an environment
is qualified. A skipped EDA test is not a successful EDA test. Continue with
[Workspace and Config](03_workspace.md) and the [Ethernet tutorial](tutorials/01_ethernet.md).

## References

- [uv locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/)
- [GitHub Container Registry: pulling by digest](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)
- [Native version and source lock](../src/flexsoc/tasks/core/toolchain/toolchain.lock)
- [Python package configuration](../pyproject.toml)
