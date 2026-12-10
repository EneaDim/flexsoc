"""Round-trip an authored waveform through the actual GTKWave converters."""
from __future__ import annotations

import json
from dataclasses import replace
import shutil
import subprocess

import pytest

from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsRequest, WaveformViewer


@pytest.mark.integration
def test_real_converter_cache_and_custom_layout(tmp_path):
    """Use real FST/VCD conversion, inspect traces, invalidate cache and preserve authored layout."""
    missing = [name for name in ("vcd2fst", "fst2vcd") if shutil.which(name) is None]
    if missing:
        pytest.skip("real GTKWave tools missing: " + ", ".join(missing))
    source = tmp_path / "source.vcd"
    fst = tmp_path / "wave.fst"
    source.write_text('$timescale 1ns $end\n$scope module widget_tb $end\n'
                      '$var wire 1 ! clk_i $end\n$var wire 8 # payload [7:0] $end\n'
                      '$upscope $end\n$enddefinitions $end\n#0\n0!\nb00000000 #\n'
                      '#5\n1!\nb00000001 #\n#10\n0!\n')
    subprocess.run([shutil.which("vcd2fst"), str(source), str(fst)], check=True, timeout=30)
    before = fst.read_bytes()
    req = RTLTestsRequest(interface="reg_iface", wave_view="ports", prepare_only=True)
    def prepare(request):
        """Use the production converter and layout generator."""
        return WaveformViewer(request, "widget", {}, ["clk_i", "payload"], {}).prepare(fst)
    first = prepare(req)
    assert first["format"] == "vcd" and first["selected_signals"] == 2 and not first["cache_hit"]
    assert first["conversion_seconds"] > 0 and first["value_changes"] > 0
    directory = tmp_path / "viewer"
    assert "variable_add widget_tb.clk_i" in (directory / "wave.sucl").read_text()
    assert "zoom_fit" in (directory / "wave.sucl").read_text()
    vcd = directory / "wave.vcd"
    mtime = vcd.stat().st_mtime_ns
    second = prepare(replace(req, viewer="gtkwave"))
    assert second["format"] == "fst" and second["cache_hit"] and vcd.stat().st_mtime_ns == mtime
    assert "widget_tb.payload[7:0]" in (directory / "wave.gtkw").read_text()
    # Cache corruption must be repaired from the original FST, not accepted.
    vcd.write_text("corrupt")
    assert not prepare(req)["cache_hit"]
    assert fst.read_bytes() == before
    # An authored layout is read-only and can reside outside generated files.
    custom = tmp_path / "my-layout.sucl"
    custom.write_text("scope_add widget_tb\nzoom_fit\n")
    old = custom.read_bytes()
    assert prepare(replace(req, wave_layout=custom))["custom_layout"]
    assert custom.read_bytes() == old
    groups = tmp_path / "groups.json"
    groups.write_text(json.dumps({"schema_version": 1, "groups": [
        {"name": "Payload", "signals": ["payload", "absent"]}]}))
    original_groups = groups.read_bytes()
    for viewer in ("surfer", "gtkwave"):
        derived = prepare(replace(req, viewer=viewer, wave_layout=groups))
        assert derived["view"] == "authored" and derived["selected_signals"] == 1
        assert derived["groups"] == [{"name": "Payload", "signals": ["widget_tb.payload"]}]
        assert derived["missing_signals"] == ["absent"]
        assert derived["layout_source"] == str(groups)
    assert groups.read_bytes() == original_groups and fst.read_bytes() == before
    # A different source waveform must invalidate the conversion cache.
    source.write_text(source.read_text() + "#15\n1!\n")
    subprocess.run([shutil.which("vcd2fst"), str(source), str(fst)], check=True, timeout=30)
    assert not prepare(req)["cache_hit"]
    assert json.loads((directory / "conversion.json").read_text())["source_sha256"] == WaveformViewer.digest(fst)
