# FSM Generator

The optional FSM stage migrates the original TXT/CSV-driven registered Moore
machine generator and directed Chinese Postman ATPG into the standard
CLI → API → LocalExecutor → FSMTask → FSMResult path. It owns the FSM
specification and generation only. No Config, CSR, RTL, Graph or DV operation
is implicitly executed.

## Authored inputs and generated outputs

Choose a workspace and an FSM module name. Multiple named FSMs are independent.
All files in the following table are relative to `RUN/`.

| Path | Role | Owner |
|---|---|---|
| `design/rtl/fsm/controller/controller.txt` | Authored ordered transitions and guards | FSM specification |
| `design/rtl/fsm/controller/controller.csv` | Authored state/output table, reset and binary encoding | FSM specification |
| `design/rtl/fsm/controller/controller.sv` | Generated registered state/output logic | FSM producer |
| `design/rtl/fsm/controller/controller_pkg.sv` | Generated state enum | FSM producer |
| `design/rtl/fsm/controller/controller.gv` | Generated Graphviz DOT, visualization only | FSM producer |
| `design/rtl/fsm/controller/controller_patterns.json` | Generated cycle-level DV stimulus and expectations | FSM producer |
| `design/rtl/core/controller{,_pkg}.sv` | Optional published RTL copies | FSM producer, consumed by RTL |
| `dv/rtl/functional/scenarios/fsm_controller_transitions.py` | Optional generated native scenario | FSM producer, consumed by RTest |
| `dv/rtl/functional/scenarios/controller_patterns.json` | Optional scenario-local pattern snapshot | FSM producer, consumed by RTest |

Only TXT and CSV are canonical FSM inputs. Neither the GV diagram nor the JSON
patterns participates in specification parsing. The JSON is data consumed by the native DV scenario, not an executable
testbench or observed coverage report.

Example `controller.txt` (one transition per line, optional semicolon;
blank lines and lines beginning with `#` or `//` are ignored):

```text
IDLE -> BUSY : "start_i";
BUSY -> IDLE : "done_i";
```

Example `controller.csv` (comma or semicolon-separated, no quoted fields):

```csv
StateName,busy_o
IDLE,0
BUSY,1
```

The first data row is the asynchronous active-low reset state; row order is the
binary encoding. Functional inputs are derived from guard identifiers; outputs
are single-bit registered values from the destination state. The original RTL
holds the state and corresponding outputs when no guard is active and recovers
to the reset state on an illegal encoding. The generated `state_o` exposes the
encoded state. Clock and reset use `clk_i` and `rst_ni`; they are not pattern
inputs. `state_o` and generated internal identifiers must not collide with
user signals or enum names. Native SystemVerilog elaboration remains separate.

Guards support single-bit identifiers, `0`, `1`, parentheses, `~`/`!`/`not`,
`&`/`and`, `^`/`xor`, and `|`/`or`, with SystemVerilog bitwise precedence.
Use `~(a & b)` or `~(a | b)` for NAND/NOR. The first true guard in source
order wins; an unconditional `1` must be the sole outgoing transition, as the
original RTL gives it precedence over all others. Shadowed or unsatisfiable
transitions are rejected. Compound expressions use sized one-bit literals in
RTL. The closed Chinese Postman walk requires a strongly connected graph;
terminal or disconnected graphs are not supported by this iteration. Truth
table search remains exhaustive and is intended for small boolean guards.

## Workflow

```bash
export FLEXSOC_WS="$PWD/workspace/runs/fsm_demo"
fx fsm --setup --name controller
# Edit the TXT and CSV under design/rtl/fsm/controller/.
fx fsm --validate --name controller
fx fsm --run --name controller
fx fsm --summary --name controller
fx fsm --show --name controller --json
```

| Action | Required inputs | Side effects and Result |
|---|---|---|
| `--setup` | Workspace and name | Create missing TXT/CSV only; CREATED or PRESERVED |
| `--validate` | Valid TXT/CSV | Accept their exact fingerprint; ACCEPTED |
| `--run` | Current accepted TXT/CSV | Generate SV, GV and JSON; GENERATED |
| `--summary` | Workspace and name | Read existing Evidence and recorded counts; no producer |
| `--show` | Workspace and name | Also read intact recorded patterns; no producer |

Use `--isolated` to prevent CLI preference persistence in automation, and
`--json` for the structured Result. Actions are mutually exclusive. Missing or
stale acceptance, unsafe paths, invalid input, corrupt generation Evidence or
unowned/edited output conflicts return nonzero. Setup never overwrites inputs;
invalid validation never replaces their prior acceptance. Generation produces
all artifacts in a temporary directory before publishing each file atomically.
Re-running may replace only previously recorded, unchanged outputs (or recreate
missing outputs). It never replaces unowned or edited files. A write failure
may leave partial outputs; such an interrupted generation is not accepted as
successful and the prior record will reflect changed or missing outputs.

Optional plotting is explicit, using the existing DOT artifact:

```bash
dot -Tsvg "$FLEXSOC_WS/design/rtl/fsm/controller/controller.gv" \
    -o /tmp/controller.svg
```

Graphviz is not required for generation. The producer uses the existing NumPy
and SciPy dependencies; no new dependency, simulator or launcher is needed.

## Integration with RTL

Generation stays under the FSM folder by default. To publish generated SV
copies into the existing RTL core directory, explicitly request:

```bash
fx fsm --run --name controller --publish-rtl
```

This works on a first run or after standalone generation. Once the core copies
have been recorded, repeat `--publish-rtl` on subsequent generations to keep
all recorded copies current. The flag does not modify Config or accept RTL.
For a CSR-free IP whose public top differs from the FSM module name:

```bash
fx config --init --name fsm_ip --core-file controller.sv --core-module controller
fx config --validate
fx rtl --validate
fx rtl --top --itf reg_iface
fx flist --run --itf reg_iface
fx graph --run --itf reg_iface
```

Use `fx config --core-file controller.sv --core-module controller` instead of
`--init` if Config already exists. The native RTL/Slang pipeline owns elaboration.
For a larger or CSR-enabled core, instantiate the generated FSM from authored
RTL, and use existing explicit RegGen `reg2hw`/`hw2reg` mappings. No implicit
CSR generation or binding is introduced.

## Pattern semantics and Evidence

The original BFS, shortest-path reconstruction, minimum-cost assignment
(`scipy.optimize.linear_sum_assignment`), graph balancing and Eulerian walk
remain the producer. Directed parallel edges retain their multiplicity.
Deterministically ordered adjacency and exhaustive joint truth-table selection
ensure each declared edge is selected without triggering a higher-priority
edge. No Python `eval` is used. Patterns start in the first CSV state after
reset; each entry describes one cycle and includes all functional inputs and
expected state and registered outputs, for example:

```json
{
  "from": "IDLE",
  "to": "BUSY",
  "condition": "start_i",
  "inputs": {"done_i": 0, "start_i": 1},
  "expected": {"state_o": 1, "busy_o": 1}
}
```

`design/rtl/fsm/controller` accepts only TXT/CSV. The separate
`design/rtl/fsm/controller/generation` records the consumed TXT/CSV and actual
outputs via the shared EvidenceStore. Input edits stale both records; output
edits stale generation only. Integrity and freshness remain independent of
technical `GENERATED` status. Publishing RTL may stale existing RTL Evidence;
only `fx rtl --validate` accepts the new core inventory. Neither record claims
simulation PASS, observed transition coverage, qualification, or signoff.

## Native DV integration

For a direct-pin controller, publish RTL and the native scenario together:

```bash
fx fsm --run --name controller --publish-rtl --publish-dv
# After Config, RTL, Filelist and Graph are current:
fx tb --setup --itf reg_iface
fx tb --validate --itf reg_iface
fx rtest --validate
fx rtest --run --itf reg_iface --test fsm_controller_transitions --coverage
fx rtest --show --itf reg_iface --test fsm_controller_transitions
```

The scenario loads its adjacent JSON, uses the existing `TestContext` drive,
reset and scoreboard methods, and checks reset, every planned transition and
one feasible implicit hold per state. It requires the public DUT pins to match
the generated controller (`clk_i`, `rst_ni`, `state_o`, inputs and outputs).
The reset state must have a feasible hold vector during reset release. Otherwise
standalone RTL/pattern generation remains supported; author an explicit scenario
for the actual integration timing. Embedded FSMs and CSR mappings likewise need
an authored adapter; they are not guessed by the generator.

Repeat previously used publication flags on regeneration. RTest acceptance
includes the scenario-local JSON, so edited or regenerated pattern files require
explicit revalidation. Generated scenario files are protected like generated RTL;
place independent authored tests in separate modules. No automatic TB setup,
RTest execution, review acceptance or qualification occurs.

Follow the [worked FSM IP](../../../e2e/ip/fsm.md) for the independent model,
L1 package round-trip and native RTL candidate workflow. The qualification policy
and shared DV runtime are unchanged: the existing CSR formal gate prevents
CSR-free L2 publication.

## Verification

```bash
make unit TEST=tests/unit/design/rtl/fsm
make integration TEST=tests/integration/design/rtl/fsm PYTEST_ARGS="--require-eda"
```

The original 10-state example TXT/CSV is included as a regression input. Its SV
module, package and DOT are checked against the original generator's byte
hashes. The independent Python transition reference checks the 28-step walk
and all 16 transitions. Tests cover priority, parallel edges, invalid
expressions, deterministic generation, Evidence, CLI and output protection.
Graphviz and native Slang tests use actual tools and skip explicitly when absent.
