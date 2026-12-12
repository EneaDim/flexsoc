# Config and lifecycle — engineering context

This domain knowledge is intended for agents **using** FlexSoC to develop IPs
and SoCs. For changes to FlexSoC itself, follow the repository's `AGENTS.md`.
The current CLI help and stage documentation are authoritative for actual
commands and prerequisites. Engineering references below inform methodology;
they do not define additional FlexSoC features or gate policies.

## Workspace and ownership

- One run is one design context. Selection order: explicit `--ws`,
  directory discovery, then absolute `FLEXSOC_WS` as a fallback.
  The nearest configured ancestor is selected. Initialization and Package Load
  never change the parent shell. Never rely on a user-global selected-run file.
  Shared hardware/toolchain paths default to the enclosing FlexSoC checkout.
- `.fx/settings.json` is authored design intent, including identity and
  optional clock/reset and interface bindings. Explicit Config validation
  accepts its bytes; changing authored inputs can invalidate dependent results.
- `.fx/cli_settings.json` holds operational preferences, not design intent
  or acceptance. Shared selectors are `itf`, `lang`, `project_root`, `stage`
  and `test`; other applicable options are stage-local. Explicit options
  replace only those keys. Precedence: explicit, applicable saved, default.
  Qualification level is never remembered; old `shared.level` is ignored.
  Select level on Trace, Qualify and Package, not Config.
- `--itf all` is an aggregate scope, not a physical interface. `--all` bypasses
  remembered view filters for one invocation. Trace L1 is interface-independent;
  L2 requires a physical interface. Package Load uses the release manifest.
- `--isolated` ignores implicit preferences and does not remember overrides;
  explicit Config preference operations remain writes. It does not isolate
  technical files. Use separate workspaces for concurrent independent agents.

## Progressive hardware intent

- L1 can begin with identity alone. Define hardware intent when actual RTL,
  CSR or verification consumers require it, not to initialize a Model.
- `--clock`, `--reset`, `--period`, `--async` and `--sync` edit authored
  settings transactionally; only `--validate` accepts them. `--discover ITF`
  reads verified current Graph candidates and adds missing bindings without
  overwriting existing intent. No periods or external clock relations can
  be inferred from Slang alone.
- Unknown clock pairs remain timed in generated SDC. An explicit asynchronous
  exception is not evidence of CDC closure. A reset association must match
  observed usage and polarity when proven; ambiguous observations require review.
- Config still accepts the complete file, so a hardware edit invalidates the
  previous L1 attestation; requalify explicitly using current functional
  Evidence. Refresh stale Filelist/Graph inputs before downstream consumption.
- `period_ns` still feeds TB defaults, generated SDC and the fastest-clock ABC
  target. Relaxing it is a separate timing experiment, not full-speed protocol
  qualification. Keep nominal simulation requirements and scenario checks.

## Explicit lifecycle and engineering claims

Stage ownership is independent. Setup scaffolds owned editable sources, then
users author intent. Validate checks the stage contract; run executes the
actual producer; summary/show inspect records. Consult the stage guide for
which actions exist and whether validation accepts authored or generated files.
Do not implicitly run another stage, replace user work, repair or accept an
artifact just to obtain a successful status.

Specifications, requirements and test plans define the intended behavior. An
independent functional model, RTL verification, formal analysis and physical
implementation address different questions. A testbench PASS does not prove
unexpressed requirements. Keep traceability across these activities. Missing
optional work is a gap to report, not a reason to block unrelated technical
work. Missing actual producer inputs or failed checks remain errors. Only the
explicit qualification policy determines mandatory gates for a selected scope.
Never invent links, waivers, coverage, tool results, or acceptance records.

Keep technical result, freshness and integrity independent. CLEAN or VERIFIED
is not functional PASS; an old PASS may be STALE. A qualification attestation
is a scoped decision based on actual evidence, not universal signoff. Package
publishes or loads that scope; it does not requalify automatically.

## References

- [FlexSoC Config](../../../../docs/03_workspace.md), [Lifecycle](../../../../docs/reference/01_lifecycle_and_evidence.md), [CLI context](../../../../docs/03_workspace.md): implementation contracts.
- [OpenTitan development stages](https://opentitan.org/book/doc/project_governance/development_stages.html): explicit maturity and review criteria.
- [OpenTitan design verification methodology](https://opentitan.org/book/doc/contributing/dv/methodology/index.html): verification planning and evidence of exercised behavior.
- [PULP Bender](https://github.com/pulp-platform/bender): explicit source sets and reproducible dependency selection.
- [NVIDIA ACE-RTL](https://github.com/NVlabs/ACE-RTL) and [Huawei Verilax](https://github.com/huawei-csl/verilax): examples of agent-assisted RTL and model-driven engineering; not FlexSoC qualification authorities.

New workspace metadata is `.fx/`. A historical sealed release may retain
`.flexsoc/`; never rename or reseal it to change its metadata layout. Automatic
workspace discovery recognizes only `.fx/settings.json`; explicit `--ws` and
`FLEXSOC_WS` can select historical workspaces.
