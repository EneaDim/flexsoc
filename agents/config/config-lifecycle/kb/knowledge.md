# Config and lifecycle — engineering context

This domain knowledge is intended for agents **using** FlexSoC to develop IPs
and SoCs. For changes to FlexSoC itself, follow the repository's `AGENTS.md`.
The current CLI help and stage documentation are authoritative for actual
commands and prerequisites. Engineering references below inform methodology;
they do not define additional FlexSoC features or gate policies.

## Workspace and ownership

- One run is one design context. Select it with an absolute `FLEXSOC_WS`
  environment variable in the calling shell; an explicit `--ws` overrides it
  for one invocation. Initialization and Package Load never change the parent
  shell. Never rely on a user-global selected-run file.
- `.flexsoc/settings.json` is authored design intent, including identity and
  optional clock/reset and interface bindings. Explicit Config validation
  accepts its bytes; changing authored inputs can invalidate dependent results.
- `.flexsoc/cli_settings.json` holds operational preferences, not design intent
  or acceptance. Shared selectors are `itf`, `lang`, `level`, `project_root`;
  tool, scenario and other applicable options are stage-local. Explicit options
  replace only those keys. Precedence: explicit, applicable saved, default.
- `--itf all` is an aggregate scope, not a physical interface. `--all` bypasses
  remembered view filters for one invocation. Trace L1 is interface-independent;
  L2 requires a physical interface. Package Load uses the release manifest.
- `--isolated` ignores implicit preferences and does not remember overrides;
  explicit Config preference operations remain writes. It does not isolate
  technical files. Use separate workspaces for concurrent independent agents.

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

- [FlexSoC Config](../../../../docs/config/readme.md), [Lifecycle](../../../../docs/architecture/lifecycle.md), [CLI context](../../../../docs/workspace/cli-rendering.md): implementation contracts.
- [OpenTitan development stages](https://opentitan.org/book/doc/project_governance/development_stages.html): explicit maturity and review criteria.
- [OpenTitan design verification methodology](https://opentitan.org/book/doc/contributing/dv/methodology/index.html): verification planning and evidence of exercised behavior.
- [PULP Bender](https://github.com/pulp-platform/bender): explicit source sets and reproducible dependency selection.
- [NVIDIA ACE-RTL](https://github.com/NVlabs/ACE-RTL) and [Huawei Verilax](https://github.com/huawei-csl/verilax): examples of agent-assisted RTL and model-driven engineering; not FlexSoC qualification authorities.
