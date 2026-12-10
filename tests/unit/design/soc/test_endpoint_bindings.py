"""Exercise the shared binding step independently of fabric-specific wiring."""
from dataclasses import replace

import pytest

from flexsoc.tasks.design.soc.composition import Composition, Endpoint, Instance
from flexsoc.tasks.design.soc.interconnect.bindings import bind_instances


def test_multiple_endpoint_bindings():
    """Keep two master interfaces and an explicit port on the same component."""
    instance = Instance("cpu", "example_core", "1.0.0", "tlul", "main", {},
                        (Endpoint("instruction", "host", "req_rsp", True),
                         Endpoint("data", "host", "req_rsp", True)),
                        {"irq_i": "timer_irq"})
    composition = Composition((instance,))
    wiring = {"cpu.instruction": {"instr_req_o": "i_req", "instr_gnt_i": "i_gnt"},
              "cpu.data": {"data_req_o": "d_req", "data_gnt_i": "d_gnt"}}
    result = bind_instances(composition, "clk", "rst_n", wiring)
    assert result == [{"module": "example_core", "name": "cpu", "parameters": {},
                       "wiring": {"clk_i": "clk", "rst_ni": "rst_n",
                                  "data_req_o": "d_req", "data_gnt_i": "d_gnt",
                                  "instr_req_o": "i_req", "instr_gnt_i": "i_gnt",
                                  "irq_i": "timer_irq"}}]
    reordered = Composition((replace(instance, endpoints=instance.endpoints[::-1]),))
    assert bind_instances(reordered, "clk", "rst_n", wiring) == result


@pytest.mark.parametrize("case", ("missing", "unknown", "duplicate", "clock", "explicit"))
def test_reject_ambiguous_endpoint_bindings(case):
    """Reject missing endpoints and multiple owners of one module port."""
    instance = Instance("dev", "example_ip", "1.0.0", "tlul", "main", {},
                        (Endpoint("csr", "device", "tlul", False),
                         Endpoint("host", "host", "req_rsp", True)), {"irq_o": "irq"})
    wiring = {"dev.csr": {"tl_i": "tlul_pkg::TL_H2D_DEFAULT", "tl_o": ""},
              "dev.host": {"req_o": "req"}}
    if case == "missing":
        del wiring["dev.csr"]
    elif case == "unknown":
        wiring["dev.other"] = {}
    elif case == "duplicate":
        wiring["dev.host"]["tl_i"] = "other"
    elif case == "clock":
        wiring["dev.host"]["clk_i"] = "other"
    else:
        wiring["dev.host"]["irq_o"] = "other"
    with pytest.raises(ValueError, match="unresolved endpoint|duplicate port"):
        bind_instances(Composition((instance,)), "clk", "rst_n", wiring)
