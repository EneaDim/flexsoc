"""Check the native authored Multi sequence and explicit logical capabilities."""
from scripts.run_ip_flow import FIXTURES
from scripts.run_ip_flow import verification_interfaces


def test_multi_backpressure_is_authored_in_python():
    """The scenario still contains the original backpressure and hold steps."""
    case = (FIXTURES / "multi/dv/rtl/functional/scenarios/protocol/backpressure.py").read_text()
    assert "await tb.send('tx_loopback_in'" in case
    assert 'await tb.wait_event(' in case
    assert 'await tb.hold(' in case
    assert 'await tb.set_backpressure(' in case
    assert 'await tb.wait_checked(' in case


def test_multi_binding_keeps_independent_clocks():
    """Real profile metadata names the RX source and DSP sink explicitly."""
    bindings = verification_interfaces('multi')
    assert bindings['adc_in']['clock'] == 'clk_adc_i'
    assert bindings['tx_loopback_in']['clock'] == 'clk_tx_i'
    assert 'ready' not in bindings['adc_in']
    assert bindings['symbols_out']['clock'] == 'clk_dsp_i'
    assert bindings['symbols_out']['ready'] == 'symbol_ready_i'


def test_authored_fixture_sequences_use_testbench_directly():
    """Keep the authored verification boundary visible in every shipped fixture."""
    import ast

    for path in FIXTURES.rglob('*.py'):
        if '/dv/rtl/functional/scenarios/' not in path.as_posix():
            continue
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == 'sequence':
                arg = node.args.args[0]
                assert arg.arg == 'tb', path
                assert isinstance(arg.annotation, ast.Name) and arg.annotation.id == 'Testbench', path
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                assert not (node.value.id == 'tb' and node.attr == 'tb'), path
