"""Verify normalized TLGen-style topology without claiming generated RTL."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.interconnect.topology import Topology

FIXTURE = TEST_REPOSITORY / "tests" / "fixtures/soc/uart_tlul"


def test_valid_address_map():
    """Retain exact byte windows and declared host/device connections."""
    settings = json.loads((FIXTURE / "settings.json").read_text())
    composition = Composition.parse(json.loads((FIXTURE / "soc.hjson").read_text()), settings)
    topology = Topology.parse(json.loads((FIXTURE / "xbar.hjson").read_text()), composition, settings)
    assert topology.connections == {"uart_host": ("gpio", "timer")}
    assert topology.nodes[1].ranges == ((0x80000000, 16),)
    assert topology.nodes[2].ranges == ((0x80001000, 32),)


@pytest.mark.parametrize("case", ["overlap", "unaligned", "overflow", "size", "bad_address", "missing_endpoint",
                                  "wrong_role", "unreachable", "duplicate", "clock", "pipeline", "pass",
                                  "protocol", "width", "outstanding", "generated_name", "case", "unknown"])
def test_invalid_topology(case):
    """Refuse invalid decode windows, unsupported options and ambiguous wiring."""
    settings = json.loads((FIXTURE / "settings.json").read_text())
    composition = Composition.parse(json.loads((FIXTURE / "soc.hjson").read_text()), settings)
    document = json.loads((FIXTURE / "xbar.hjson").read_text())
    first, second = document["nodes"][1:]
    if case == "overlap":
        second["addr_range"][0]["base_addr"] = first["addr_range"][0]["base_addr"]
    elif case == "unaligned":
        second["addr_range"][0]["base_addr"] = "0x80000020"
    elif case == "overflow":
        second["addr_range"][0]["base_addr"] = "0x100000000"
    elif case == "size":
        second["addr_range"][0]["size_byte"] = "0x30"
    elif case == "bad_address":
        second["addr_range"][0]["base_addr"] = "EDIT"
    elif case == "missing_endpoint":
        second["endpoint"] = "unknown.csr"
    elif case == "wrong_role":
        second["type"] = "host"
    elif case == "unreachable":
        document["connections"]["uart_host"].pop()
    elif case == "duplicate":
        second["name"] = first["name"]
    elif case == "clock":
        second["clock"] = "other"
    elif case == "pipeline":
        second["pipeline"] = "true"
    elif case == "pass":
        second["req_fifo_pass"] = True
    elif case == "protocol":
        document["protocol"] = "axi"
    elif case == "width":
        document["data_width"] = 64
    elif case == "outstanding":
        document["max_outstanding"] = 2
    elif case == "generated_name":
        second["name"] = "s1n_0"
    elif case == "case":
        second["name"] = "Timer"
    else:
        second["unknown_option"] = True
    with pytest.raises(ValueError):
        Topology.parse(document, composition, settings)
