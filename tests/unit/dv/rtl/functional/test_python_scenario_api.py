"""Static scenario contracts; simulation is covered separately with actual RTL."""
import inspect
import pytest
from flexsoc.tasks.dv.rtl.functional.tests import Register, Scenario, StreamExpectation


async def sequence(ctx):
    """Define actual coroutine syntax, without executing a simulator in Unit."""
    await ctx.send('source')
    await ctx.wait_checked('sink')
    value = await ctx.read('cfg', 'STATUS')
    await ctx.write('cfg', 'CTRL', value)


BINDINGS = {
    'source': {'direction': 'input', 'clock': 'rx', 'fields': {'data': 'x'}},
    'sink': {'direction': 'output', 'clock': 'tx', 'fields': {'data': 'y'}},
}


def test_static_config_and_native_sequence():
    """CONFIG is ordered while CONTROL is actual Python, not an operation list."""
    case = Scenario('smoke', sequence, rtl_parameters={'WIDTH': 8}, model_config={'gain': -2, 'algorithm': 'multiply'},
                    csr_config=(Register('write', 'cfg.CTRL', 1), Register('expect', 'cfg.CTRL', 1)),
                    inputs={'source': ({'data': 7},)}, expected={'sink': (StreamExpectation(({'data': 7},)),)})
    case.validate(clocks={'rx', 'tx'}, interfaces=BINDINGS)
    assert inspect.iscoroutinefunction(case.sequence)
    assert case.model_config == {'gain': -2, 'algorithm': 'multiply'}
    assert case.rtl_parameters == {'WIDTH': 8}
    assert [(op.kind, op.value) for op in case.csr_config] == [('write', 1), ('expect', 1)]
    assert not hasattr(case, 'operations')


@pytest.mark.parametrize('kwargs', [
    {'rtl_parameters': {'bad-name': 1}}, {'timeout_us': 0}, {'drain_cycles': 0}, {'seed': -1},
    {'clock_periods': {'tx': 5}}, {'clock_periods': {'unknown': 8000}},
    {'inputs': {'unknown': ({'data': 1},)}}, {'inputs': {'source': ({'wrong': 1},)}},
    {'inputs': {'source': ({'data': -1},)}}, {'expected': {}},
    {'expected': {'sink': (StreamExpectation(({'wrong': 1},)),)}},
    {'ignored_outputs': {'sink': 'conflicting policy'}},
])
def test_invalid_static_contracts(kwargs):
    """Reject invalid values and unresolved bindings before simulation."""
    options = {'inputs': {'source': ({'data': 1},)}, 'expected': {'sink': ()}}
    options.update(kwargs)
    with pytest.raises(ValueError):
        Scenario('smoke', sequence, **options).validate(clocks={'rx', 'tx'}, interfaces=BINDINGS)


@pytest.mark.parametrize('factory', [
    lambda: Register('bad', 'CTRL', 1), lambda: Register('write', 'bad name', 1),
    lambda: Register('poll', 'CTRL', 1, timeout_cycles=0),
    lambda: StreamExpectation(()), lambda: StreamExpectation(({'data': 1},), -1),
    lambda: StreamExpectation(({'data': -1},)),
])
def test_invalid_operations(factory):
    """Reject malformed CONFIG and expected frames at construction."""
    with pytest.raises(ValueError):
        factory()


def test_explicit_ignore_and_dynamic_expected():
    """An empty expected queue is checked, unlike a justified ignore policy."""
    Scenario('dynamic', sequence, expected={'sink': ()}).validate(interfaces=BINDINGS)
    Scenario('ignore', sequence, ignored_outputs={'sink': 'not exercised'}).validate(interfaces=BINDINGS)
    with pytest.raises(ValueError):
        Scenario('invalid', sequence, ignored_outputs={'sink': ''}).validate(interfaces=BINDINGS)


def test_recursive_scenario_dataset_inventory(tmp_path):
    """Track binary and extensionless input data while ignoring generated caches."""
    from flexsoc.tasks.core.evidence.sources import rtl_scenario_files
    data = tmp_path / "datasets"
    data.mkdir()
    for name in ("vectors.bin", "coefficients.dat", "payload"):
        (data / name).write_bytes(b"input")
    cache = tmp_path / "__pycache__"
    cache.mkdir()
    (cache / "compiled.pyc").write_bytes(b"cache")
    assert {path.name for path in rtl_scenario_files(tmp_path)} == {"vectors.bin", "coefficients.dat", "payload"}
