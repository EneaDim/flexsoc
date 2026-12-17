"""Load authored scenarios and verify their explicit Model provenance in the framework."""

from pathlib import Path

from flexsoc.tasks.dv.vectors import load_verified_vectors

from flexsoc.templates.dv.rtl.functional.support.scenario import (
    Register as Register,
    Scenario as Scenario,
    StreamExpectation as StreamExpectation,
    is_scenario_module as is_scenario_module,
    scenario_sources as scenario_sources,
    load_scenario as _load_scenario,
    _IDENTIFIER as _IDENTIFIER,
    _value as _value,
)


def load_scenario(folder: str | Path, name: str, *, seed: int | None = None) -> Scenario:
    """Accept only independently sealed Model data when used by a FlexSoC stage."""
    scenario = _load_scenario(folder, name, seed=seed)
    vector = scenario.model_vector
    if vector is None:
        return scenario
    root = Path(folder).resolve()
    if root.parts[-4:] != ("dv", "rtl", "functional", "scenarios"):
        raise ValueError("Model vector replay requires a canonical workspace")
    run = root.parents[3]
    filename = f"{name}-{scenario.seed}.json"
    # Local readers return the actual vector path; existing authored callers may
    # already include the full seal closure. Verify either against the same store.
    candidates = [runner for runner in ("python", "c", "octave", "matlab")
                  if run / "dv/model/results" / runner / "vectors" / filename in vector.dependencies]
    if not candidates:
        raise ValueError("Model vector path disagrees with scenario identity")
    for runner in candidates:
        verified = load_verified_vectors(run, name, scenario.seed, runner=runner)
        if vector.data == verified.data:
            # Preserve the generated support's own class identity. The backend
            # supplies provenance; no simulator needs an EvidenceStore import.
            scenario.model_vector = type(vector)(verified.data, verified.dependencies)
            return scenario
    raise ValueError("Model vector data disagrees with sealed execution")
