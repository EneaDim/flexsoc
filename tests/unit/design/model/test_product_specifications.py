"""Check the authored DSP specification allocations without executing scenarios."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import re

import pytest

from flexsoc.tasks.spec.documents import SpecDocuments
from flexsoc.tasks.dv.model.scenarios import ModelScenarios
from flexsoc.tasks.dv.rtl.functional.tests import scenario_sources


FIXTURES = TEST_REPOSITORY / "tests" / "fixtures"


@pytest.mark.parametrize("profile", ("single", "multi"))
def test_product_specification_traceability(profile):
    """Every CDS, TDS and technical requirement has a valid downstream allocation."""
    spec = SpecDocuments(FIXTURES / profile / "spec").read()
    assert set(spec["cds"]) == {
        ref for refs in spec["tds_to_cds"].values() for ref in refs
    }
    assert set(spec["tds"]) == {
        ref for refs in spec["requirements_to_tds"].values() for ref in refs
    }
    assert set(spec["requirements_to_tds"]) == {
        req for item in spec["testplan"].values() for req in item["requirements"]
    }


@pytest.mark.parametrize("profile", ("single", "multi"))
def test_product_specification_executable_allocations(profile):
    """Map every authored case to its declared verification requirement."""
    root = FIXTURES / profile
    spec = SpecDocuments(root / "spec").read()
    model = root / "dv/model"
    model_cases = {
        path.stem for path in ModelScenarios.scenario_paths(model / "scenarios")
    }
    # Native runners declare cases in these existing authored catalogues.
    for filename in ("scenarios.h", "scenarios.m"):
        source = (model / filename).read_text(encoding="utf-8")
        model_cases.update(re.findall(r'''["']([a-z][a-z_]+)["']''', source))
    rtl_cases = {
        path.stem for path in scenario_sources(root / "dv/rtl/functional/scenarios")
    }
    items = spec["testplan"]
    assert {case for row in items.values() for case in row["model_cases"]} == model_cases
    assert {case for row in items.values() for case in row["rtl_tests"]} == rtl_cases
    assert all(row["model_cases"] for row in items.values() if row["level"] == "L1")
    # New directed tests must explicitly own the previously open L2 items.
    directed = ("latency", "invalid_commands") if profile == "single" else ("invalid_configuration", "throughput")
    for number, name in zip((13, 14), directed):
        item = items[f"DEMO-TP-{number:03d}"]
        assert item["level"] == "L2" and tuple(item["rtl_tests"]) == (name,)
    assert all(row["model_cases"] or row["rtl_tests"] for row in items.values())
