# 🔄 Manual IP lifecycle — from engineering contract to reusable RTL

## Objective and lab contract

Develop one IP in a disposable workspace from a reviewed specification, not
from a prequalified RTL release. Work through the profile chapter before
executing each section. The fixture provides completed authored material; the
commands demonstrate setup, deliberate authoring, validation, production and
inspection. In a real project those edits are the engineer's work. We do not
copy generated collateral, logs, Evidence or attestations from a release.

Choose one interface for a first experiment, or `all` for the library release
scope. L1 scope must match L2 exactly. Run all commands in the same Bash shell
at the repository root after [installation](../../quickstart/installation.md).
Stop at an unexpected failure; never advance by editing a result or forcing a
gate. The full L2 flow needs the actual RegGen, Slang, Verilator/Cocotb and
pinned Formal dependencies. DSP also uses GCC and Octave. The examples below
use the default parameter configuration unless a scenario explicitly changes
it. Signoff of arbitrary parameters, synthesis and physical timing is outside
L2.

## 1. Define the boundary and configure the project

Choose `gpio`, `rv_timer`, `uart`, `ethernet`, `single` or `multi`. Start with
GPIO and one interface to reduce turnaround time. For Single/Multi the IP
name is `demo`, not the profile name. The Config is authored data; explicitly
choose clock/reset and bus intent before accepting it. Ethernet lacks a main
clock period in its fixture: here the lab chooses 10 ns as a timing intent,
not a measured limit; existing authored periods are not overwritten.

```bash
PROFILE=gpio
SCOPE=tlul
FIXTURE="$PWD/tests/fixtures/$PROFILE"
mkdir -p workspace
LAB=$(mktemp -d "$PWD/workspace/manual-$PROFILE.XXXXXX")
RUN="$LAB/authored"
L1_LIB="$LAB/l1_library"
L2_LIB="$LAB/l2_library"
TOP=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["name"])' "$FIXTURE/config/settings.json")
VERSION=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$FIXTURE/config/settings.json")
if [[ "$SCOPE" == all ]]; then
    INTERFACES=(reg_iface tlul axi_lite)
else
    INTERFACES=("$SCOPE")
fi
LANGUAGES=(python)
if [[ "$PROFILE" == single || "$PROFILE" == multi ]]; then
    LANGUAGES=(python c octave)
fi
export FLEXSOC_WS="$RUN"
fx config --init --name "$TOP" --version "$VERSION" --isolated
cp "$FIXTURE/config/settings.json" "$RUN/.flexsoc/settings.json"
python - "$RUN/.flexsoc/settings.json" <<'PY'
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
settings = json.loads(path.read_text())
for domain in settings['clock_domains']:
    domain.setdefault('period_ns', 10)
path.write_text(json.dumps(settings, indent=2) + '\n')
PY
fx config --validate --isolated
fx config --show --isolated
```

If the selected profile has a different authored period, preserve it. Check
that `SCOPE` is exactly `reg_iface`, `tlul`, `axi_lite` or `all`.

**Review:** identify primary and generated clocks, reset polarity and domain
relationships, CSR bank ownership and logical verification interfaces. The
clock period is an intended constraint; its feasibility must later be tested
by timing analysis. Configuration is not itself RTL elaboration.

## 2. Establish the specification and allocations

```bash
fx spec --setup --isolated
cat "$RUN/spec/tds.md"
cp -a "$FIXTURE/spec/." "$RUN/spec/"
fx spec --validate --isolated
fx spec --show --isolated
```

Read CDS, TDS, requirements and testplan in that order. Draw a block diagram,
identify interfaces and exceptions, select numerical representation and define
observable acceptance criteria. A Testplan item allocates a requirement to a
model or RTL case or an existing L2 gate; it is not an observed result. Select
one requirement from the profile chapter and follow it into a test source.
Do not confuse an implementation detail with a measurable requirement. See
[Specification tutorial](../../tutorials/specification/readme.md).

## 3. Implement an independent functional model and its tests

```bash
(
    set -e
    for lang in "${LANGUAGES[@]}"; do
        fx model --setup --lang "$lang" --isolated
    done
)
cp -a "$FIXTURE/design/model/." "$RUN/design/model/"
fx model --validate --isolated
fx model --show --isolated
(
    set -e
    for lang in "${LANGUAGES[@]}"; do
        fx mtest --setup --lang "$lang" --isolated
    done
)
cp -a "$FIXTURE/dv/model/." "$RUN/dv/model/"
fx mtest --validate --isolated
fx mtest --run --isolated
fx mtest --show --isolated
fx mtest --report --isolated
```

The Model defines logical state transitions or numerical transformations;
verify it using independent known-answer vectors, boundary conditions and
stateful sequences. Keep algorithm controls separate from CSR encodings and
RTL timing. The model may specify sample-count semantics where required, but
it is not a bus transaction model. For C and Octave compare the quantization,
reset and arithmetic conventions against Python, not floating-point agreement
alone. The native runners must all produce the intended case outcomes.
Inspect `dv/model/results/` and the recorded result. Report generation never
reruns the model. The [Model tutorial](../../tutorials/model/readme.md) explains
how to construct and test a numerical oracle.

## 4. Trace, qualify and checkpoint L1

```bash
fx trace --run --level L1 --isolated
fx trace --show --level L1 --isolated
fx evidence --summary --isolated
fx qualify --run --level L1 --itf "$SCOPE" --isolated
fx qualify --show --level L1 --itf "$SCOPE" --isolated
fx package --save --level L1 --itf "$SCOPE" --library "$L1_LIB" --isolated
RESTORED="$LAB/l1_restored"
fx package --load "$L1_LIB/$TOP/$VERSION" --ws "$RESTORED" \
    --level L1 --itf "$SCOPE" --isolated
export FLEXSOC_WS="$RESTORED"
RUN="$RESTORED"
fx qualify --show --level L1 --itf "$SCOPE" --isolated
```

Require `QUALIFIED` before saving and after loading. The L1 package isolates
functional engineering inputs and observed results. Keep the L1 and L2
libraries separate, since both use the same name/version path. **All remaining
steps operate on the L1-restored workspace.** This is an actual continuation,
not a second L1 run. See [Qualification and reuse](../../tutorials/qualification/readme.md).

## 5. Design the register contract and RTL microarchitecture

```bash
fx csr --setup --isolated
cp -a "$FIXTURE/design/rtl/csr/." "$RUN/design/rtl/csr/"
fx csr --validate --isolated
(
    set -e
    for action in rtl sw doc export py; do
        fx csr "--$action" --isolated
    done
)
fx csr --show --isolated
fx rtl --setup --isolated
cp -a "$FIXTURE/design/rtl/core/." "$RUN/design/rtl/core/"
fx rtl --validate --isolated
fx rtl --show --isolated
```

HJSON fixes the software-visible register map and field access; RegGen produces
register RTL and collateral. Inspect offsets, widths, access modes, reset values,
write strobes, status updates and software drivers. The core connects local
register structures to state machines and datapaths; it does not depend on a
specific CSR transport. Separate combinational next-state, sequential updates,
clock/reset ownership and handshake semantics. Evaluate widths, overflow,
latency, storage and backpressure before accepting the source. Generated tops
bind actual core ports to transport wrappers; never hand-copy generated
register RTL to a second source of truth. See [CSR and RTL tutorial](../../tutorials/rtl/readme.md).

## 6. Elaborate, constrain and inspect every selected interface

```bash
(
    set -e
    for itf in "${INTERFACES[@]}"; do
        fx rtl --top --itf "$itf" --isolated
        fx flist --run --itf "$itf" --isolated
        fx flist --validate --itf "$itf" --isolated
        fx graph --run --itf "$itf" --isolated
        fx graph --validate --itf "$itf" --isolated
        fx sdc --run --itf "$itf" --isolated
        fx sdc --validate --itf "$itf" --isolated
        fx lint --run --tool slang --itf "$itf" --isolated
        fx lint --validate --tool slang --itf "$itf" --isolated
        fx cdc --run --itf "$itf" --isolated
        fx cdc --validate --itf "$itf" --isolated
        fx rdc --run --itf "$itf" --isolated
        fx rdc --validate --itf "$itf" --isolated
    done
)
```

Inspect actual Slang source closure and hierarchy. Verify configured clocks
against elaborated input ports and reset guards; review generated SDC clock
and I/O assumptions. Lint success does not imply absence of warnings. CDC/RDC
`REVIEW` is not technical PASS or automatic closure. A genuine failure must
be fixed and the affected producers rerun. In the next block set `itf` to one
of the selected interfaces and repeat the inspection for each.

```bash
itf="${INTERFACES[0]}"
fx flist --show --itf "$itf" --isolated
fx graph --show --itf "$itf" --isolated
fx sdc --show --itf "$itf" --isolated
fx lint --show --tool slang --itf "$itf" --isolated
fx cdc --show --itf "$itf" --isolated
fx rdc --show --itf "$itf" --isolated
```

Review every eligible finding or obligation using its actual identity and
source trace. Record a justified decision only for a reviewed target; see
[Structural verification](../../tutorials/verification/structural.md) for the
review procedure. Do not use a generic acceptance to hide unresolved design
errors. A current closure is required on every selected interface before L2.

## 7. Build the verification boundary and run authored scenarios

```bash
(
    set -e
    for itf in "${INTERFACES[@]}"; do
        fx tb --setup --itf "$itf" --isolated
        fx tb --validate --itf "$itf" --isolated
    done
)
fx rtest --setup --isolated
# Only remove the untouched generic starter in this new lab.
rm "$RUN/dv/rtl/functional/scenarios/functional.py"
cp -a "$FIXTURE/dv/rtl/functional/." "$RUN/dv/rtl/functional/"
fx rtest --validate --isolated
fx rtest --show --interfaces --isolated
fx rtest --list --isolated
```

The generated harness is based on the observed Graph, not guessed clock or
port names. Model predictions and accepted scenario inputs are independent
of the generated wrapper. Inspect the profile scenario factory, reset and
configuration sequence, stimulus, expected transactions and timeout. Logical
fields map to real pins and the generated CSR map; accepted transfers obey the
configured handshake. Each scenario must perform real checks, not just wait
for simulation completion.

First run one case (Ethernet uses `reset_defaults`):

```bash
SMOKE=smoke
if [[ "$PROFILE" == ethernet ]]; then SMOKE=reset_defaults; fi
itf="${INTERFACES[0]}"
fx rtest --run --test "$SMOKE" --coverage --itf "$itf" --isolated
fx rtest --show --test "$SMOKE" --itf "$itf" --isolated
fx rtest --report --test "$SMOKE" --itf "$itf" --isolated
```

Study `run.json`, native JUnit and `sim.log`, `control.jsonl` and the recorded
waveform. Require positive checks and no failures. An empty scenario or failed
native compilation is not verification. Then use the actual accepted catalogue
(including nested DSP scenarios) for full closure, without guessing names.

```bash
(
    set -euo pipefail
    catalogue=$(fx rtest --show --json --isolated)
    names=$(python -c 'import json,sys; d=json.load(sys.stdin); t=d["tests"]; assert t and set(t)==set(d["scenarios"]); assert all(d["scenarios"][n]=="CLEAN" for n in t); print("\n".join(t))' <<< "$catalogue")
    mapfile -t SCENARIOS <<< "$names"
    for itf in "${INTERFACES[@]}"; do
        for scenario in "${SCENARIOS[@]}"; do
            fx rtest --run --test "$scenario" --coverage --itf "$itf" --isolated
        done
        fx rtest --summary --itf "$itf" --isolated
        fx trace --run --level L2 --itf "$itf" --isolated
        fx trace --show --level L2 --itf "$itf" --isolated
        fx coverage --run --itf "$itf" --isolated
        fx coverage --validate --itf "$itf" --isolated
        fx coverage --show --itf "$itf" --isolated
    done
)
```

The initial smoke is intentionally repeated in the full matrix so the
qualification run executes the complete catalogue under one explicit selection.
Code coverage measures exercised RTL points, not correctness or requirement
coverage. Trace must record current results for every selected interface.
See [Functional verification](../../tutorials/verification/functional.md) and
[Coverage](../../tutorials/verification/coverage.md).

## 8. Formal verification and L2 decision

```bash
fx formal --setup --isolated
cat "$RUN/dv/rtl/formal/formal.json"
fx formal --validate --isolated
fx formal --run --scope csr --itf "$SCOPE" --isolated
fx formal --summary --scope csr --itf "$SCOPE" --require-eligible --isolated
fx formal --show --scope csr --itf "$SCOPE" --isolated
```

The default CSR proof inventory checks generated register-core, transport and
top-connectivity objectives. Inspect assumptions, proof and cover modes,
actual tool provenance and witness results; it is not a proof of the complete
IP algorithm. DSP fixtures also supply optional authored property sources;
those are separate exercises, not a replacement for required CSR proof targets.
See [Formal tutorial](../../tutorials/verification/formal.md).

After completing genuine CDC/RDC reviews:

```bash
(
    set -e
    for itf in "${INTERFACES[@]}"; do
        fx cdc --summary --require-closed --itf "$itf" --isolated
        fx rdc --summary --require-closed --itf "$itf" --isolated
    done
    fx evidence --summary --isolated
    fx qualify --run --level L2 --itf "$SCOPE" --isolated
    fx qualify --show --level L2 --itf "$SCOPE" --isolated
)
```

Require a current `QUALIFIED` attestation, not merely CLEAN records. Review
all blockers and residual obligations; no qualification or publication may
silently rerun a stage. The L1 checkpoint remains independently meaningful.

## 9. Publish a private release and prove it is reusable

```bash
fx package --save --level L2 --itf "$SCOPE" --library "$L2_LIB" --isolated
CHECK="$LAB/l2_restored"
fx package --load "$L2_LIB/$TOP/$VERSION" --ws "$CHECK" \
    --level L2 --itf "$SCOPE" --isolated
export FLEXSOC_WS="$CHECK"
fx qualify --show --level L1 --itf "$SCOPE" --isolated
fx qualify --show --level L2 --itf "$SCOPE" --isolated
fx evidence --summary --isolated
du -sh "$L1_LIB/$TOP/$VERSION" "$L2_LIB/$TOP/$VERSION"
```

The Load must restore a current qualification on the matching environment;
`HISTORICAL` is not a current attestation. The manifest and ZIP cover the
qualified file inventory, not the entire workspace. Inspect the scope, logical
hashes and provenance; do not modify the package. Verify real native reuse
in the restored workspace only:

```bash
(
    set -e
    fx mtest --run --isolated
    fx mtest --show --isolated
    for itf in "${INTERFACES[@]}"; do
        fx lint --run --tool slang --itf "$itf" --isolated
        fx lint --show --tool slang --itf "$itf" --isolated
        fx rtest --run --test "$SMOKE" --coverage --itf "$itf" --isolated
        fx rtest --show --test "$SMOKE" --itf "$itf" --isolated
        fx coverage --run --itf "$itf" --isolated
        fx coverage --summary --itf "$itf" --isolated
    done
)
```

Rerunning tests can invalidate dependent Trace or qualification in this
working copy. That is correct: the original sealed release is unchanged.
To requalify a changed design, reaccept the affected inputs, rerun the
required producers and Trace, then evaluate the exact scope again. Never
replace a shared release merely because a smoke test passes.

## 10. Engineering handover

Deliver reviewed specifications, model and RTL source, the register contract,
interface/clock/reset requirements, measured scenario results, structural and
formal limitations, and the scoped package manifest. Explain which checks are
functional, which are structural, and which establish a specific proof
objective. A qualified IP is not a qualified SoC or silicon signoff. Keep the
private checkpoint and release until reviewed; delete only known disposable
lab workspaces when they are no longer needed. For automated reproduction use
the [single IP runner](../../../scripts/readme.md), not a second hand-written
orchestrator.
