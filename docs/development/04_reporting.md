# 📊 Reporting contract

[📚 Documentation](../readme.md) · [📖 Development guide](readme.md)

*Offline reporting · Presentation contract*

**🎯 At a glance.** Render recorded engineering observations consistently without inventing results or changing acceptance.

**🎓 Learning objectives.** Distinguish identity, technical status, freshness, integrity and qualification in an offline review.

## 🧭 In this chapter

- [📊 Shared offline review](#shared-offline-review)
- [📊 IP review bundle](#ip-review-bundle)
- [🔬 Cross-abstraction verification](#cross-abstraction-verification)
- [🏭 PPA exploration](#ppa-exploration)

---

## 🧠 Engineering map

| Boundary | What to understand and inspect |
| --- | --- |
| **Read actions** | Inspect saved results; no native producer execution. |
| **Report and view** | Derive an offline explorer from the original observations. |
| **Adapters** | Own stage-specific interpretation and preserve unknown or missing values. |

> [!IMPORTANT]
> Preserve the existing engineering contracts and stage ownership. See [AGENTS.md](../../AGENTS.md) for the permanent contributor rules.

All HTML views extend `templates/reporting/base.html.j2`. The shared
`palette.css.j2`, `base.css.j2` and `theme.js.j2` own neutral surfaces,
spacing, typography, controls, semantic colors and theme switching. The
`review/`, `model/`, `rtl/` and `synthesis/` subdirectories contain only
view-specific markup and interactions. They do not duplicate the document
shell or generate technical results. Keep numerical data and paths readable,
use orange for identity, blue for selection and technical data, and reserve
semantic colors for actual recorded states. Prefer quiet navigation, visible
focus, compact tables and meaningful plots over decorative cards or effects.
The visual direction is informed by [Unslop](https://github.com/heydamir/unslop)
by Damir Sokolovsky (CC BY 4.0); no third-party code or runtime is imported. Keep identity, selected scope, operation
status, technical result, freshness, integrity, acceptance and qualification
separate. A verified hash never proves PASS.

| View | Responsibility |
| --- | --- |
| Ordinary producer | Compact execution outcome and essential measurements |
| `--summary` | Aggregate recorded state |
| `--show` | Detailed recorded Task Result and diagnostics |
| `--debug` | Explicit focused investigation, where supported |
| `--json` | Machine-readable result of the selected action |
| `--report` | Explicit offline derived explorer, where supported |
| `--view` | Generate the same HTML and request opening in a browser |
| Native output | Actual tool transcript, logs, database and provenance |

`--show`, `--summary` and JSON read actions do not launch native producers or
modify technical artifacts. Plain/Rich changes presentation, not semantics.
Model and RTL HTML explorers share the FlexSoC palette and preserve underlying
observations. Structural reports state scope, top/interface, findings,
limitations and review closure. Synthesis, timing, physical implementation and
signoff must adopt the same principles when implemented, not claim results now.

See [Model reports](../reference/03_model_and_model_tests.md#model-verification-explorer), [RTL reports](../reference/06_functional_verification.md#result-reports),
[CLI rendering](../03_workspace.md) and [Evidence](../reference/01_lifecycle_and_evidence.md).

<a name="shared-offline-review"></a>

## 📊 Shared offline review

`flexsoc.reporting.core` defines the presentation-only `flexsoc.review.v1`
snapshot (context, independent result states, limitations, typed sections and
original public Result). It renders through the shared palette and package-owned
HTML/CSS/JS templates. Tables support search, sorting, pagination and optional
numeric comparisons; structured values expand on demand. JSON is embedded
inertly and exports preserve the original recorded result. No network or native
producer is required. The renderer writes a new directory only. Adapters own
stage-specific meaning and must not infer missing metrics or claim qualification.

Model and RTL Functional keep their detailed `fx mtest --report` and
`fx rtest --report` explorers, including numerical plots, source previews,
stream/CSR inspection and original artifact links. They use the common
strict JSON encoder, palette and theme binding. Read-only summary adapters
in `reporting.verification` do not generate those reports or rerun tests.

Structural reports use recorded Graph boundary observations and explicitly
separate current authored clock domains from observations. The association view
shows clock/reset events and I/O cone clock sources, not a full connectivity
schematic. SDC checks remain structural and do not replace STA. Lint retains
per-analyzer states, diagnostic priorities and owner classification.

```bash
fx graph --view --itf tlul
fx sdc --report --itf tlul --report-output /tmp/sdc-review
fx lint --view --itf tlul
```

The original `python -m flexsoc.reporting` entry point remains available,
including Model and Functional summary adapters. Stage `--report` and
`--view` generate the whole selected stage scope; use an explicit concrete
`--itf` or the saved shared interface. Abstraction and workload also inherit
the shared CLI context. `--isolated` ignores saved selectors and does not
remember overrides.
The actions do not combine with `--run`, `--validate`, `--json` or individual
result filters. New shared snapshots use a timestamped sibling reports
folder by default (or a new explicit `--report-output` outside both input
trees). The existing detailed `mtest` and `rtest` explorers retain their
workspace-local destinations and support `--view` as an alias for
`--report --open`. Browser launch is best effort; the HTML path is printed.

CDC and RDC reports display recorded domains, rule coverage, observed crossing
associations, endpoint/source references, findings and independent review
closure. Formal reports separate BMC, prove and cover, preserve actual proof
eligibility and show recorded witness references. Reports cannot accept reviews,
start a solver or establish new qualification. Select `cdc`, `rdc` or `formal`
with `fx <stage> --report` or `fx <stage> --view`.

ASIC reports (`syn`, `sta`, `power_estimate`) use the typed public stage
readers. `--stage post_syn|post_impl` selects the exact signoff context
for STA and Power Estimate (the module entry point uses `--abstraction`). Area is in recorded Liberty units; timing is in
ns and power is in W. Per-corner counts are not summed.

Hierarchy uses mapped
instance identities, and optional per-instance power is read only from a
verified output of the selected execution. Flattened RTL attribution is not
inferred. Missing, damaged or stale records remain distinct.

Workload reports select `power_analysis` or `fusion` with `--test SCENARIO`.
The activity identity is read only from the selected analysis input inventory
and a matching GLS summary. Fusion presents recorded exact-instance matches,
not marginal energy. Use `fx ppa --view --output PATH` to open an existing specialized PPA
exploration. The dashboard can include its historical JSON snapshot via
`--exploration PATH`; it is not newly verified Evidence. Power scenarios are displayed separately. The original PPA
explorer shares the common JSON encoder and theme and retains its own axes,
scatter plot and Pareto controls. No GLS or analysis is triggered by reporting.

<a name="ip-review-bundle"></a>

## 📊 IP review bundle

```bash
fx report --view --itf tlul --stage post_syn --test smoke --output /tmp/ip-review
```

Open `index.html` from the new output directory. The overview links portable
child HTML/JSON snapshots and displays existing L1/L2 and workload-scoped L3/L4 qualification decisions
with their exact scopes. Repeat `--test` for additional authored workload
names; use `--exploration` to include a saved PPA JSON snapshot.

The dashboard
is a read-only review of the selected interface and signoff abstraction, not
an aggregate PASS decision. Missing results retain their stage status; a
reader exception is shown as UNAVAILABLE and the command exits nonzero. No
new qualification, technical producer or evidence acceptance is invoked.

<a name="cross-abstraction-verification"></a>

## 🔬 Cross-abstraction verification

The dashboard includes a `vectors` page with every recorded portable Python
Model vector in the selected workspace. It lists case, seed, exact SHA-256,
Model export status and independently recorded RTL, mapped GLS and routed GLS
results. `PASS (verified replay)` requires a current passing consumer record
with the same seed and exact sealed Model closure.

A same-named passing test
without that binding is explicitly labelled as not bound to the vector.
Missing, stale, failed and unverifiable results are not replay PASS. The page
never imports authored Scenario code or invokes producers, and an empty
vector inventory is not evidence of verification. PPA trial and source
workspace reports remain separate; transfer the sealed vector closure before
replay. This comparison does not imply formal equivalence or qualification.

<a name="ppa-exploration"></a>

## 🏭 PPA exploration

```bash
fx ppa --run --require-complete --view
fx ppa --view
# Explicit output remains supported:
fx ppa --run --itf tlul --output /tmp/ppa-exploration --require-complete --view
fx ppa --view --output /tmp/ppa-exploration
fx report --view --itf tlul --stage post_syn --test smoke \
  --exploration /tmp/ppa-exploration --output /tmp/ip-review-with-ppa
```

`fx ppa --run` uses every supported ABC profile on a fresh context unless
restricted by repeatable `--profile NAME`. Subsequent runs reuse the selected
profiles; use `fx config --unset-option ppa.profiles` to restore all profiles.
Omitted `--itf` uses the remembered interface or the only interface with SYN
settings; no guess is made if several exist. Omitted `--output` creates a fresh
sibling snapshot; `--view` reopens the last saved run or latest automatic report. See the [SYN exploration
guide](../reference/08_technology_and_synthesis.md#ppa) for a minimal Single Clock preparation.
`--activity`, `--duty` and `--path-limit`
select common vectorless assumptions and the bounded timing sample. The
source hardware settings and inputs are unchanged; CLI preferences are separate. The command exits zero only if
at least one feasible candidate has valid power; this does not assert that
every profile succeeded. With `--require-complete`, every requested trial
must have valid synthesis, timing and power measurements, including measured
negative-slack candidates. Inspect every trial and its raw result. `--view`
alone opens a saved exploration without rerunning anything. No IMPL or
automatic candidate promotion is performed.

---

## 🎓 Check your understanding

Use the actual authored inputs and recorded results to answer these questions. An explanation is more useful than an unqualified PASS claim.

1. Why is an intact result not necessarily passing or current?
2. What is the difference between a report and a producer?
3. How should a report present a metric that was never observed?

[↑ Return to the chapter index](readme.md)
