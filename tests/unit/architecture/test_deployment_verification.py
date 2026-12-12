"""Verify strict smoke/CI preparation without requiring Docker or network access."""

import shlex
import subprocess

import yaml

from tests.support.paths import REPOSITORY


def commands(filename, job):
    workflow = yaml.safe_load((REPOSITORY / ".github/workflows" / filename).read_text())
    return next(step["run"] for step in workflow["jobs"][job]["steps"]
                if "python -m pytest" in step.get("run", ""))


def test_toolchain_smoke_prepares_locked_vendor_inputs():
    script = commands("toolchain-image.yml", "verify")
    assert script.index("uv sync --locked") < script.index("fx vendor --fetch opentitan_reggen")
    assert script.index("fx vendor --fetch opentitan_reggen") < script.index("python -m pytest")
    assert script.index("fx vendor --fetch lowrisc_ip") < script.index("python -m pytest")
    assert "-v -rs --require-eda" in script and "[tlul-single]" in script
    assert "bash -ec" in script and 'bash /opt/flexsoc/verify-toolchain.sh' in script
    subprocess.run(["bash", "-n"], input=script, text=True, check=True)
    # Also parse the inner container command, which is quoted in the outer shell.
    args = shlex.split(script[script.index('docker run --rm -v'):script.index('echo "ref=')])
    subprocess.run(["bash", "-n"], input=args[args.index("-ec") + 1], text=True, check=True)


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
