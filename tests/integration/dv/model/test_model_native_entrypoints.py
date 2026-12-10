"""Check standalone, unrestricted authored model sets with real native runners."""
from tests.support.cli import CLIClient
import shutil

import pytest

from flexsoc.tasks.core.evidence.store import EvidenceStore


def invoke(run, stage, *args, expected=0):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(stage, *args, "--ws", run, "--isolated", "--json").require(expected).json()


def write(run, name, data):
    """Author a regular source or dataset in its selected project directory."""
    path = run / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


def evidence(run, stage):
    """Return the actual Evidence record observation."""
    return EvidenceStore(run).inspect_one(stage)


@pytest.mark.parametrize("lang,extension,model_count", [
    ("python", "py", 1), ("c", "c", 2), ("octave", "m", 1),
])
def test_scaffolds_are_small_and_unaccepted(tmp_path, lang, extension, model_count):
    """Create exactly the language starter files, without an acceptance or scenarios."""
    run = tmp_path / "demo"
    result = invoke(run, "mtest", "--setup", "--lang", lang)
    assert result["acceptance_integrity"] == "MISSING"
    assert (run / f"dv/model/demo_model_tests.{extension}").is_file()
    assert len(list((run / "dv/model").iterdir())) == 1
    assert invoke(run, "model", "--setup", "--lang", lang)["integrity"] == "MISSING"
    assert len(list((run / "design/model").iterdir())) == model_count
    assert (run / f"design/model/demo_model.{extension}").is_file()
    assert not (run / ".flexsoc/evidence").exists()


def test_missing_model_and_acceptance_only(tmp_path):
    """Missing model does not erase historical results or invent execution Evidence."""
    run = tmp_path / "demo"
    assert invoke(run, "model", "--validate")["status"] == "NOT_RUN"
    assert invoke(run, "mtest", "--validate")["status"] == "NOT_RUN"
    invoke(run, "mtest", "--setup")
    result = invoke(run, "mtest", "--validate")
    assert result["acceptance_freshness"] == "CLEAN"
    assert invoke(run, "mtest", "--run", expected=2)["status"] == "NOT_RUN"
    assert not (run / "dv/model/results").exists()
    assert evidence(run, "dv/model").state == "MISSING"


def test_python_arbitrary_data_and_independent_acceptance(tmp_path):
    """Fingerprint arbitrary bytes and never overwrite execution on acceptance."""
    run = tmp_path / "demo"
    coeff = write(run, "design/model/data/coeff.dat", b"\x02")
    write(run, "design/model/demo_model.py", "from pathlib import Path\ndef compute(x):\n    return x * Path(__file__).with_name('data').joinpath('coeff.dat').read_bytes()[0]\n")
    write(run, "design/model/other/reference.c", "/* Authored alternate reference. */\n")
    entry = write(run, "dv/model/demo_model_tests.py", "from demo_model import compute\ndef test_double():\n    assert compute(7) == 14\n")
    write(run, "dv/model/data/oracle.bin", b"\x0e")
    # An unrelated static scenario hint must not prevent a native custom test.
    write(run, "dv/model/scenarios/unfinished.py", "def incomplete(\n")
    invoke(run, "model", "--validate")
    invoke(run, "mtest", "--validate")
    assert invoke(run, "mtest", "--run")["status"] == "PASS"
    record = evidence(run, "dv/model")
    assert {"design/model/data/coeff.dat", "design/model/other/reference.c", "dv/model/data/oracle.bin"} <= record.inputs.keys()
    before = record.record.read_bytes()
    entry.write_text(entry.read_text() + "# authored edit\n")
    result = invoke(run, "mtest", "--validate")
    assert result["acceptance_freshness"] == "CLEAN" and result["freshness"] == "STALE"
    assert result["execution_status"] == "PASS" and record.record.read_bytes() == before
    coeff.write_bytes(b"\x03")
    assert evidence(run, "design/model").freshness == "STALE"
    assert evidence(run, "dv/model").freshness == "STALE"
    assert invoke(run, "mtest", "--run", expected=2)["status"] == "FAILED"
    coeff.write_bytes(b"\x02")
    assert invoke(run, "mtest", "--run")["status"] == "PASS"
    write(run, "design/model/data/new.mat", b"\x00\x80")
    assert evidence(run, "dv/model").freshness == "STALE"
    # The last run is historical when its entry point is removed.
    record = evidence(run, "dv/model").record
    before = record.read_bytes()
    entry.unlink()
    result = invoke(run, "mtest", "--run", expected=2)
    assert result["status"] == "NOT_RUN" and result["execution_status"] == "PASS"
    assert record.read_bytes() == before


@pytest.mark.skipif(not shutil.which("gcc") or not shutil.which("make"), reason="GCC and Make required")
def test_c_authored_makefile_and_artifacts(tmp_path):
    """A real Makefile selects its sources, excluding a separate main program."""
    run = tmp_path / "demo"
    write(run, "design/model/lib/compute.c", "int twice(int x) { return 2*x; }\n")
    write(run, "design/model/alternate/main.c", "int main(void) { return 7; }\n")
    entry = write(run, "dv/model/demo_model_tests.c", '''#include <stdio.h>
#include <stdlib.h>
int twice(int x);
int main(void) {
    char path[4096];
    snprintf(path, sizeof(path), "%s/value.dat", getenv("FLEXSOC_MODEL_ARTIFACTS"));
    FILE *f = fopen(path, "w");
    if (!f) return 1;
    int answer = twice(7);
    fprintf(f, "%d\\n", answer);
    fclose(f);
    if (answer != 14) return 1;
    puts("PASS double");
    return 0;
}
''')
    makefile = write(run, "dv/model/Makefile", 'all:\n\tgcc -std=c11 -Wall -Wextra -Werror "$(MODEL_DIR)/lib/compute.c" "$(MODEL_TEST_ENTRY)" -o "$(MODEL_TEST_BINARY)"\n')
    result = invoke(run, "mtest", "--run")
    assert result["status"] == "PASS" and result["cases"] == {"double": "PASS"}
    record = evidence(run, "dv/model")
    assert "dv/model/Makefile" in record.inputs
    assert "design/model/alternate/main.c" in record.inputs
    assert "dv/model/results/c/value.dat" in record.outputs
    assert (run / "dv/model/results/c/value.dat").read_text() == "14\n"
    assert "dv/model/results/c/model_tests" not in record.outputs
    makefile.write_text(makefile.read_text() + "# changed\n")
    assert evidence(run, "dv/model").freshness == "STALE"
    entry.write_text("int main(void) {return 0;}\n")
    result = invoke(run, "mtest", "--run", expected=2)
    assert result["status"] == "FAILED" and result["runners"] == {"c": 0}
    assert not result["cases"]


@pytest.mark.skipif(not shutil.which("gcc"), reason="GCC required")
def test_timeout_does_not_invent_cases_or_exit_code(tmp_path):
    """Time out a real native C process while preserving partial diagnostics."""
    run = tmp_path / "demo"
    write(run, "design/model/demo_model.c", "int model(void) {return 1;}\n")
    write(run, "dv/model/demo_model_tests.c", '#include <stdio.h>\nint main(void) {puts("started"); fflush(stdout); for (;;) {} }\n')
    result = invoke(run, "mtest", "--run", "--timeout", "2", expected=2)
    assert result["status"] == "FAILED" and result["runners"] == {"c": None}
    assert not result["cases"]
    assert "started" in (run / "dv/model/results/c/stdout.log").read_text()
    assert "timed out" in (run / "dv/model/results/c/stderr.log").read_text()


def test_native_octave(tmp_path):
    """Execute a real authored .m script using GNU Octave."""
    tool = "octave"
    if not shutil.which(tool):
        pytest.skip(f"{tool} executable unavailable")
    run = tmp_path / "demo"
    write(run, "design/model/components/double_value.m", "function y = double_value(x)\n y = 2*x;\nend\n")
    write(run, "dv/model/demo_model_tests.m", "assert(double_value(7) == 14);\nfp = fopen(fullfile(getenv('FLEXSOC_MODEL_ARTIFACTS'), 'answer.txt'), 'w');\nfprintf(fp, '14\\n');\nfclose(fp);\nfprintf('PASS double\\n');\n")
    # The default interpreter must be GNU Octave.
    result = invoke(run, "mtest", "--run")
    assert result["status"] == "PASS" and result["runners"] == {tool: 0}
    assert result["cases"] == {"double": "PASS"}
    assert (run / f"dv/model/results/{tool}/answer.txt").read_text() == "14\n"


def test_soc_model_without_composition(tmp_path):
    """A system may have an authored functional model before any RTL composition."""
    run = tmp_path / "demo"
    invoke(run, "config", "--init", "--name", "demo", "--kind", "soc")
    invoke(run, "model", "--setup")
    invoke(run, "mtest", "--setup")
    write(run, "design/model/demo_model.py", "def compute(x): return x + 1\n")
    write(run, "dv/model/demo_model_tests.py", "from demo_model import compute\ndef test_step(): assert compute(2) == 3\n")
    assert invoke(run, "model", "--validate")["freshness"] == "CLEAN"
    assert invoke(run, "mtest", "--run")["status"] == "PASS"
    assert not (run / "design/soc").exists()


def test_pytest_repeated_method_names_are_distinct(tmp_path):
    """Use native JUnit identities when different classes share a test method name."""
    run = tmp_path / "demo"
    write(run, "design/model/demo_model.py", "def compute(x): return x + 1\n")
    write(run, "dv/model/demo_model_tests.py", "from demo_model import compute\nclass TestFirst:\n    def test_value(self): assert compute(1) == 2\nclass TestSecond:\n    def test_value(self): assert compute(3) == 4\n")
    result = invoke(run, "mtest", "--run")
    assert result["status"] == "PASS" and len(result["cases"]) == 2
    assert all(value == "PASS" for value in result["cases"].values())
    assert any("TestFirst::test_value" in name for name in result["cases"])
    assert any("TestSecond::test_value" in name for name in result["cases"])


def test_missing_native_runner_does_not_block_python(tmp_path, monkeypatch):
    """Execute real Python with Octave deliberately absent from the tool search path."""
    tool = "octave"
    # PythonBackend uses sys.executable; this isolates discovery without a fake
    # tool, mocked subprocess, or a dependency on the host's installed software.
    empty_path = tmp_path / "empty-path"
    empty_path.mkdir()
    monkeypatch.setenv("PATH", str(empty_path))
    assert shutil.which(tool) is None
    run = tmp_path / "demo"
    write(run, "design/model/demo_model.py", "def compute(x): return x + 1\n")
    write(run, "dv/model/demo_model_tests.py", "from demo_model import compute\ndef test_value(): assert compute(3) == 4\n")
    write(run, "dv/model/demo_model_tests.m", "error('Not expected to execute');\n")
    result = invoke(run, "mtest", "--run", "--tool", tool, expected=2)
    assert result["status"] == "NOT_RUN"
    assert result["runners"] == {"python": 0, tool: None}
    assert result["cases"] == {"python:test_value": "PASS"}
    assert "unavailable" in (run / f"dv/model/results/{tool}/stderr.log").read_text()


@pytest.mark.parametrize("language,tool", [("c", "gcc"), ("octave", "octave")])
def test_unimplemented_native_scaffold_cannot_pass(tmp_path, language, tool):
    """The untouched scaffold must fail a real native execution, not report a dummy PASS."""
    if not shutil.which(tool):
        pytest.skip(f"{tool} executable unavailable")
    run = tmp_path / "demo"
    invoke(run, "model", "--setup", "--lang", language)
    invoke(run, "mtest", "--setup", "--lang", language)
    options = () if language == "c" else ("--tool", language)
    result = invoke(run, "mtest", "--run", *options, expected=2)
    assert result["status"] == "FAILED" and result["cases"] == {"functional": "FAILED"}
