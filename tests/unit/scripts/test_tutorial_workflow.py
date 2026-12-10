"""Check the public tutorial script interface without executing producers."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import subprocess
import sys

import pytest

from scripts import run_ip_flow as runner


SCRIPT = TEST_REPOSITORY / "scripts/run_ip_flow.py"


def test_tutorial_help_lists_all_flows_and_profiles():
    """Expose the authored fixture profiles through one small script."""
    result = subprocess.run([sys.executable, str(SCRIPT), "-h"],
                            capture_output=True, text=True, check=True)
    for option in ("full", "l1", "rtl", "both", "single", "multi", "ethernet", "gpio", "rv_timer", "uart",
                   "--run", "--library", "--period-ns", "--dv", "--dv-setup", "--cdc", "--rdc", "--no-coverage"):
        assert option in result.stdout
    for heading in ("Flow and fixture", "Workspace and L1 checkpoint",
                    "RTL and structural analysis", "Functional and formal verification",
                    "Flows:", "Examples", "does not automatically accept CDC/RDC"):
        assert heading in result.stdout
    assert runner.FIXTURES == SCRIPT.parents[1] / "tests/fixtures"
    assert not (SCRIPT.parent / "workflows/run.py").exists()


@pytest.mark.parametrize("period", ("0", "-1", "inf", "nan"))
def test_tutorial_rejects_invalid_period(tmp_path, period):
    """Reject invalid explicit timing before creating any workspace files."""
    run = tmp_path / "run"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--flow", "rtl", "--profile", "single",
         "--run", str(run), "--period-ns", period], capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert "finite and positive" in result.stderr
    assert not run.exists()


def test_tutorial_does_not_overwrite_existing_run(tmp_path):
    """Protect an existing workspace before any CLI producer runs."""
    run = tmp_path / "run"
    run.mkdir()
    marker = run / "keep.txt"
    marker.write_text("do not modify", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--flow", "l1", "--profile", "single",
         "--run", str(run)], capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert "already exists" in result.stderr
    assert marker.read_text(encoding="utf-8") == "do not modify"


@pytest.mark.parametrize("profile,flow", (("single", "l1"), ("single", "rtl")))
def test_tutorial_refuses_unavailable_dv_scope(tmp_path, profile, flow):
    """Do not advertise RTL test execution for unsupported tutorial scope."""
    run = tmp_path / "run"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--flow", flow, "--profile", profile,
         "--run", str(run), "--period-ns", "10", "--dv"],
        capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert "--dv" in result.stderr
    assert not run.exists()


def test_coverage_requires_dv(tmp_path):
    """Coverage cannot be requested without the instrumented simulation step."""
    run = tmp_path / "run"
    result = subprocess.run([sys.executable, str(SCRIPT), "--flow", "both", "--profile", "ethernet",
                             "--run", str(run), "--period-ns", "10", "--coverage"],
                            capture_output=True, text=True)
    assert result.returncode != 0 and "--coverage requires --dv" in result.stderr
    assert not run.exists()


@pytest.mark.parametrize("options,expected", (
    ([], (True, True, True, True, True, True)),
    (["--dv-setup"], (True, True, True, True, False, False)),
    (["--no-coverage"], (True, True, True, True, True, False)),
    (["--flow", "rtl", "--cdc", "--rdc"], (True, True, True, False, False, False)),
    (["--flow", "both"], (False, False, False, False, False, False)),
    (["--flow", "rtl", "--rdc"], (True, False, True, False, False, False)),
))
def test_workflow_selection(options, expected):
    """Resolve the actual CLI defaults without writing files or executing producers."""
    args = runner.parse_args(["--profile", "multi", *options])
    assert args.profile == "multi" and args.period_ns == 10.0
    assert args.run.parent == runner.FIXTURES.parents[1] / "workspace/runs"
    assert args.run.name.startswith("multi-") and not args.run.exists()
    assert args.library == args.run.parent / f"{args.run.name}_library"
    assert (args.lint, args.cdc, args.rdc, args.dv or args.dv_setup,
            args.dv, args.coverage) == expected
    assert args.languages == (() if args.flow == "rtl" else ("python", "c", "octave"))


def test_default_profile_and_explicit_overrides(tmp_path):
    """Keep the zero-argument default and explicit workspace/timing/language choices."""
    args = runner.parse_args([])
    assert args.profile == "single" and args.flow == "full"
    assert args.lint and args.cdc and args.rdc and args.dv and args.coverage
    args = runner.parse_args(["--profile", "ethernet", "--run", str(tmp_path / "run"),
                              "--library", str(tmp_path / "library"), "--period-ns", "12",
                              "--languages", "python", "--no-coverage"])
    assert args.profile == "ethernet" and args.languages == ("python",)
    assert args.run == tmp_path / "run" and args.library == tmp_path / "library"
    assert args.period_ns == 12 and not args.coverage and not args.run.exists()


def test_make_help_fixture_workflows():
    """Make help exposes the short full-flow command and structural alternative."""
    result = subprocess.run(["make", "help"], cwd=SCRIPT.parents[1],
                            capture_output=True, text=True, check=True)
    assert "Reference fixture workflows" in result.stdout
    for profile in ("single", "multi", "ethernet"):
        assert f"python scripts/run_ip_flow.py --profile {profile}" in result.stdout
    assert "--flow rtl --cdc --rdc" in result.stdout


@pytest.mark.parametrize("options", (["--flow", "l1", "--cdc"],
                                    ["--dv-setup", "--coverage"],
                                    ["--coverage", "--no-coverage"]))
def test_workflow_rejects_conflicting_options(tmp_path, options):
    """Reject incompatible actions before creating the explicitly requested run."""
    run = tmp_path / "run"
    result = subprocess.run([sys.executable, str(SCRIPT), "--run", str(run), *options],
                            capture_output=True, text=True)
    assert result.returncode == 2 and not run.exists()


@pytest.mark.parametrize("options", (
    ("--flow", "l2"),
    ("--flow", "publish"),
    ("--flow", "check"),
    ("--publish",),
    ("--force",),
    ("--review-reason", "unauthorized"),
    ("--publish", "--release-library", "unused", "--no-coverage"),
))
def test_qualification_modes_require_explicit_scope(options):
    """Reject incomplete publication and continuation commands without side effects."""
    with pytest.raises(SystemExit) as exc:
        runner.parse_args(list(options))
    assert exc.value.code == 2
