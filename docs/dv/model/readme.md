# 🧪 Model verification (MTest)

`fx mtest` owns authored tests, scenario discovery, native execution, recorded
outcomes and explicit report generation. The [Model authoring guide](../../design/model/readme.md)
describes the shared source formats and numerical contracts.

## Architecture and inputs

`ModelTestsRequest` / `ModelTestsResult` cross the public API boundary;
`ModelTestsTask` owns the lifecycle. `ReferenceModel` and `ModelScenarios`
inspect actual source inventories and entry points; `PythonBackend`, `CBackend`
and `MBackend` execute the selected native runner through `ProcessRunner`.
No Spec or RTL producer is required. Model and authored tests must exist for
execution; accepted Model Evidence is not a prerequisite for an independent run.

## Lifecycle

```bash
fx mtest --setup --lang python
# Author independent expected behavior and tests before acceptance.
fx mtest --validate
fx mtest --run
fx mtest --summary
fx mtest --show
fx mtest --show --json
fx mtest --report
```

Run actual pytest, GCC or GNU Octave (the default `.m` interpreter); missing or failing
tools never constitute PASS. The latest result is under `RUN/dv/model/results/`
with native diagnostics, case outcomes and runner results. Acceptance and
execution Evidence are independent. `--show` reads recorded outcomes without
running the tests. The explicit `--report` derives a FlexSoC HTML explorer from
recorded data, not a new verification result.

See [result explorer](results_explorer.md), [plotting guidelines](plotting_guidelines.md),
[reporting](../../architecture/reporting.md) and `tests/unit/dv/model/`.
