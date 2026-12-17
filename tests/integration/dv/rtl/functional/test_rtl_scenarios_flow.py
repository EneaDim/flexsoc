"""Real RegGen-backed Python RTL scenario discovery, validation and Evidence."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings

import importlib.util
import json

import pytest
from flexsoc.interfaces.cli.main import FlexSoCCLI


def _require_reggen():
    missing = [name for name in ('hjson', 'mako', 'mistletoe')
               if importlib.util.find_spec(name) is None]
    repository = TEST_REPOSITORY
    if missing or not (repository / 'vendor/opentitan_reggen/util/regtool.py').is_file():
        pytest.skip('real RegGen prerequisites unavailable: ' + ', '.join(missing))


def _scaffold(tmp_path, monkeypatch, profile):
    _require_reggen()
    repository = TEST_REPOSITORY
    monkeypatch.chdir(repository)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    run = tmp_path / 'run'
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(['config', '--init', '--ws', str(run), '--name', 'demo']) == 0
    from scripts.run_ip_flow import verification_interfaces
    settings = run / '.fx/settings.json'
    doc = json.loads(settings.read_text())
    doc['verification_interfaces'] = verification_interfaces(profile)
    doc["clock_domains"] = fixture_settings(profile)["clock_domains"]
    doc["csr_banks"] = fixture_settings(profile)["csr_banks"]
    if not doc.get("clock_domains"):
        doc["clock_domains"] = fixture_settings(profile)["clock_domains"]
    seed_fixture(run, profile, 'design/rtl/csr', 'design/model', 'dv/model', 'dv/rtl/functional')
    settings.write_text(json.dumps(doc))
    assert cli(['config', '--validate']) == 0
    for args in (('csr', '--validate'), ('csr', '--py'),
                 ('model', '--validate'),
                 ('mtest', '--run'),
                 ('rtest', '--setup'), ('rtest', '--validate')):
        assert cli(list(args)) == 0, args
    return cli, run


@pytest.mark.parametrize('profile', ('single', 'multi'))
def test_rtest_accepts_python_and_reads_without_simulation(tmp_path, monkeypatch, capsys, profile):
    """Validate authored scenarios and prove views do not execute their Python."""
    cli, run = _scaffold(tmp_path, monkeypatch, profile)
    authored = run / 'dv/rtl/functional/scenarios'
    assert (authored / 'smoke.py').is_file()
    before = {path: path.stat().st_mtime_ns for path in authored.glob('*.py')}
    capsys.readouterr()
    assert cli(['rtest', '--show', '--test', 'smoke', '--json']) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc['scenarios']['smoke'] == 'CLEAN'
    assert doc['status'] == 'NOT_RUN'
    assert before == {path: path.stat().st_mtime_ns for path in authored.glob('*.py')}
    assert not any((run / 'dv/rtl/functional').rglob('*.vec'))
    assert cli(['rtest', '--run', '--itf', 'reg_iface', '--test', 'smoke']) != 0
    assert cli(['rtest', '--run', '--test', 'smoke']) == 2


@pytest.mark.parametrize('profile', ('single', 'multi'))
def test_rtest_authored_change_invalidates_scenario_evidence(tmp_path, monkeypatch, capsys, profile):
    """Explicit validation accepts edits without implicitly running a simulator."""
    cli, run = _scaffold(tmp_path, monkeypatch, profile)
    source = run / 'dv/rtl/functional/scenarios/smoke.py'
    original = source.read_text()
    source.write_text(original + '\nraise RuntimeError("must not execute on read")\n')
    capsys.readouterr()
    assert cli(['rtest', '--summary', '--json']) == 0
    record = json.loads(capsys.readouterr().out)
    assert record['scenarios']['smoke'] == 'STALE'
    assert cli(['rtest', '--validate']) != 0
    source.write_text(original + '\n# author edit\n')
    assert cli(['rtest', '--setup']) == 0
    assert source.read_text().endswith('# author edit\n')
    assert cli(['rtest', '--validate']) == 0
    capsys.readouterr()
    assert cli(['rtest', '--show', '--test', 'smoke', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['scenarios']['smoke'] == 'CLEAN'


@pytest.mark.parametrize("explicit_clock", (False, True))
@pytest.mark.parametrize("nested", (False, True))
def test_authored_contract_through_cli_without_eda(tmp_path, monkeypatch, capsys, explicit_clock, nested):
    """Exercise real Python acceptance and read-only views on a literal authored fixture."""

    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    run = tmp_path / 'run'
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(['config', '--init', '--ws', str(run), '--name', 'demo']) == 0
    config = run / '.fx/settings.json'
    values = json.loads(config.read_text())
    if explicit_clock:
        values['clock_domains'] = [{'name': 'main', 'clock': 'clk_i', 'reset': 'rst_ni',
                                     'reset_polarity': 'active_low'}]
    else:
        values.pop('clock_domains', None)
    values["csr_banks"] = {}
    config.write_text(json.dumps(values))
    assert cli(['config', '--validate']) == 0
    root = run / 'dv/rtl/functional'
    scenarios = root / 'scenarios'
    scenarios.mkdir(parents=True)
    (scenarios / '__init__.py').write_text('"""Authored scenarios."""\n')
    (scenarios / 'common.py').write_text('"""Shared authored inputs."""\n')
    package = scenarios / 'protocol' if nested else scenarios
    if nested:
        package.mkdir()
        (package / '__init__.py').write_text('\"\"\"Protocol cases.\"\"\"\n')
    source = package / 'smoke.py'
    source.write_text('from flexsoc.tasks.dv.rtl.functional.tests import Scenario\n'
                      'async def sequence(ctx):\n'
                      '    await ctx.drive("clk_i", data_i=1)\n'
                      '    await ctx.check_signals("clk_i", data_o=1)\n'
                      'def build(seed=1):\n'
                      '    return Scenario("smoke", sequence, seed=seed)\n')
    assert cli(['rtest', '--setup']) == 0
    assert not (scenarios / 'functional.py').exists()
    assert cli(['rtest', '--validate']) == 0
    before = {p: p.read_bytes() for p in run.rglob('*') if p.is_file()}
    capsys.readouterr()
    assert cli(['rtest', '--show', '--test', 'smoke', '--json']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['scenarios'] == {'smoke': 'CLEAN'}
    assert any(path.endswith('/common.py') for path in result['sources'])
    assert result['status'] == 'NOT_RUN'
    assert before == {p: p.read_bytes() for p in run.rglob('*') if p.is_file()}
    assert cli(['rtest', '--run', '--itf', 'reg_iface', '--test', 'smoke']) != 0
    assert not (root / 'interfaces').exists()
    source.write_text(source.read_text() + '\nraise RuntimeError("read must not import")\n')
    capsys.readouterr()
    assert cli(['rtest', '--summary', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['scenarios']['smoke'] == 'STALE'
    assert cli(['rtest', '--validate']) != 0


def test_show_interfaces_describes_configured_payloads_without_imports(tmp_path, capsys, monkeypatch):
    """Use public CLI and compare every workspace byte before and after the read."""
    cli = FlexSoCCLI()
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    values["clock_domains"] = [{"name": "sys", "clock": "clk_i"}]
    values["verification_interfaces"] = {
        "left": {"direction": "input", "clock": "clk_i", "valid": "v_i",
                 "fields": {"sample": "a_i", "coefficient": "b_i"}},
        "right": {"direction": "output", "clock": "clk_i", "valid": "v_o", "ready": "r_i",
                  "fields": {"result": "y_o"}},
    }
    settings.write_text(json.dumps(values))
    assert cli(["config", "--validate"]) == 0
    folder = run / "dv/rtl/functional/scenarios"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text('raise RuntimeError("must not import package")\n')
    (folder / "common.py").write_text('raise RuntimeError("must not import helper")\n')
    (folder / "smoke.py").write_text('raise RuntimeError("must not import scenario")\ndef build(seed=1): pass\n')
    before = {path: path.read_bytes() for path in run.rglob("*") if path.is_file()}
    capsys.readouterr()
    assert cli(["rtest", "--show", "--interfaces", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)["interface_contract"]
    assert data["config"] == str(settings)
    assert data["interfaces"]["left"]["record_example"] == {"sample": 0, "coefficient": 0}
    assert data["interfaces"]["left"]["protocol"] == "valid"
    assert data["interfaces"]["right"]["protocol"] == "ready_valid"
    assert cli(["rtest", "--show", "--interfaces", "--plain"]) == 0
    text = capsys.readouterr().out
    assert "sample -> a_i" in text and "coefficient -> b_i" in text
    assert cli(["rtest", "--list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["tests"] == ["smoke"]
    assert before == {path: path.read_bytes() for path in run.rglob("*") if path.is_file()}
    assert cli(["rtest", "--show", "--interfaces", "--test", "smoke"]) == 2
