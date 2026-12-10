"""Independent UART known-answer scenarios for serial frame generation."""
import pytest
from uart_model import HostRequest, HostResponse, parity_bit, uart_frame
from scenarios import cases as scenarios


@pytest.mark.parametrize("case_id", scenarios.MODEL_CASES)
def test_model_case(case_id):
    if case_id == "corners":
        for frame in scenarios.CORNER_FRAMES:
            assert uart_frame(frame.data) == list(frame.bits)
    elif case_id == "parity_reconfig":
        data = scenarios.RECONFIG_PARITY_BYTE
        assert parity_bit(data, odd=False) == 0
        assert parity_bit(data, odd=True) == 1
        assert uart_frame(data, parity=True, odd=False)[-2:] == [0, 1]
        assert uart_frame(data, parity=True, odd=True)[-2:] == [1, 1]
    elif case_id == "parity_error":
        data = scenarios.PARITY_ERROR_BYTE
        valid = uart_frame(data, parity=True, odd=True)
        bad = uart_frame(data, parity=True, odd=True, bad_parity=True)
        assert len(valid) == len(bad) == 11
        assert valid[:-2] == bad[:-2]
        assert valid[-2] != bad[-2]
    else:
        raise AssertionError(case_id)


@pytest.mark.parametrize("case_id", scenarios.HOST_CASES)
def test_host_case(case_id):
    if case_id == "read_response_format":
        data, error, expected = scenarios.READ_RESPONSE
        assert HostResponse(data=data, error=error).encode() == list(expected)
        return
    cfg = scenarios.REQUESTS[case_id]
    req = HostRequest(address=cfg.address, write=cfg.write,
                      data=cfg.data, byte_enable=cfg.byte_enable)
    expected_addr = cfg.address & ~3
    assert req.bus_outputs() == {
        "addr_o": expected_addr, "we_o": int(cfg.write),
        "wdata_o": cfg.data if cfg.write else 0,
        "be_o": (cfg.byte_enable & 0xF) if cfg.write else 0xF,
    }
    encoded = req.encode()
    assert encoded[0] == 0xA5
    assert encoded[1] == int(cfg.write)
    assert encoded[2] == (cfg.byte_enable & 0xF)
    assert encoded[3:7] == [(cfg.address >> shift) & 0xFF for shift in (0, 8, 16, 24)]
    if cfg.write:
        assert encoded[7:] == [(cfg.data >> shift) & 0xFF for shift in (0, 8, 16, 24)]
    else:
        assert len(encoded) == 7
