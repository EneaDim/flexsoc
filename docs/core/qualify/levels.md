# 🛡️ Qualification levels and engineering boundaries

Qualification is a scoped engineering attestation, not a count of completed
commands. A level identifies the engineering abstraction and the evidence
required for the claim. An attestation records the selected configuration,
interface scope, current gates and immutable input/output inventory. The
[qualification policy](readme.md) defines the implemented L1/L2 gates.

| Level | Abstraction | Engineering claim |
| --- | --- | --- |
| L1 | Functional contract | Accepted specifications, model and observed requirement coverage |
| L2 | RTL | Accepted RTL, structural and functional verification, coverage and required formal obligations |
| L3 | Synthesized netlist | Synthesis and post-synthesis signoff |
| L4 | Implemented design | Physical implementation and post-implementation signoff |
| L5 | Final physical database | Technology-specific physical signoff |

Only L1/L2 IP qualification policies are implemented. The L3–L5 descriptions
below define the intended engineering scope, not executable stage contracts,
qualification thresholds or evidence that these levels are supported today.
System qualification requires a separate explicit scope and policy; IP
attestations are inputs to that policy, not substitutes for it.

## L3 — synthesis and post-synthesis signoff

The synthesized design is the analysis boundary. A future qualification policy
must bind the netlist to its accepted RTL, synthesis settings, constraints,
technology libraries, operating conditions and actual tool versions. Logic
synthesis, technology mapping and equivalence must be distinguished from timing
and power analysis. The post-synthesis signoff scope includes:

- Static timing analysis (STA) with declared timing modes and corners, clock
  definitions, path exceptions and setup/hold constraints.
- Power estimation based on declared or propagated switching activity
  probabilities and toggle rates. Separate static/leakage and dynamic power
  where the technology model supports it; record assumptions and coverage.
- Power analysis driven by simulation VCD activity: record the simulated
  workload, observation interval, signal mapping and unmatched activity. A VCD
  represents a workload sample, not proof of worst-case activity.
- Correlated timing/power analysis on the same logical paths or mapped cells.
  Retain common identities, modes, corners, workload and provenance; do not
  combine unrelated results or double-count shared cells as total path power.

Functional equivalence and any gate-level simulation obligations must identify
which netlist, assumptions and verification scope they cover. Pre-layout
parasitic estimates and power models must not be presented as routed results.

## L4 — implementation and post-implementation signoff

The implemented design is the analysis boundary: floorplanning, placement,
clock-tree synthesis, routing and the resulting netlist/physical database.
Post-implementation signoff repeats STA, probability-based switching activity
and power estimation, VCD-based power analysis and correlated timing/power
analysis on the implemented paths. It uses the applicable extracted parasitics,
clock tree, technology libraries, constraints and operating corners. Activity
mapping and equivalence across implementation transformations must be explicit.
Post-synthesis estimates remain useful for comparison but cannot substitute for
post-implementation analysis. The repeated analyses belong to L4, not a second
post-synthesis gate.

## L5 — physical signoff

The final physical design is the analysis boundary. Physical verification must
use the selected technology's rule decks, final layout/extraction and applicable
release criteria (for example DRC, LVS, antenna, density and reliability checks
where required). The final signoff scope, responsible reviewer and unresolved
limitations must be explicit. Passing STA or power analysis at L4 does not
establish physical signoff at L5.
