# FlexSoC reference fixtures

Fixtures are authored engineering inputs, not generated workspaces or published
releases. The IPs follow one layout and naming convention. Do not copy a
published package back into this tree or add generated results to a fixture.

```text
<profile>/
  README.md
  config/settings.json
  spec/
    cds.md or cds/
    tds.md
    requirements.yaml
    testplan.yaml
  design/
    model/<name>_model.{py,c,m}
    rtl/
      csr/<block>.hjson
      core/<name>_core.sv
  dv/
    model/<name>_model_tests.{py,c,m}
    rtl/
      functional/scenarios/
      formal/                   # only when authored proofs exist
```

`<name>` and the release version come from `config/settings.json`; the profile
is the fixture selection, not necessarily the logical IP name. Single and
Multi intentionally use `demo` in separate isolated workspaces. The braces
above illustrate alternative source extensions, not mandatory languages.
Keep lower-case snake_case source names and group related helpers by their
engineering responsibility. A small IP can remain flat inside each stage;
use subdirectories only when the design benefits from them. Data, headers,
Makefiles, and other authored dependencies belong with their owning stage.
No empty directories or placeholder files are required.

| Profile | Purpose | Model Tests |
| --- | --- | --- |
| [single](single/README.md) | Adaptive FIR | Python, C, Octave |
| [multi](multi/README.md) | Complex RX and timing recovery | Python, C, Octave |
| [ethernet](ethernet/README.md) | Ethernet MAC | Python |
| [gpio](gpio/README.md) | GPIO | Python |
| [rv_timer](rv_timer/README.md) | RV Timer | Python |
| [uart](uart/README.md) | UART | Python |
| [fsm](fsm/README.md) | CSR-free generated controller | Python |

Each IP README introduces its purpose, source layout and workflow, with
implementation-specific integration notes where needed. Specifications remain
canonical for behavior and acceptance criteria. The separate `soc/` and `prim/`
trees contain composed-system test inputs and primitive testbenches; they are
not stand-alone IP fixtures and need not mimic the IP layout.

Run from the repository root with the installed environment:

```bash
python scripts/run_ip_flow.py --profile gpio --flow l1
python scripts/run_ip_flow.py --profile single --flow l1 --languages python
```

The FSM uses its own [workflow](../../docs/reference/04_rtl_design.md#worked-project-generated-fsm-controller), not a profile of
the CSR-based runner.

Language selection limits which conventional native test entry points are
copied; model sources and shared test helpers/data remain intact. A selected
runner must actually execute its checks. The workflow invokes setup, authoring,
explicit validation, execution, Trace and Qualification through the public CLI.
It saves a qualified L1 release and loads it into a separate workspace. See the
[workflow guide](../../scripts/readme.md) for RTL flows and prerequisites.

The runtime workspace stores accepted Config in `.fx/settings.json` and
Evidence and Qualification under `.fx/`; it does not have a fixture-only
`config/` directory. The source layout of a qualified IP under `hw/ips/<name>/<version>/`
follows the same stage ownership, subject to the actual qualified closure.
Published releases and their manifests must never be edited in place to match
an evolving style convention. Apply changes to authored sources, verify, then
publish explicitly as a new release.
