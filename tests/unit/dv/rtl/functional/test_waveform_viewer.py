"""Check real waveform declarations, layout selection and child display settings."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY

import ast
import socket

import pytest

from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsRequest, WaveformViewer


# Authored parser input, not a purported simulator result. Aliased variables,
# arbitrary hierarchy prefix, and unrelated bank/domain names exercise discovery.
VCD = '''$timescale 1ps $end
$scope module ROOT $end
$scope module widget_tb $end
$var wire 1 ! fast_i $end
$var wire 1 " clear_i $end
$var wire 1 # request_i $end
$var wire 8 % word_i [7:0] $end
$var wire 8 & word_o[7:0] $end
$var wire 1 ' response_o $end
$var wire 1 ( control_axi_awvalid $end
$var parameter 32 ) WIDTH [31:0] $end
$scope module u_dut $end
$var wire 1 ! fast_i $end
$var wire 1 * internal $end
$upscope $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
1"
0#
b00000000 %
b00000000 &
0'
0(
b1000 )
0*
$end
#5
1!
#10
0!
b00000001 %
#15
1!
b00000001 &
'''


def test_dump_hierarchy_and_groups(tmp_path):
    """Use actual names, preserve vector ranges and avoid duplicate top-level aliases."""
    path = tmp_path / "wave.vcd"
    path.write_text(VCD)
    signals, info = WaveformViewer.inspect_vcd(path)
    assert info == {"scopes": 3, "variables": 10, "timestamps": 4, "last_tick": 15, "value_changes": 5}
    config = {"clock_domains": [{"name": "compute", "clock": "fast_i", "reset": "clear_i"}],
              "csr_banks": {"control": {"prefix": "host", "domain": "compute"}},
              "verification_interfaces": {
                  "stimulus": {"clock": "fast_i", "direction": "input", "valid": "request_i", "fields": {"word": "word_i"}},
                  "result": {"clock": "fast_i", "direction": "output", "valid": "response_o", "fields": {"word": "word_o"}}}}
    ports = ["fast_i", "clear_i", "request_i", "word_i", "word_o", "response_o"]
    task = WaveformViewer(RTLTestsRequest(interface="axi_lite"), "widget", config, ports, {})
    groups, missing = task.groups(signals)
    by_group = {name: [s.path for s in entries] for name, entries in groups}
    assert by_group["Clock and reset"] == ["ROOT.widget_tb.fast_i", "ROOT.widget_tb.clear_i"]
    assert by_group["CSR - control"] == ["ROOT.widget_tb.control_axi_awvalid"]
    assert by_group["RTL parameters"] == ["ROOT.widget_tb.WIDTH"]
    assert by_group["Input - stimulus"] == ["ROOT.widget_tb.request_i", "ROOT.widget_tb.word_i"]
    assert by_group["Output - result"] == ["ROOT.widget_tb.response_o", "ROOT.widget_tb.word_o"]
    assert "control_axi_wdata" in missing
    assert next(s for s in signals if s.name == "word_o").gtk_path == "ROOT.widget_tb.word_o[7:0]"
    for mode, count in (("ports", len(ports)), ("all", len(signals)), ("empty", 0)):
        viewer = WaveformViewer(RTLTestsRequest(interface="axi_lite", wave_view=mode), "widget", config, ports, {})
        groups, _ = viewer.groups(signals)
        assert sum(len(entries) for _, entries in groups) == count

    # Exercise actual emitted layout text without simulating a converter success.
    groups, _ = task.groups(signals)
    sucl, gtkw = tmp_path / "layout.sucl", tmp_path / "layout.gtkw"
    task.write_layout(sucl, "surfer", groups)
    task.write_layout(gtkw, "gtkwave", groups)
    assert "divider_add Clock and reset" in sucl.read_text()
    assert "variable_add ROOT.widget_tb.word_i\n" in sucl.read_text()
    assert sucl.read_text().endswith("zoom_fit\n")
    assert "ROOT.widget_tb.word_i[7:0]" in gtkw.read_text()
    assert "@800200\n-Input - stimulus" in gtkw.read_text()
    # The converter can expose a differently named wrapper scope. Resolve it
    # by its actual child DUT instance, not a hardcoded TOP path.
    path.write_text(VCD.replace("widget_tb", "wrapper"))
    renamed, _ = task.inspect_vcd(path)
    groups, _ = task.groups(renamed)
    assert groups[0][1][0].path == "ROOT.wrapper.fast_i"


@pytest.mark.parametrize("contents", ["", "$scope module ROOT $end\n$enddefinitions $end\n",
    VCD.split("#5")[0], VCD.replace("#15", "#2"), VCD.replace("b00000001 &", "b00000001 unknown")])
def test_reject_unusable_dump(tmp_path, contents):
    """An empty, incomplete or malformed derivative cannot qualify as a waveform."""
    path = tmp_path / "bad.vcd"
    path.write_text(contents)
    with pytest.raises(ValueError):
        WaveformViewer.inspect_vcd(path)


def test_display_selection_is_child_only(tmp_path):
    """Auto chooses X11 on WSL; a real listening Unix socket permits Wayland."""
    env = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0", "WAYLAND_SOCKET": "9",
           "XDG_RUNTIME_DIR": str(tmp_path), "WSL_DISTRO_NAME": "Ubuntu"}
    original = dict(env)
    name, child = WaveformViewer.display_environment("auto", env)
    assert name == "x11" and child["DISPLAY"] == ":0" and child["GDK_BACKEND"] == "x11"
    assert "WAYLAND_DISPLAY" not in child and "WAYLAND_SOCKET" not in child and env == original
    with pytest.raises(RuntimeError, match="Wayland"):
        WaveformViewer.display_environment("wayland", env)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(tmp_path / "wayland-0"))
        server.listen(1)
        name, child = WaveformViewer.display_environment("wayland", env)
        assert name == "wayland" and child["WAYLAND_DISPLAY"] == "wayland-0" and "DISPLAY" not in child
    with pytest.raises(RuntimeError, match="DISPLAY"):
        WaveformViewer.display_environment("x11", {})


def test_supported_python_grammar():
    """Guard the supported WSL syntax even on a newer test interpreter."""
    repository = TEST_REPOSITORY
    for folder in ("src", "tests", "scripts"):
        for path in (repository / folder).rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            for version in ((3, 10), (3, 11)):
                ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=version)


def test_wave_help_and_invalid_action(tmp_path, capsys):
    """The help describes every persistent choice without creating artifacts."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI
    cli = FlexSoCCLI()
    assert cli(["rtest", "-h"]) == 0
    text = capsys.readouterr().out
    for flag in ("--viewer", "--display-backend", "--wave-format", "--wave-view", "--wave-layout", "--prepare-only", "--isolated"):
        assert flag in text
    assert "fst2vcd" in text and "Remembered" in text
    assert cli(["rtest", "--summary", "--wave-format", "vcd"]) == 2
    assert not list(tmp_path.rglob("cli_settings.json"))


def test_authored_signal_groups(tmp_path):
    """Resolve viewer-independent groups against the observed wrapper, not guessed prefixes."""
    path = tmp_path / "wave.vcd"
    path.write_text(VCD)
    signals, _ = WaveformViewer.inspect_vcd(path)
    viewer = WaveformViewer(RTLTestsRequest(interface="axi_lite", wave_view="empty"), "widget", {}, [], {})
    authored = {"schema_version": 1, "groups": [
        {"name": "Data", "signals": ["word_*", "u_dut.internal", "u_dut.missing"]},
        {"name": "Clock", "signals": ["fast_i", "word_i"]}]}
    groups, missing = viewer.groups(signals, authored)
    assert [s.path for s in groups[0][1]] == ["ROOT.widget_tb.word_i", "ROOT.widget_tb.word_o", "ROOT.widget_tb.u_dut.internal"]
    assert [s.path for s in groups[1][1]] == ["ROOT.widget_tb.fast_i"]
    assert missing == ["u_dut.missing"]
    with pytest.raises(ValueError, match="no authored layout signals"):
        viewer.groups(signals, {"schema_version": 1, "groups": [{"name": "Empty", "signals": ["no_match"]}]})
    with pytest.raises(ValueError, match="schema"):
        viewer.groups(signals, {"schema_version": 2})
