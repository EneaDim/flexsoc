"""Check the shared OpenSTA template composition with a real Tcl parser."""
from pathlib import Path
import shutil
import subprocess
import pytest
from flexsoc.tasks.signoff.opensta import context
from flexsoc.templates.engine import templates


@pytest.mark.parametrize("stage", ("post_syn", "post_impl"))
def test_opensta_template_contract(stage, tmp_path):
    """Render every shared native Tcl body with strict template variables."""
    ctx = context(tmp_path, "demo", stage, Path("/tech/lib.lib"), Path("/run/top.v"), Path("/run/top.sdc"),
                  Path("/run/top.spef") if stage == "post_impl" else None, "typical", "setup")
    for name in ("sta", "power_estimate", "power_analysis"):
        values = {**ctx, "analysis": name, "activity_cmd": "-input",
                  "activity_model": "primary_input_assumption", "activity": 0.1, "duty": 0.5,
                  "write_sdf": True, "sdf_file": "/run/top.sdf", "divider": "/"}
        script = templates.render(f"signoff/{name}/run.tcl.j2", **values)
        assert script.count('puts "FLEXSOC_SIGNOFF_COMPLETE"') == 1
        assert "read_liberty" in script and "link_design" in script
        if shutil.which("tclsh"):
            # Tcl's parser checks completeness without executing any EDA commands.
            path = tmp_path / "check.tcl"
            path.write_text(script)
            result = subprocess.run(["tclsh"], input=f"set f [open {path} r]\nputs [info complete [read $f]]\nclose $f\n",
                                    text=True, capture_output=True, check=True)
            assert result.stdout.strip() == "1", result.stderr
