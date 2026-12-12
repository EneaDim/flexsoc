# FlexSoC engineering roadmap

Status: release preparation, 2026-12-12. Software baseline through AGENTS-01;
deployment is a separate checkout (DEPLOY-10-R1).
This file is the durable workstream record, not a release claim or permanent
agent instruction. Update its progress and decisions in each increment.

## 1. Engineering rules

- Keep simplicity, order, structure, modularity and scalability in balance.
  Reuse existing contracts, eliminate genuine duplication, and avoid speculative
  frameworks, duplicated settings, unnecessary wrappers and new dependencies.
- Follow AGENTS.md: CLI → API → Executor → Task → Result. One explicit producer
  per operation; no implicit setup, acceptance, repair or execution of stages.
  Preserve technical state, freshness, integrity and qualification separately.
- Write readable English code, documentation, tests, identifiers and comments.
  Explain engineering intent, units, assumptions, edge cases and non-obvious
  choices; use short docstrings and meaningful names rather than comments
  repeating each statement. Tests should reveal configuration, stimulus,
  expected results, protocol sequence and checks in reading order.
- Keep workspace CLI preferences shared where semantically compatible; actions
  and destructive operations remain explicit. Use the existing help and report
  components. Do not silently accept a review or weaken a gate.
- One incremental ZIP per coherent iteration; exact affected-path before/after
  SHA-256, changes.patch, MANIFEST.json, SHA256SUMS, verify.py and README.md.
  Reconstruct original baseline and prerequisite patches; independently apply,
  test, reverse, verify and reapply. Preserve unrelated changes. Record PASS,
  FAIL, SKIPPED, TIMEOUT and NOT_RUN accurately. Mocked observations cannot
  establish native EDA qualification. Shared integration changes require the
  approved scope; no unrelated formatting or cleanup.

## 2. Current baseline and immediate dependencies

- PPA Single Clock TL-UL SKY130, 20 ns: 18 measured profiles, 8 setup PASS.
  area3: 133817.1 cell area, +5.684 ns, 330.4537 mW vectorless.
  area8: 132250.6, +5.536 ns, 221.0174 mW, 22032 cells. Select area8 for the
  initial physical experiment; keep area3 as general default. Measurements are
  historical user logs, not reproduced in the agent environment.
- area8 smoke GLS: 31 checks, zero failures, 425 s compile, 1.73 s simulation;
  614 MB build. Power Analysis 237.264 mW, 213/70583 annotated pins (0.3%),
  37 negative total instance powers. Do not equate GENERATED with accurate
  workload power. Hold pre-CTS is advisory; reset-delay exemption is narrowly
  derived from existing Config/SDC intent. EQY deferred, not passed.
- Historical physical baseline: area8 reached GDS; total 4853.938 s, global
  routing 558 s, detailed routing 4094 s, setup +1.12333 ns, hold +0.0490467 ns,
  both TNS zero, 16/16 checkpoints, routing DRC and overflow zero, antenna
  warning GRT-0243, cell area and wirelength unavailable. The user elected
  to remove old test workspaces before the final clean native campaign.
- Deployment: DEPLOY-10-R1 native image smoke PASS, including RV32 ELF,
  Cocotb and FST/VCD. Main publication and application CI remain pending.
  Keep strict --require-eda and verify zero skips. Do not mix deploy and
  main patches.

## 3. Ordered workstreams and acceptance

| Increment | Deliverable | Acceptance / dependencies |
| --- | --- | --- |
| PLAN-01 | This durable roadmap | Reviewable, no producer changes |
| QUAL-01 | Scoped L3 attestation, optional EQY, existing qualification lifecycle | Independent of L1/L2; current accepted SYN prerequisites, mapped netlist, STA PASS, Power Estimate GENERATED, GLS PASS with checks, Power Analysis and Fusion GENERATED; stale/corrupt/missing mandatory evidence fails; known current failed EQY fails; explicit workload and limitations |
| QUAL-02 | Signoff/PPA/report/Trace integration | Honest optional EQY status, source/candidate provenance, no automatic L2 or proof claim; report reflects actual scope |
| IMPL-01 | Native phase metrics and routing diagnostics | Read existing logs/metrics, runtime, memory, congestion, DRC iteration counts; no synthetic progress |
| GLS-01/02 | Native profile benchmark and subphase metrics | Same netlist/test/seed/trace, compare -O0/-O1/-O2; real elapsed, build size, checks and valid VCD |
| POWER-01/02 | Activity annotation and Liberty diagnostics | Check hierarchy, VCD names/scopes, propagation, pin coverage and signed contributions; retain raw reports; no invented thresholds or clamping |
| DV-01/02 | Single Model and RTL scenario refactoring | Preserve all scenario IDs, requirement mapping, numerical and protocol checks, seeds and results; readable explicit scenario intent |
| VECTORS-01/02/03 | Minimal portable vectors and Model producer/RTL consumer | JSON contract, signed widths/units, exact scenario ID and seed, independent expected results, accepted artifact provenance, negative/stale tests; no new DSL or command |
| VECTORS-04 | Single impulse_response pilot | Same stimulus and expected bytes across Model, RTL and mapped GLS; separate native execution evidence; no implicit Model execution |
| DV-03/04/05, VECTORS-05 | Multi migration and other fixture alignment where necessary | Preserve existing test semantics; independent clock domains, resets, protocol timing and I/Q formatting remain explicit |
| GLS-03/04 | Verified compatible build reuse across workloads | Cache key covers netlist, cell models, TB/build inputs, parameters, toolchain, compile flags; independent test/VCD artifacts; no reuse on incompatible changes |
| VECTORS-06, POWER-03 | Cross-abstraction matrix and activity-based PPA | Same verified workload identity, no double-counted power, explicit activity coverage and limits |
| IMPL-02/03 | Controlled physical experiments and evidence-based defaults | Compare current reference to lower utilization (35%,30%), density 0.50 and 4 jobs only if memory permits; one variable at a time; no weakened routing DRC or timing gates |
| QUAL-03/04 | L4 qualification and scoped L3/L4 packaging | Current implemented netlist, extraction, routing and post-IMPL setup/hold; separate L5 physical verification; immutable scoped inventories; EQY optional with limitation |
| DOC-01/02/03 | Consolidated navigation, technical reference, end-to-end tutorials | Numbered reading order, real CLI commands/paths, links and tool versions checked; preserve technical content and remove genuine duplication |
| AGENTS-01/02 | Consolidated profiles, KB and skills | Clear ownership, authoritative upstream references, reuse common engineering rules, preserve useful ABC material |
| RELEASE-01 | Native full regression | Clean Single/Multi/GPIO/SoC workspaces, L1–L4 scope where implemented, no falsely claimed EDA PASS; deploy CI and immutable digest |

## 4. Qualification semantics

L3 is a scoped synthesized-netlist/workload claim, not a cumulative L2 claim.
Require actual accepted synthesis inputs and current verified execution records.
Do not require Model/Trace/L2 release merely to attest independent ASIC results.
Show the exact selected interface and workload; multiple workload attestations
must not overwrite each other. An optional absent EQY is NOT_RUN, not PASS.
Current negative equivalence evidence must not be hidden. A completed numerical
power analysis can carry limitations, including sparse annotation and negative
instance power. Do not imply calibrated/worst-case power or full equivalence.
L4 requires routed timing closure (including hold), not merely GDS existence.
L5 technology-specific DRC/LVS/reliability remains a separate future scope.

## 5. Verification and vectors design

Follow the fixture structure already used by the project. Separate Model and
RTL test entrypoints, group scenarios by engineering behavior (Single filtering,
adaptation, protocol, characterization; Multi frontend, timing recovery,
protocol, characterization). Small utilities own encoding, CSR programming and
reusable driver operations; avoid a common.py mega-builder hiding the test.
Keep Python/C/Octave entrypoints supported; do not create empty folders or
one-function modules without benefit. Preserve existing assertions and test IDs.

Portable vectors describe scenario identity, seed, numerical configuration,
ordered inputs and independent expected outputs. Start with readable JSON and
existing Evidence. Define integer signedness/width/scale, deterministic order,
format version and provenance. Model numerical unit tests need not be portable;
portable functional scenarios are replayed unchanged in RTL and GLS; hardware
protocol tests remain hardware-specific. Timing/handshake/reset/CSR sequencing
belongs in RTL scenarios, not in the numerical vector schema. Validate the pilot
before migrating other cases. No automatic regeneration, no expected values
obtained from the DUT, and no new general-purpose DV framework.

## 6. Documentation and agents

Consolidate by reader purpose, not arbitrary file count. Target roughly 20–30
main docs instead of the current fragmented tree, only where content remains
usable. Keep a single authoritative home per topic; preserve meaningful links
and update all internal references on rename. Use lowercase ordered filenames
`01_<name>.md`, `02_<name>.md`, etc. for the reading sequence, within each
section. Keep `readme.md` as the navigation entry where existing tooling expects
it; do not rename machine-discovered agent `profile.md`/`skill.md` contracts
without checking consumers. Number the tutorial files in pedagogical order.

Proposed reading order (final names after inventory and link audit):

- docs: readme.md, 01_installation.md, 02_architecture.md, 03_workspace.md.
- reference: 01_lifecycle.md, 02_specification.md, 03_model.md, 04_rtl.md,
  05_verification.md, 06_synthesis.md, 07_implementation.md, 08_signoff.md,
  09_qualification.md, 10_soc.md, 11_reporting.md.
- tutorials: 01_gpio.md, 02_single_clock_dsp.md, 03_multi_clock_dsp.md,
  04_processorless_soc.md, 05_processor_soc.md.
- development: 01_contributing.md, 02_testing.md, 03_deployment.md.

Each reference: purpose, engineering concepts, consumed inputs, workflow,
settings/units, output/Evidence, interpretation, limits, upstream references.
Each tutorial: requirements → model → tests/vectors → CSR/RTL → verification →
qualification, with ASIC PPA, handoff, STA/GLS/power, IMPL and post-IMPL chapters
where applicable; include explanations, selected readable code, actual commands,
expected diagnostics, review decisions and measured-vs-illustrative outputs.
Single tutorial should cover the real area3/area8/power0 trade-off. Verify
commands against CLI help and execute tutorials from clean native workspaces.

Keep agent profile (responsibility), KB (engineering knowledge) and skill
(reproducible procedure) distinct. Preserve ABC KB/recipe skills as quality
reference. Consolidate duplicated general guidance into AGENTS.md and link to
actual docs. Verify upstream references against the pinned toolchain when
writing the relevant chapter: Slang (sv-lang.com), Yosys/ABC (YosysHQ docs and
berkeley-abc/abc), OpenTitan DV (opentitan.org), Pytest (docs.pytest.org),
Cocotb (docs.cocotb.org), Verilator (verilator.org/guide), SBY/EQY (YosysHQ docs),
OpenSTA (parallaxsw/OpenSTA), OpenROAD/ORFS (official ReadTheDocs). These are
reference targets, not a completed version-specific link audit.

## 7. Progress log

- PLAN-01: roadmap authored; original archive and all 17 main prerequisite
  patches verified before/after in an isolated reconstruction.
- Next: QUAL-01. Native acceptance remains pending until actual WSL/CI results.
- QUAL-01: implemented workload-scoped L3 attestation and CLI. EQY is optional
  only when no execution exists; recorded negative, stale or corrupt proof
  blocks the decision. Existing L2 attestations require explicit renewal because
  the shared qualification source is already part of their policy fingerprint.
  Worktree: 33 focused policy/config/signoff tests and 5 existing scoped L1/L2
  tests PASS; broader combined regression TIMEOUT. Python 3.10 syntax PASS.
  Native WSL/CI verification remains pending; no EDA PASS claimed.
- Next: QUAL-02 (Signoff, PPA provenance and dashboard integration).

- CLI-02: expose absolute native and command log paths, including interrupted
  operations and plain output. Preserve relative portable Evidence paths.
  IMPL routing was interrupted after over one hour; native diagnosis pending.

- QUAL-02: align Signoff completion with required current analyses and optional
  absent EQY; include existing workload-scoped L3 decisions in the dashboard.
  The PPA handoff continues to use the original candidate workspace; no
  automatic evidence transfer. Additional source-IP provenance/Trace and
  Package integration remain separate work.

- IMPL-01: read latest raw driver and DRT logs through `fx impl --show`,
  even for interrupted attempts; report native time/memory and iteration
  violation observations separately from Evidence. No physical producer or
  settings changes. Native routing convergence remains unqualified.

- QUAL-02 follow-up: area8 reached GDS with 16 verified checkpoints, zero
  routing DRC and overflow, setup WS +1.12333 ns and hold WS +0.0490467 ns
  (ORFS native report, not independent post-IMPL STA). Runtime 4853.938 s;
  global routing 558 s and detailed routing 4094 s. Antenna warning and
  incomplete area/wirelength metrics remain open. Preserve this workspace.
- CLI-03: retain valid qualification selection after a recorded FAILED
  decision, while preserving exit 1 and rejecting invalid scope. User's L3
  blocked on stale STA, Power Analysis and Fusion; renew these only, not SYN,
  GLS or IMPL while current. EQY remains optional.

- GLS-01: expose read-only numeric attempt history using exact native log path
  matches in existing CLI process metrics. Record available compile/simulation
  durations and build bytes without modifying producer fingerprints. Native
  three-profile benchmark and GLS-02 subphase measurement remain pending.

- POWER-01 diagnostic increment: inspect the recorded VCD header and exact
  leaf-instance scope matches, without changing GLS or power producers.
  Verilator 5.050 omits underscore-prefixed names by default; this is a
  plausible cause of low direct activity coverage in Yosys-mapped netlists.
  Native header observations, expanded tracing comparison, and Liberty
  signed-power diagnostics remain open. No annotation or power accuracy
  improvement is claimed until measured.

- DV-01 initial Single Model fixture readability increment: retain the existing
  scenario hierarchy and native catalogues; make configuration, stimulus,
  independent numerical checks, acceptance windows and artifacts explicit.
  Keep scenario IDs, inputs, numerical expectations, requirements and model
  implementations unchanged. No new scenario framework or helper hierarchy.
  GLS-02 and POWER-02 remain pending native diagnostics; this fixture-only
  refactoring is independent. Octave native execution requires the user toolchain.
  Native Python: 6/6 PASS before/after; GCC: 2/2 PASS before/after with
  strict warnings. All 30 generated numerical CSV/JSON artifacts identical;
  SVG bytes not compared. Allocation/language/rounding checks: 8 PASS.
  Octave NOT_RUN (executable unavailable); L1 package workflow NOT_RUN here.

- Deployment follow-up (separate branch): the reported Doctor is now 16 OK,
  with RegGen and lowRISC imports successful. The native Cocotb integration
  failed at Verilator FST compilation because `lz4.h` was missing. DEPLOY-09
  adds runtime trace development libraries and FST/VCD native smoke; DEPLOY-10
  separates self-contained toolchain verification from full project CI on main.
  Actual Docker verification and final main alignment remain pending.

- DV-02: Single RTL scenarios now own their explicit asynchronous transfer
  and check sequence; the former generic `common.py` is replaced by the
  domain-specific `equalizer.py` with prediction, CSR and snapshot helpers.
  All 11 scenario identities, inputs, expectations, configuration and timing
  metadata remain unchanged (22 before/after comparisons at seeds 1 and 7).
  The seven rewritten sequences retain identical recorded context operations
  (14 comparisons). This uses the real numerical reference and real CSR
  template with flat authored register data, not native RegGen or EDA.
  Focused software regression: 38 PASS; native RTL/GLS NOT_RUN here.
  Next DV increment: VECTORS-01 contract and a single portable pilot.

- VECTORS-01: introduce one portable JSON contract in `tasks/dv/vectors.py`.
  Explicit case/seed, scalar or list configuration, signed integer codes and
  field widths. Use the existing Model Test artifact inventory and sealed
  execution Evidence; no new stage or settings. The reader rejects missing,
  failed, stale, corrupt and wrong-seed vectors, and returns provenance files
  for the future consumer. Existing EDA producers and fixtures unchanged.
  Focused schema and Evidence tests: 24 PASS. Native RTL/GLS NOT_RUN.

- VECTORS-02: Single Python `impulse_response` now checks the full ten-sample
  workload already used by the RTL scenario and exports the exact independent
  expected codes, numerical configuration and seed 1. The original four-point
  plot and all rounding, reset and component checks remain unchanged. Real
  native pytest through ModelTestsTask produces the JSON and seals it with
  the existing result inventory; no Model producer or RTL consumer changes.
  Pilot export and existing Python scenario contract tests: 3 PASS; the six
  native Single Python Model cases all PASS. RTL/GLS replay remains pending.

- VECTORS-03: add an opt-in `Scenario.model_vector` binding to the existing
  Python API. The verified reader's data and provenance remain one return
  value; Scenario validates identity, seed, scalar configuration and exact
  planned inputs / flattened expected output records. RTL acceptance and
  execution and GLS preparation track the consumed Model closure. Newly
  authored Model inputs also invalidate dependent Evidence, not unrelated
  legacy scenarios. No CLI flag or implicit producer call. Array-valued
  configuration and timing controls remain authored IP responsibilities.
  Generic contract/acceptance tests are software checks, not EDA results.
  Existing GLS runtime source fingerprints will become stale; preserve SYN
  and IMPL and renew only the necessary dependent analyses if using the old
  area8 workspace. Default Single RTL fixture remains unchanged until
  VECTORS-04 resolves explicit Model prerequisites and PPA trial provenance
  without imposing Model execution on unrelated standalone RTL workflows.

- Deployment: DEPLOY-10-R1 preview native smoke PASS for candidate digest
  `sha256:db6290978f6acbce6eecf0a4a073dfe6bd78ee0a0b0bfacd641c28597c731fd0`.
  RISC-V ELF32, Cocotb FST, VCD and formal smoke verified in user log.
  Publish and CI dispatch are intentionally main-only. Main alignment and
  immutable release lock remain pending.
- VECTORS-04: Single impulse_response explicitly consumes the verified Model
  vector at seed 1. Preserve all original transfer and snapshot checks.
  Explicit selected-trial handoff copies the sealed Model closure only, with
  identical Config, no overwrites and no implicit producer calls. Independent
  fixtures without replay scenarios still need no Model execution. Full Single
  catalogue acceptance now requires its Python Model vector; update test setup
  accordingly. Native RTL/GLS replay remains pending user toolchain execution.

- DV-03: Multi Model Tests now expose signed I/Q stimulus, expected open-loop
  symbols, independent Gardner/PI checks and the acquisition/tail acceptance
  windows. C tests have two explicit case functions and Octave checks have
  explicit stimulus and expected data. No model, test ID, vector or testplan
  changes. Native Python 5/5 PASS and C 2/2 PASS before/after; 51 numerical
  CSV/JSON artifacts byte-identical with optional SVG rendering disabled.
  Octave NOT_RUN (not installed here).

- DV-04: Multi RTL scenarios own their explicit ADC/TX transfer, clock
  selection, backpressure and check sequences. Replace generic common.py
  with timing.py containing numeric prediction, CSR encoders and snapshot
  helpers only. Preserve the 11 scenario IDs and all configuration, I/Q
  records, expected symbols and control behavior (22 static comparisons at
  seeds 1 and 7; 14 recorded context sequences identical). Real model and
  CSR template used with literal authored metadata; no native RegGen or
  simulator claim. Focused software regression 41 PASS.

- VECTORS-05: Multi interpolation Model preserves its component known answers
  and adds a twelve-sample complex ramp with three hand-computed interpolated
  symbols. The RTL scenario consumes the sealed I/Q vector; snapshot checks,
  gearbox specialization and clock policy remain explicit. Both Single and
  Multi full catalogues require their respective seed-1 Python vector. Existing
  native integration tests now prepare Model explicitly and check vector
  provenance in recorded RTL execution. Native RTL/GLS verification remains
  pending. The general explicit selected-trial handoff is unchanged.
  Native Python Model execution, vector handoff and consumer preparation
  pass for both pilots (Single 6 cases; Multi 5 cases). Focused fast suite
  43 PASS; 27 updated integration tests collected. Native HDL execution and
  full CI remain unverified. Aggregate pilot command hit the local tool
  timeout; both individual pilot tests subsequently passed.

- GLS-02: expose native Verilator elaboration, conversion, internal build and
  generated C++ count from preserved compile logs. Remaining Make time is
  the difference from a uniquely matched ProcessRunner measurement, not a
  separately timed compiler/linker. Read-only diagnostics; producer unchanged.
  Focused software checks: 34 PASS. Native profile benchmark, independent
  compiler/linker timing and verified cross-workload cache remain pending.
- Final regression decision: user intends to remove old local test workspaces
  and run clean Single/Multi/SoC end-to-end flows after the roadmap changes.
  Record the historical area8 GDS metrics in this plan; do not require reusing
  that physical checkpoint in the final clean qualification. Do not delete
  repositories, vendor imports, PDKs or the toolchain.

- POWER-02: enable underscore-prefixed signal and module tracing in the
  generated VCD harness used by GLS, retaining the existing RTL FST path.
  The accepted harness must contain the new trace option; GLS refuses older
  harnesses rather than regenerating them implicitly. The requested policy
  is recorded, not claimed as actual OpenSTA annotation. Compare native
  activity counts, runtime and wave size during the clean end-to-end runs.
  Signed Liberty power investigation remains pending native measurements;
  negative contributions are preserved. Focused software checks: 54 PASS,
  18 SKIPPED (native/tool prerequisites). Native HDL and power NOT_RUN.

- QUAL-03: share the mapped/routed policy in `core/qualify/asic.py`. L4
  checks the exact accepted SYN and IMPL closure, all sixteen physical phases,
  sealed nonempty final netlist/SDC/SPEF/ODB/GDS, canonical netlist identity,
  measured zero routing DRC and overflow, and current post-IMPL analyses.
  Setup and hold must both PASS; EQY remains optional only when absent in
  the selected abstraction. Native antenna warnings and power limitations
  remain explicit; L4 is not L5 or a cumulative L1–L3 claim. CLI persistence
  and dashboard include L4. L3 policy version changes and old attestations
  require explicit renewal; L2 shared-policy fingerprints also change.
  Focused software regression: 49 PASS. Actual native L4 NOT_RUN; Trace and
  Package for ASIC levels, L5, and full native regression remain pending.

- VECTORS-06: dashboard cross-abstraction vector matrix. Enumerate sealed
  portable Python vectors, identify their case/seed/hash, and report RTL,
  post-SYN GLS and post-IMPL GLS separately. A same-name PASS is not a replay
  PASS without the exact current Model closure and matching seed. Read-only,
  no imported authored Scenario code or producer invocation. Reports are
  workspace-local; no implicit PPA candidate/source join. Focused software
  regression: 56 PASS; actual native cross-abstraction runs remain pending.

- DOC-01 (navigation pass): five numbered primary tutorial pages; combine the
  duplicate GPIO walkthrough and engineering chapter, move the misplaced
  equalizer note into Single, and update relative links and Ibex CLI help.
  Preserve manual lifecycle, ASIC workflow and distinct project variants.
  Full technical reference consolidation, upstream link audit, native tutorial
  execution and agent restructuring remain pending. Updated the authored
  scenario example and helper references after the Single/Multi refactor.
  Focused documentation navigation, shell syntax and CLI help: 7 PASS.

- QUAL-04: extend compact release save/load to the sealed L3/L4 interface and
  workload inventory, with immutable scope checks. L1/L2 manifest compatibility
  remains; SoC Import still requires L2. Restoring a historical ASIC closure
  does not imply current qualification; inspect the restored scope explicitly.
  Use separate libraries for different levels/workloads of the same version.
  Native ASIC package round-trip remains pending.

- DOC-02: consolidate nine thematic tutorial chapters into three numbered
  engineering reference chapters; preserve content and update local links.
  The five primary tutorials remain the practical reading path. Keep exact
  stage semantics in the existing domain guides. Add an upstream reference
  table of checked URLs; a full audit of all legacy external links is pending.
  Correct obsolete ASIC qualification/package limitations.

- DOC-03: add the runnable Single ASIC continuation and Multi portable replay
  lab, with explicit qualification/package gates, selected-candidate handoff,
  physical QoR interpretation and references. Fix stale vector and CLI
  semantics. These instructions are reviewed against public code/help, not
  a completed native tutorial run. Native E2E remains the release gate.

- AGENTS-01: consolidate six small signoff role profiles and repetitive KB
  files into one signoff profile and technical KB, retaining all six named
  independent operational skills. Align qualification, package, vectors,
  physical engineering and CLI guidance with current contracts. Update the
  permanent coding contract for readable commented tests and numbered docs.
  No changes to native producers or qualification policy.

- RELEASE-01A: release regression consistency. Extract the read-only ASIC
  reader from the producer lifecycle, so qualification never constructs a
  Task. Allocate the existing Ethernet smoke alias to its reset requirement;
  align scenario counts and existing power-estimate setting assertions.
  Read-only tests retain exact snapshot checks; rejected execution may write
  only operational logs, never accepted inputs or technical Evidence.
  First broad unit run blocked by missing .github files in the original ZIP;
  second run (excluding only those two deployment test modules) stopped at
  8 failures, 328 passed, 12 skipped. Targeted fixes: 67 PASS, 3 SKIPPED.
  Changes to the shared ASIC producer identity require fresh ASIC Evidence;
  this is compatible with the planned clean regression.

- RELEASE-01B: replace the obsolete R023 regression document with the clean
  native campaign, including distinct release libraries and fixed-profile
  SKY130 comparison. Add a real native Single portable workload regression
  on Nangate45, explicitly deferring EQY, checking L3/L4 qualification,
  package restoration hashes and Model/RTL/GLS vector binding. Keep the
  original native EQY matrix. Its execution is NOT_RUN in this environment.
  Do not claim release closure: the full native suite, pinned lint, main
  alignment and immutable-image CI are required.
- Remaining measured optimizations (GLS-03/04 compiled simulator reuse,
  POWER-03 workload comparison and signed Liberty diagnosis, IMPL-02/03
  physical tuning, DV-05/AGENTS-02 if justified) are deferred rather than
  implemented speculatively. The existing per-result reuse is retained.
  Final documentation/agent review and legacy upstream link audit remain
  open; revise from the real tutorial results.

## Documentation rewrite

The public manual is organized around fundamentals, complete stage reference,
explicit project tutorials and contributor documentation. Its source of truth
is the CLI implementation, the owning Python Tasks, schemas, templates and
observed tests. Every rewritten chapter contains meaningful Mermaid diagrams,
full action and configuration semantics, examples, result interpretation and
limitations. Internal automation runners and development revision identifiers
are not part of the public user experience. Source and existing workspace
Evidence remain unchanged during the native regression.

- DOCREF-01: Installation (Doctor and Vendor), Architecture, Workspace/Config
  and Lifecycle/Evidence rewritten from current contracts. Superseded pages
  removed and inbound links updated. All 36 public help outputs captured for
  the audit; the four commands in this increment have option-name coverage
  checks. The Config JSON example and native-independent lifecycle tests pass.
  Existing topic guides remain accessible until their replacements are ready.
  The full settings audit of the remaining Tasks, Mermaid rendering, complete
  upstream audit and native tutorial validation remain open. Deployment and
  application Doctor implementations must be aligned at release integration.

- DOCREF-02: Specification and Model/Model Tests reference rewritten from
  CLI, document parsers, source discovery, native backends and vector reader.
  Preserve numerical and GPIO examples, replace the superseded topic pages,
  update references and run the actual documented saturation example in a
  fresh workspace. Spec acceptance, native Python execution, sealed Evidence
  and HTML report PASS. Combined focused guide, CLI and Config suite: 19 PASS.
  RTL and verification, ASIC, release/SoC, tutorials and final consolidation
  remain to be rewritten. No native HDL, Octave or C example qualification
  is implied by the documented Python test.

- DOCREF-03: RTL design reference consolidates the owning contracts for CSR, FSM,
  RTL, Filelist, Graph and SDC. Filelist/Graph run records the output and
  validate inspects it; SDC validation accepts the edited file. Remove
  superseded RTL topic pages, preserve remaining coding/layout guidance,
  and exercise the documented FSM generator and published patterns. Native
  RegGen/Slang, STA and HDL simulation remain NOT_RUN here.

- DOCREF-04: consolidate Lint, CDC and RDC in one numbered structural
  verification chapter. The 36 rule descriptions match the live catalogs,
  the static-intent example is parsed by the actual CDC parser, and the
  independent review dimensions and technical/physical limitations are
  explained. Superseded pages removed, inbound links updated. Native
  structural analysis and Mermaid rendering remain NOT_RUN here.

- DOCREF-05: consolidate Testbench, RTL Tests, Scenario/TestContext API,
  CSR access, result/waveform inspection and Coverage in one numbered
  functional verification chapter. The documented streaming example is
  loaded and checked against its declared interface contract by the actual
  scenario loader. Superseded pages removed, inbound links updated. Native
  simulation and Mermaid rendering remain NOT_RUN here.

### Native regression follow-up

The supplied WSL regression recorded lint PASS, 1030 unit PASS / 5 FAIL and 251 integration PASS / 4 FAIL. Align test expectations with the authored ten-sample impulse, Ethernet and FSM scenario inventory and current execution presentation. Resolve the ASIC diagnostic workspace from the selected CLI context, not a result-path parent count. Native reruns remain required.

### Validation lifecycle alignment

Audit public validation separately for authored and derived inputs. Config, Spec, Model, MTest, CSR, FSM, RTL, SDC, TB, RTest, Formal, SoC, PDK and the eight ASIC analysis stages with authored settings already publish acceptance. Filelist gains a preserved, editable ordered source seed via setup; Filelist/Graph validate regenerate missing or stale structure from valid inputs or renew an unchanged current record. Lint, CDC, RDC and Coverage renew current production seals without rehashing edited generated outputs. Stale analysis requires explicit run. Graph has no independent authored settings: Filelist and Config remain authoritative. No new graph template is added. Native regeneration, lint and full regression remain release gates.

- DOCREF-06: numbered Formal reference consolidates the exact configuration, CLI, CSR generated obligations, native property and engine contract, and an explicit tiny IP checker/bind exercise. Documented defaults and native declaration inventory checked by the actual parser. No native proof or Mermaid rendering claimed. Superseded formal and RTL overview pages removed with updated links.

- DOCREF-07: consolidate PDK, SYN/ABC, PPA and IMPL in numbered technology/synthesis
  and physical implementation chapters. Former stage paths are navigation-only
  links to preserve existing inbound references. The Single Clock DSP exercise
  prepares the real Filelist, Graph and SDC explicitly before comparing mapped
  candidates. Document explicit numeric-attempt replacement, reuse and
  preservation, all 18 recipes, settings and the 16 physical checkpoints.
  No producer, shared infrastructure or RTL changes. Native execution and
  full tutorial acceptance remain external verification requirements.

- DOCREF-08: consolidate independent STA, vectorless estimate, activity-based
  power and exact-instance Fusion; document settings, attempt policy and
  fixed-requirement Single Clock timing investigation. Native acceptance remains open.

- DOCREF-09: consolidate GLS, EQY and read-only Signoff, preserving workload
  identity, build profiles, proof bounds, native diagnostic and aggregate
  semantics. Native GLS and EQY qualification remain external checks.

- DOCREF-10: consolidate Trace, scoped L1–L4 qualification, compact release,
  offline reporting and SoC composition into numbered chapters; preserve lab
  navigation and separate historical restore from qualification. Native system
  verification, complete tutorial rewrite and final consolidation remain open.

- DOCREF-11: promote Ethernet to the first primary tutorial, retain GPIO
  quickstart and regression, document the manual ASIC producer sequence,
  preserve detailed Multi and SoC exercises. Native qualification remains
  an external engineering session; inspect Ethernet Trace issues rather
  than assuming all authored cases imply L2 closure.

- DOCREF-12: consolidate numbered reference navigation, cover the actual
  public command inventory in guide regression, validate the Ethernet
  scenario catalogue with the real loader, and document the reviewed E2E
  feedback-to-knowledge procedure in the existing shared agent material.
  Former stage navigation paths were retained temporarily. The current
  navigation policy links directly to the owning reference section; redundant
  redirect pages are removed.
  Full native tutorial qualification, upstream links, Mermaid rendering and
  pinned release regressions remain external verification requirements.
