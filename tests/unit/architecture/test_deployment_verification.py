"""Verify strict smoke/CI preparation without requiring Docker or network access."""

import shlex
import subprocess

import yaml

from tests.support.paths import REPOSITORY


def commands(filename, job):
    workflow = yaml.safe_load((REPOSITORY / ".github/workflows" / filename).read_text())
    return next(step["run"] for step in workflow["jobs"][job]["steps"]
                if "python -m pytest" in step.get("run", ""))


def test_toolchain_smoke_is_independent_of_application_checkout():
    """Publish the verified toolchain, not the status of a project fixture."""
    workflow = yaml.safe_load((REPOSITORY / ".github/workflows/toolchain-image.yml").read_text())
    jobs = workflow["jobs"]
    script = next(step["run"] for step in jobs["verify"]["steps"] if step.get("id") == "verified")
    assert 'docker run --rm "$IMAGE" bash /opt/flexsoc/verify-toolchain.sh' in script
    for forbidden in ("pytest", "fx vendor", "uv sync", "/workspace", "-v "):
        assert forbidden not in script
    assert jobs["publish"]["needs"] == "verify"
    assert "refs/heads/main" in jobs["publish"]["if"]
    dispatch = jobs["dispatch"]
    assert "needs.publish.result == 'success'" in dispatch["if"]
    assert "refs/heads/main" in dispatch["if"]
    assert any("--ref main" in step.get("run", "") for step in dispatch["steps"])
    subprocess.run(["bash", "-n"], input=script, text=True, check=True)


def test_native_smoke_exercises_cocotb_without_project_tests():
    verifier = (REPOSITORY / "deploy/scripts/verify-toolchain.sh").read_text()
    for required in ("@cocotb.test()", "COCOTB_TEST_MODULES := test_native", "make -j 2",
                     'ET.parse("results.xml")', '"failure", "error", "skipped"'):
        assert required in verifier
    assert "fx vendor" not in verifier
    assert "python -m pytest" not in verifier


def test_project_ci_fetches_all_git_pinned_vendor_inputs():
    script = commands("ci.yml", "test")
    expected = "opentitan_reggen lowrisc_ip lowrisc_ibex pulp_common_cells pulp_axi pulp_register_interface"
    assert f"for dependency in {expected}; do" in script
    assert script.index('fx vendor --fetch "$dependency"') < script.index("python -m pytest")
    assert "--require-eda" in script and "set -o pipefail" in script and "bash -ec" in script
    subprocess.run(["bash", "-n"], input=script, text=True, check=True)
    args = shlex.split(script[script.index('docker run --rm -v'):])
    subprocess.run(["bash", "-n"], input=args[args.index("-ec") + 1], text=True, check=True)


def test_runtime_has_real_headless_gtkwave_version_check():
    dockerfile = (REPOSITORY / "deploy/dockerfile").read_text()
    runtime = dockerfile.split("FROM ${UBUNTU_IMAGE} AS runtime", 1)[1]
    assert "apt-get install -y --no-install-recommends xvfb xauth" in runtime
    # The display helper is deliberately installed after the pinned runtime.
    core, helper = runtime.split("# Keep the locked KLayout/Python runtime layer", 1)
    assert "xvfb" not in core and "xauth" not in core
    assert '"$KLAYOUT_MD5" /tmp/klayout.deb | md5sum --check --strict' in core
    assert helper.index("xvfb xauth") < helper.index("COPY --from=rtl-checkpoint")
    verifier = REPOSITORY / "deploy/scripts/verify-toolchain.sh"
    text = verifier.read_text()
    assert 'version "$GTKWAVE_VERSION" xvfb-run -a gtkwave --version' in text
    assert 'verilator --binary --timing' in text and 'Native toolchain smoke: PASS' in text
    subprocess.run(["bash", "-n", str(verifier)], check=True)


def test_runtime_compiles_both_verilator_trace_backends():
    """The native smoke must catch missing compile/link dependencies, not only versions."""
    dockerfile = (REPOSITORY / "deploy/dockerfile").read_text()
    runtime = dockerfile.split("FROM ${UBUNTU_IMAGE} AS runtime", 1)[1]
    assert "apt-get install -y --no-install-recommends liblz4-dev zlib1g-dev" in runtime
    verifier = (REPOSITORY / "deploy/scripts/verify-toolchain.sh").read_text()
    for backend in ("fst", "vcd"):
        assert f"verilator --binary --timing --trace-{backend}" in verifier
        assert f"./obj_{backend}/Vtb" in verifier
        assert f"test -s smoke.{backend}" in verifier
    assert "fst2vcd -f smoke.fst" in verifier
