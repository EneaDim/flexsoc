"""Validate native CSR request boundaries without claiming simulated bus success."""
import asyncio
from types import SimpleNamespace

import pytest

from flexsoc.tasks.dv.rtl.functional.tests import AXILiteDriver, CSRDriver, RegIfaceDriver, TLULDriver, Scenario, Testbench as RuntimeTestbench


@pytest.mark.parametrize("driver_type,data_pin,addr_pin,strobe_pin", [
    (RegIfaceDriver, "reg_req_wdata", "reg_req_addr", "reg_req_wstrb"),
    (TLULDriver, "a_data", "a_address", "a_mask"),
    (AXILiteDriver, "axi_wdata", "axi_awaddr", "axi_wstrb"),
])
def test_full_word_request_boundary(driver_type, data_pin, addr_pin, strobe_pin):
    """Check actual binding widths and reject invalid requests before native I/O."""
    dut = SimpleNamespace(**{f"csr_{data_pin}": [0]*32, f"csr_{addr_pin}": [0]*8,
                             f"csr_{strobe_pin}": [0]*4})
    # AXI's native channel workers require a real simulator. Exercise only its
    # inherited static word contract with the concrete width property here.
    driver = driver_type.__new__(driver_type)
    CSRDriver.__init__(driver, dut, "csr", object(), 10000)
    def validate(address, value):
        return driver.validate_word(address, value, address_pin=addr_pin, strobe_pin=strobe_pin)
    assert validate(0, 0) == 4
    assert validate(252, 0xffffffff) == 4
    for address, value in ((-4, 0), (1, 0), (256, 0), (0, -1), (0, 1 << 32)):
        with pytest.raises(ValueError):
            validate(address, value)
    with pytest.raises(ValueError):
        asyncio.run(driver.write(1, 0))
    setattr(dut, f"csr_{strobe_pin}", [0]*3)
    with pytest.raises(ValueError, match="byte-lane widths"):
        validate(0, 0)


def test_invalid_csr_clock_is_rejected_before_native_lock():
    """Do not register a master timed by the wrong domain period."""
    async def sequence(tb):
        """No simulator traffic is needed for this binding check."""
    dut = SimpleNamespace(clk=object())
    tb = RuntimeTestbench(dut, Scenario("csr", sequence), inputs=(), outputs=())
    tb.add_clock("clk", 10000, True)
    driver = RegIfaceDriver(dut, "csr", dut.clk, 8000)
    with pytest.raises(ValueError, match="CSR clock"):
        tb.add_csr("csr", driver, "clk")
    assert not tb.drivers
