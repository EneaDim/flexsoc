"""Validate physical policy and checkpoint diagnostics."""
import json
from types import SimpleNamespace
import pytest
from flexsoc.tasks.impl.impl import ImplTask
from flexsoc.tasks.impl.orfs import DEFAULT_PHYSICAL, LEGACY_PHYSICAL, physical_config
from flexsoc.tasks.impl.qor import intermediate_qor, physical_qor, routing_diagnostics


def test_authored_physical_settings(tmp_path):
    """Preserve old geometry when reading accepted settings and validate new controls."""
    settings = tmp_path / "settings.json"
    task = SimpleNamespace(settings=settings, store=SimpleNamespace(read_json=lambda path: json.loads(path.read_text())))
    settings.write_text(json.dumps(LEGACY_PHYSICAL))
    old = ImplTask.configuration(task)
    assert old["core_utilization"] == 50 and old["place_density_lb_addon"] == 0.20
    assert old["cts_cluster_size"] == 8
    for key, value in (("routing_layer_adjustment", 1), ("routing_iterations", 1.5),
                       ("global_padding", -1), ("place_density_lb_addon", True)):
        settings.write_text(json.dumps({**DEFAULT_PHYSICAL, key: value}))
        with pytest.raises(ValueError):
            ImplTask.configuration(task)
    settings.write_text(json.dumps({**DEFAULT_PHYSICAL, "routing_layer_adjustment": 0.15}))
    assert ImplTask.configuration(task)["routing_layer_adjustment"] == 0.15



def test_physical_template_and_hook(tmp_path):
    """Render a generic platform config with explicit density and native route policy."""
    tech = SimpleNamespace(platform="test_platform", corners={"typical": tmp_path / "cells.lib"},
                           repair_liberty=tmp_path / "cells.lib")
    cfg = {**DEFAULT_PHYSICAL, "routing_layer_adjustment": 0.15, "routing_iterations": 50}
    path = tmp_path / "config.mk"
    physical_config(tech, "top", tmp_path / "mapped.v", tmp_path / "timing.sdc", path, cfg)
    text = path.read_text()
    assert "CORE_UTILIZATION := 40" in text
    assert "PLACE_DENSITY_LB_ADDON :=\n" in text
    assert "PRE_GLOBAL_ROUTE_TCL := " in text and "-congestion_iterations 50" in text
    assert "GENERATE_ARTIFACTS_ON_FAILURE := 0" in text and "allow_congestion" not in text
    hook = tmp_path / "pre_global_route.tcl"
    assert "$::env(MIN_ROUTING_LAYER)-$::env(MAX_ROUTING_LAYER) 0.15" in hook.read_text()
    physical_config(tech, "top", tmp_path / "mapped.v", tmp_path / "timing.sdc", path, cfg)
    hook.write_text("changed")
    with pytest.raises(ValueError, match="hook changed"):
        physical_config(tech, "top", tmp_path / "mapped.v", tmp_path / "timing.sdc", path, cfg)



def test_failed_route_keeps_cts_qor(tmp_path):
    """Keep CTS values distinct from a failed router and preserve conflicting keys."""
    (tmp_path / "4_1_cts.json").write_text('{"cts__timing__setup__ws":-3.60754,"cts__design__instance__utilization":0.756227,"cts__timing__hold__ws":-0.289833,"cts__utilization__before__dpl":63.46,"cts__utilization__before__dpl":75.62}')
    (tmp_path / "5_1_grt.json").write_text('{"globalroute__timing__setup__ws":5}')
    qor = physical_qor(tmp_path)
    phases = [{"target": "4_1_cts", "status": "COMPLETED"}, {"target": "5_1_grt", "status": "FAILED"}]
    result = intermediate_qor(qor["checkpoints"], phases)
    assert len(result) == 1 and result[0]["checkpoint"] == "4_1_cts"
    assert result[0]["metrics"]["setup_ws_ns"] == -3.60754
    assert qor["coverage"] == "UNAVAILABLE" and qor["metrics"]["setup_ws_ns"] is None
    assert qor["checkpoints"]["4_1_cts"]["conflicting_keys"] == ["cts__utilization__before__dpl"]
    log = tmp_path / "5_1_grt.log"
    log.write_text("[INFO GRT-0096] Final congestion report:\nmet4 21148 9958 47.09% 0 / 1 / 1\nTotal 164581 93881 57.04% 0 / 1 / 1\n[ERROR GRT-0116] Global routing finished with congestion.\n")
    report = routing_diagnostics(log)
    assert report["total"]["overflow"] == 1 and report["layers"][0]["layer"] == "met4"
    assert report["diagnostics"][0]["code"] == "GRT-0116"
    assert routing_diagnostics(tmp_path / "missing.log") == {}
