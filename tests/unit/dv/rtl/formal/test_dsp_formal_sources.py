"""Keep authored DSP RTL and future OpenTitan FPV source sets distinct."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import re


FIXTURES = TEST_REPOSITORY / "tests" / 'fixtures'


def test_formal_properties_are_bound_not_instantiated():
    """Preserve all twelve obligations with explicit clock/reset and bind ports."""
    expected = {
        'single': {'demo_equalizer': {'OutputStable_A', 'TapIndex_A', 'CommitIdle_A'}},
        'multi': {
            'demo_timing_recovery': {'OutputStable_A', 'TimelineStable_A', 'NoMissedPoint_A'},
            'demo_gearbox': {'WordStable_A', 'CountRange_A'},
            'demo_unpacker': {'LaneRange_A', 'SampleStable_A'},
            'demo_rx_frontend': {'LossSticky_A', 'SourceExclusive_A'},
        },
    }
    for profile, targets in expected.items():
        fixture = FIXTURES / profile
        core = fixture / 'design/rtl/core'
        formal = fixture / 'dv/rtl/formal'
        for path in core.rglob('*.sv'):
            source = re.sub(r'//[^\n]*', '', path.read_text(encoding='ascii'))
            assert not re.search(r'\b(?:assert|assume|cover|property|bind)\b|`(?:ASSERT|ASSUME|COVER)\b', source), path
        assert {p.stem for p in (formal / 'vip').glob('*.sv')} == {
            target + '_assert_fpv' for target in targets}
        assert {p.stem for p in (formal / 'tb').glob('*.sv')} == {
            target + '_bind_fpv' for target in targets}
        for target, labels in targets.items():
            checker = target + '_assert_fpv'
            source = (formal / 'vip' / (checker + '.sv')).read_text(encoding='ascii')
            binding = (formal / 'tb' / (target + '_bind_fpv.sv')).read_text(encoding='ascii')
            assert '`include "prim_assert.sv"' not in source
            assert set(re.findall(r'\b(\w+):\s*assert\b', source)) == labels
            assert len(re.findall(r':\s*assert\b', source)) == len(labels)
            clock, reset = ('clk_adc_i', 'rst_adc_ni') if target == 'demo_rx_frontend' else ('clk_i', 'rst_ni')
            assert source.count(f'always @(posedge {clock})') == 2 * len(labels)
            assert source.count(f'if ({reset})') == 2 * len(labels)
            assert set(re.findall(r'\b(\w+):\s*cover\b', source)) == {label[:-2] + '_C' for label in labels}
            assert re.search(rf'\bbind {target} {checker}\b', binding)
            ports = re.findall(r'^  input .+?\b(\w+),?$', source, re.M)
            assert ports and all(f'.{port}({port})' in binding for port in ports)
            assert all(len(line) <= 100 for line in (source + binding).splitlines())
    assert (FIXTURES.parent.parent / 'hw/ips/pkgs/prim_assert.sv').is_file()
