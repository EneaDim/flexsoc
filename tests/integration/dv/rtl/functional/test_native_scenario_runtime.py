"""Verify native ready/valid behavior through the public FlexSoC lifecycle."""
from tests.support.cli import CLIClient
import importlib.util
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

import pytest


def author_runtime_case(cli: CLIClient, run: Path, case: str) -> None:
    """Author a small ready/valid DUT and independent scenario; accept only Config."""
    common = ("--ws", run, "--isolated")
    cli.execute("config", "--init", "--name", "demo", *common).require()
    settings = run / ".flexsoc/settings.json"
    config = json.loads(settings.read_text())
    # Use an arbitrary named clock and reset, and no CSR. The harness must be
    # derived from the elaborated boundary and authored protocol bindings.
    config.update(csr_banks={}, clock_domains=[{
        "name": "main", "clock": "clk", "reset": "rst_n",
        "reset_polarity": "active_low", "period_ns": 10,
    }], verification_interfaces={
        "source": {"direction": "input", "clock": "clk", "valid": "in_valid",
                   "ready": "in_ready", "fields": {"data": "in_data"}},
        "sink": {"direction": "output", "clock": "clk", "valid": "out_valid",
                 "ready": "out_ready", "fields": {"data": "out_data"}},
    })
    settings.write_text(json.dumps(config))
    cli.execute("config", "--validate", *common).require()
    folder = run / "dv/rtl/functional/scenarios"
    folder.mkdir(parents=True)
    (folder / '__init__.py').write_text('"""Authored test package."""\n')
    (folder / 'smoke.py').write_text('''from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation

async def sequence(ctx):
    """Exercise the output sink while monitoring both actual transfers."""
    if CASE == 'empty':
        return
    if CASE == 'late_cycle':
        await ctx.wait_cycles('clk', 3)
        await ctx.at_cycle('clk', 0)
    if CASE == 'concurrent_error':
        async def broken():
            raise AssertionError('native task error')
        await ctx.parallel(ctx.wait_cycles('clk', 20), broken())
    accepted = ctx.subscribe('source')
    await ctx.set_backpressure('sink', False)
    await ctx.send('source', ({'data': 7},))
    assert await ctx.receive(accepted) == {'data': 7}
    await ctx.wait_event('clk', 'out_valid')
    await ctx.hold('sink', 3)
    await ctx.set_backpressure('sink', True)
    if CASE == 'extra':
        await ctx.send('source', ({'data': 9},))
    if CASE != 'missing':
        await ctx.wait_checked('sink')

def build(seed=1):
    """Use a real expected transfer queue, deliberately invalid for negative tests."""
    values = () if CASE == 'empty' else ({'data': 99 if CASE == 'mismatch' else 7},)
    if CASE == 'missing':
        values += ({'data': 8},)
    frames = (StreamExpectation(values),) if values else ()
    return Scenario('smoke', sequence, seed=seed, expected={'sink': frames}, timeout_us=5)
'''.replace('CASE', repr(case)))
    rtl = run / "design/rtl/core/demo_core.sv"
    rtl.parent.mkdir(parents=True)
    rtl.write_text('''`timescale 1ns/1ps
module demo_core (
  input logic clk,
  input logic rst_n,
  input logic in_valid,
  input logic out_ready,
  input logic [7:0] in_data,
  output logic in_ready,
  output logic out_valid,
  output logic [7:0] out_data
);
  assign in_ready = !out_valid || out_ready;
  always_ff @(posedge clk) begin
    if (!rst_n) begin out_valid <= 0; out_data <= 0; end
    else if (in_ready) begin out_valid <= in_valid; if (in_valid) out_data <= in_data; end
  end
endmodule
''')


@pytest.mark.integration
@pytest.mark.parametrize('case', ('pass', 'mismatch', 'extra', 'missing', 'empty', 'concurrent_error', 'late_cycle'))
def test_real_monitor_scoreboard_and_native_sequence(tmp_path, case):
    """Verify native execution, backpressure and real negative simulator outcomes."""
    missing = [tool for tool in ('slang', 'make', 'verilator', 'cocotb-config') if not shutil.which(tool)]
    if importlib.util.find_spec('cocotb') is None:
        missing.append('cocotb')
    if missing:
        pytest.skip('real native runtime prerequisites missing: ' + ', '.join(missing))
    run = tmp_path / "run"
    cli = CLIClient()
    common = ("--ws", run, "--isolated")
    author_runtime_case(cli, run, case)
    # Exercise the actual producers. No handwritten Makefile or substitute
    # simulator inputs can bypass the Filelist/Graph/TB contract.
    cli.execute("rtl", "--validate", *common).require()
    for args in (("rtl", "--top"), ("flist", "--run"),
                 ("graph", "--run"), ("tb", "--setup"), ("tb", "--validate")):
        cli.execute(*args, "--itf", "reg_iface", *common).require()
    cli.execute("rtest", "--validate", *common).require()
    result = cli.execute("rtest", "--run", "--itf", "reg_iface", "--test", "smoke",
                         "--json", *common)
    output = run / "dv/rtl/functional/interfaces/reg_iface/results/smoke"
    log = output / "sim.log"
    diagnostics = result.stdout + "\n" + result.stderr
    if log.is_file():
        diagnostics += "\n" + log.read_text()
    # A compilation/import failure cannot satisfy a negative verification case.
    report = output / "results.xml"
    assert report.is_file(), diagnostics
    assert result.exit_code == (0 if case == "pass" else 1), diagnostics
    payload = result.json()
    status = "PASS" if case == "pass" else "FAIL"
    assert payload["status"] == status and payload["evidence_state"] == "CLEAN", diagnostics
    record = output / "run.json"
    before = record.read_bytes(), record.stat().st_mtime_ns
    shown = cli.execute("rtest", "--show", "--itf", "reg_iface", "--test", "smoke",
                        "--json", *common).require().json()
    assert shown["status"] == status and shown["evidence_state"] == "CLEAN"
    assert before == (record.read_bytes(), record.stat().st_mtime_ns)
    tests = ET.parse(report).findall('.//testcase')
    assert len(tests) == 1, diagnostics
    trace = [json.loads(line) for line in (output / 'control.jsonl').read_text().splitlines()]
    assert trace[-1]['op'] == 'complete', diagnostics
    if case == 'pass':
        assert trace[-1]['status'] == 'PASS', diagnostics
        assert tests[0].find('failure') is None
        assert (output / 'accepted/source.vec').read_text() == '07\n'
        assert (output / 'actual/sink.vec').read_text() == '07\n'
    else:
        assert trace[-1]['status'] == 'FAIL', diagnostics
        assert tests[0].find('failure') is not None or tests[0].find('error') is not None, diagnostics
        expected_error = {'mismatch': 'got=', 'extra': 'unexpected output', 'empty': 'no functional',
                          'concurrent_error': 'native task error', 'late_cycle': 'missed functional cycle'}.get(case)
        if expected_error:
            assert expected_error in trace[-1]['error'], diagnostics
        else:
            assert trace[-1]['pending']['sink'] == 1, diagnostics
