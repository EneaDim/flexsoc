"""Exercise nested authored sources through real Model and Model Tests producers."""
from pathlib import Path
import shutil

import pytest

from flexsoc.tasks.core.evidence.evidence import EvidenceRequest, EvidenceTask
from flexsoc.tasks.design.model.model import ModelRequest, ModelTask
from flexsoc.tasks.dv.model.tests import ModelTestsRequest, ModelTestsTask
from flexsoc.tasks.dv.rtl.functional.tests import load_scenario


def write(run: Path, relative: str, text: str) -> Path:
    """Create one explicit authored file in an isolated workspace."""
    path = run / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def inspect(run: Path, stage: str):
    """Inspect the actual sealed Evidence record, not a task-local view."""
    return EvidenceTask(EvidenceRequest(run, "inspect", stage)).run().entries[0]


def test_recursive_python_inputs_and_outputs(tmp_path):
    """Track nested imports, data, and generated nested artifacts across real pytest."""
    run = tmp_path / "widget"
    ModelTask(ModelRequest("setup", run)).run()
    ModelTestsTask(ModelTestsRequest("setup", run)).run()
    ModelTask(ModelRequest("validate", run)).run()
    write(run, "design/model/math_impl/__init__.py", "")
    helper = write(run, "design/model/math_impl/ops.py", "def compute(x): return x * 2\n")
    write(run, "design/model/widget_model.py", "from math_impl.ops import compute\n")
    write(run, "dv/model/utilities/__init__.py", "")
    write(run, "dv/model/utilities/vectors.py", "VALUE = 7\n")
    write(run, "dv/model/widget_model_tests.py", '''import os
from pathlib import Path
from widget_model import compute
from utilities.vectors import VALUE

def test_functional():
    assert compute(VALUE) == 14
    output = Path(os.environ['FLEXSOC_MODEL_ARTIFACTS']) / 'plots/metric.json'
    output.parent.mkdir()
    output.write_text('{"answer":14}')
''')
    assert inspect(run, "design/model").freshness == "STALE"
    ModelTask(ModelRequest("validate", run)).run()
    ModelTestsTask(ModelTestsRequest("validate", run)).run()
    result = ModelTestsTask(ModelTestsRequest("run", run)).run()
    assert result.status == "PASS", result
    entry = inspect(run, "dv/model")
    assert entry.freshness == "CLEAN"
    assert "design/model/math_impl/ops.py" in entry.inputs
    assert "dv/model/utilities/vectors.py" in entry.inputs
    assert "dv/model/results/python/plots/metric.json" in entry.outputs
    helper.write_text("def compute(x): return x * 3\n")
    assert inspect(run, "design/model").freshness == "STALE"
    assert inspect(run, "dv/model").freshness == "STALE"
    helper.write_text("def compute(x): return x * 2\n")
    write(run, "dv/model/utilities/new.py", "# New source\n")
    assert inspect(run, "dv/model/accepted").freshness == "STALE"
    assert inspect(run, "dv/model").freshness == "STALE"
    write(run, "design/model/__pycache__/fake.pyc", "not an authored input")
    assert inspect(run, "design/model").freshness == "CLEAN"


@pytest.mark.skipif(shutil.which("gcc") is None, reason="GCC unavailable")
def test_recursive_c_compilation(tmp_path):
    """Compile actual model and verification translation units with GCC."""
    run = tmp_path / "widget"
    ModelTask(ModelRequest("setup", run, "c")).run()
    ModelTestsTask(ModelTestsRequest("setup", run, "c")).run()
    write(run, "design/model/lib/ops.h", "int twice(int x);\n")
    write(run, "design/model/lib/ops.c", '#include "ops.h"\nint twice(int x) {return 2*x;}\n')
    write(run, "design/model/widget_model.c", '#include "ops.h"\nint compute(int x) {return twice(x);}\n')
    write(run, "dv/model/check/check.c", "int known(void) {return 14;}\n")
    write(run, "dv/model/widget_model_tests.c", '''#include <stdio.h>
int compute(int x);
int known(void);
int main(void) {
    if (compute(7) != known()) {puts("FAILED functional"); return 1;}
    puts("PASS functional"); return 0;
}
''')
    ModelTask(ModelRequest("validate", run)).run()
    ModelTestsTask(ModelTestsRequest("validate", run)).run()
    result = ModelTestsTask(ModelTestsRequest("run", run)).run()
    assert result.status == "PASS", result
    assert "design/model/lib/ops.c" in inspect(run, "dv/model").inputs
    assert "dv/model/check/check.c" in inspect(run, "dv/model").inputs


def test_nested_rtl_import_isolation(tmp_path):
    """Load two actual scenario factories with same package names but different state."""
    for number in (11, 22):
        run = tmp_path / str(number)
        write(run, "design/model/implementation/__init__.py", "")
        write(run, "design/model/implementation/value.py", f"VALUE = {number}\n")
        write(run, "dv/rtl/functional/scenarios/__init__.py", "")
        write(run, "dv/rtl/functional/scenarios/utils/__init__.py", "")
        write(run, "dv/rtl/functional/scenarios/utils/helper.py", "from implementation.value import VALUE\n")
        write(run, "dv/rtl/functional/scenarios/smoke.py", '''from .utils.helper import VALUE
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
async def sequence(ctx):
    pass

def build(seed=1):
    return Scenario('smoke', sequence, seed=seed, model_config={'value': VALUE})
''')
    for number in (11, 22, 11):
        scenario = load_scenario(tmp_path / str(number) / "dv/rtl/functional/scenarios", "smoke")
        assert scenario.model_config["value"] == number


def test_recursive_symlink_rejected(tmp_path):
    """Nested symbolic links cannot silently escape the authored source tree."""
    run = tmp_path / "widget"
    ModelTask(ModelRequest("setup", run)).run()
    ModelTask(ModelRequest("validate", run)).run()
    outside = tmp_path / "outside"
    outside.mkdir()
    (run / "design/model/link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="unsafe authored"):
        ModelTask(ModelRequest("validate", run)).run()
    assert inspect(run, "design/model").integrity == "CORRUPT"


def test_qualified_package_contains_nested_sources(tmp_path):
    """Qualify and package a real run, then reject a newly added helper."""
    from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
    from flexsoc.tasks.core.qualify.qualify import QualifyRequest, QualifyTask
    from flexsoc.tasks.core.trace.trace import TraceRequest, TraceTask
    from flexsoc.tasks.core.package.package import PackageRequest, PackageTask
    from flexsoc.tasks.spec.spec import SpecRequest, SpecTask
    from scripts.run_ip_flow import seed_fixture

    run = tmp_path / "demo"
    ConfigTask(ConfigRequest("init", run, {"name": "demo", "version": "1.0.0"})).run()
    ConfigTask(ConfigRequest("validate", run)).run()
    seed_fixture(run, "single", "spec", "design/model", "dv/model")
    helper = write(run, "design/model/utilities/gain.py", "GAIN = 2\n")
    SpecTask(SpecRequest("validate", run)).run()
    ModelTask(ModelRequest("validate", run)).run()
    ModelTestsTask(ModelTestsRequest("validate", run)).run()
    assert ModelTestsTask(ModelTestsRequest("run", run)).run().status == "PASS"
    TraceTask(TraceRequest("run", run)).run()
    assert QualifyTask(QualifyRequest("run", run)).run().status == "QUALIFIED"
    release = PackageTask(PackageRequest("save", run, library=tmp_path / "library")).run().path
    from flexsoc.tasks.core.package.release import Release
    restored = tmp_path / "restored"
    Release(release).materialize(restored, {helper.relative_to(run).as_posix()})
    assert (restored / helper.relative_to(run)).read_bytes() == helper.read_bytes()
    write(run, "design/model/utilities/extra.py", "GAIN = 3\n")
    assert QualifyTask(QualifyRequest("show", run)).run().status == "STALE"
    with pytest.raises(ValueError, match="no valid L1"):
        PackageTask(PackageRequest("save", run, library=tmp_path / "new_library")).run()


@pytest.mark.skipif(shutil.which("octave") is None, reason="GNU Octave unavailable")
def test_recursive_octave_search_path(tmp_path):
    """Use actual Octave functions in nested authored source directories."""
    run = tmp_path / "widget"
    ModelTask(ModelRequest("setup", run, "octave")).run()
    ModelTestsTask(ModelTestsRequest("setup", run, "octave")).run()
    write(run, "design/model/lib/scale_value.m", "function y=scale_value(x)\n y=2*x;\nend\n")
    write(run, "design/model/widget_model.m", "function y=widget_model(x)\n y=scale_value(x);\nend\n")
    write(run, "dv/model/check/known.m", "function y=known()\n y=14;\nend\n")
    write(run, "dv/model/widget_model_tests.m", "assert(widget_model(7)==known());\nfprintf('PASS functional\\n');\n")
    ModelTask(ModelRequest("validate", run)).run()
    ModelTestsTask(ModelTestsRequest("validate", run)).run()
    result = ModelTestsTask(ModelTestsRequest("run", run)).run()
    assert result.status == "PASS", result
    assert "design/model/lib/scale_value.m" in inspect(run, "dv/model").inputs
