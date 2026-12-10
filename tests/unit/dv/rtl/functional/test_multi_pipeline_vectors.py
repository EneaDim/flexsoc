"""Check the native authored Multi sequence and explicit logical capabilities."""
from scripts.run_ip_flow import FIXTURES
from scripts.run_ip_flow import verification_interfaces


def test_multi_backpressure_is_authored_in_python():
    """The scenario still contains the original backpressure and hold steps."""
    case = (FIXTURES / "multi/dv/rtl/functional/scenarios/protocol/backpressure.py").read_text()
    shared = (FIXTURES / "multi/dv/rtl/functional/scenarios/common.py").read_text()
    assert 'stall=True' in case
    assert 'loopback=True' in case
    assert 'await ctx.wait_event(' in shared
    assert 'await ctx.hold(' in shared
    assert 'await ctx.set_backpressure(' in shared
    assert 'await ctx.wait_checked(' in shared


def test_multi_binding_keeps_independent_clocks():
    """Real profile metadata names the RX source and DSP sink explicitly."""
    bindings = verification_interfaces('multi')
    assert bindings['adc_in']['clock'] == 'clk_adc_i'
    assert bindings['tx_loopback_in']['clock'] == 'clk_tx_i'
    assert 'ready' not in bindings['adc_in']
    assert bindings['symbols_out']['clock'] == 'clk_dsp_i'
    assert bindings['symbols_out']['ready'] == 'symbol_ready_i'
