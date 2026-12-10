"""Exercise the strict composition contract and real HJSON parser."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json

import pytest

from flexsoc.tasks.design.soc.composition import Composition, read_hjson

FIXTURE = TEST_REPOSITORY / "tests" / "fixtures/soc/uart_tlul"


def test_selected_instances():
    """Normalize exact selections without incorporating unrelated wiring."""
    settings = json.loads((FIXTURE / "settings.json").read_text())
    document = json.loads((FIXTURE / "soc.hjson").read_text())
    composition = Composition.parse(document, settings)
    assert [item["name"] for item in composition.selections()] == ["gpio0", "timer0", "uart0"]
    assert composition.selections()[-1]["parameters"] == {"EnableHost": 1}
    document["instances"][0]["ports"]["rx_i"] = "renamed_input"
    assert Composition.parse(document, settings).selections() == composition.selections()


@pytest.mark.parametrize("case", ["unknown", "duplicate", "version", "vendor", "interface", "domain",
                                  "parameter", "endpoint", "port", "schema", "kind"])
def test_reject_invalid_composition(case):
    """Reject ambiguous and unsupported authored facts before resolving packages."""
    settings = json.loads((FIXTURE / "settings.json").read_text())
    document = json.loads((FIXTURE / "soc.hjson").read_text())
    instance = document["instances"][0]
    if case == "unknown":
        instance["magic"] = 1
    elif case == "duplicate":
        document["instances"].append(instance)
    elif case == "version":
        instance["source"]["version"] = "../../latest"
    elif case == "vendor":
        instance["source"]["type"] = "vendor"
    elif case == "interface":
        instance["interface"] = "axi_lite"
    elif case == "domain":
        instance["domain"] = "unknown"
    elif case == "parameter":
        instance["parameters"]["EnableHost"] = True
    elif case == "endpoint":
        instance["endpoints"].append(instance["endpoints"][0])
    elif case == "port":
        instance["ports"]["rx_i"] = False
    elif case == "schema":
        document["schema"] = True
    else:
        settings["kind"] = "ip"
    with pytest.raises(ValueError):
        Composition.parse(document, settings)


def test_hjson_grammar_and_duplicate_keys(tmp_path):
    """Use the real pinned HJSON parser, including unquoted fields and comments."""
    pytest.importorskip("hjson", reason="pinned HJSON dependency is required")
    path = tmp_path / "input.hjson"
    path.write_text("{\n // A comment\n name: test\n nested: { flag: true }\n}\n")
    assert read_hjson(path) == {"name": "test", "nested": {"flag": True}}
    path.write_text('{"nested":{"flag":true,"flag":false}}')
    with pytest.raises(ValueError, match="duplicate HJSON key"):
        read_hjson(path)
