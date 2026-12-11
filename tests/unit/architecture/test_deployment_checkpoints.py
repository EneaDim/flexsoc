"""Exercise real checkpoint identities and the CI dependency contract without Docker."""

import os
import runpy
import shutil
import subprocess

import pytest
import yaml

from tests.support.paths import REPOSITORY

INPUTS = (
    'deploy/dockerfile', 'deploy/dockerfile.dockerignore', 'deploy/runtime.lock',
    'deploy/scripts/install-toolchain.sh', 'deploy/scripts/verify-toolchain.sh',
    'deploy/scripts/image.sh', 'deploy/scripts/build.sh', 'deploy/scripts/checkpoint.py',
    '.github/workflows/toolchain-image.yml',
    'src/flexsoc/tasks/core/toolchain/toolchain.lock', 'pyproject.toml', 'uv.lock',
)
NATIVE = ('rtl', 'formal', 'analysis', 'sv2v', 'implementation-deps')
BASE = 'ubuntu:24.04@sha256:' + 'a' * 64
PARENT = 'ghcr.io/eneadim/flexsoc/flexsoc-1.0.0@sha256:' + 'b' * 64
OTHER = 'ghcr.io/eneadim/flexsoc/flexsoc-1.0.0@sha256:' + 'c' * 64


@pytest.fixture
def deployment(tmp_path):
    """Copy only the real metadata inputs into an isolated repository."""
    for name in INPUTS:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPOSITORY / name, target)
    return tmp_path


def invoke(root, stage, *parents, base=BASE, jobs='2'):
    """Execute the actual shell entrypoint for content identity calculation."""
    return subprocess.run(
        ['bash', 'deploy/scripts/build.sh', 'key', stage, *parents],
        cwd=root, env={**os.environ, 'UBUNTU_IMAGE': base, 'FLEXSOC_JOBS': jobs},
        capture_output=True, text=True, check=False,
    )


def key(root, stage, *parents, base=BASE, jobs='2'):
    """Run the actual identity function loaded from the isolated repository."""
    implementation = runpy.run_path(str(root / 'deploy/scripts/checkpoint.py'))
    value = implementation['identity'](stage, base, int(jobs), 'https://github.com/EneaDim/flexsoc', parents)
    assert len(value) == 64
    int(value, 16)
    return value


def keys(root):
    """Collect every independent checkpoint and the OpenROAD child identity."""
    return {stage: key(root, stage) for stage in NATIVE} | {
        'openroad': key(root, 'openroad', PARENT),
        'runtime': key(root, 'runtime', *([PARENT] * 5)),
    }


def test_cudd_url_invalidates_only_analysis_and_runtime(deployment):
    """Changing only the deployment archive URL leaves other native groups intact."""
    before = keys(deployment)
    lock = deployment / 'deploy/runtime.lock'
    lock.write_text(lock.read_text().replace('releases/download/v3.0.0/', 'mirror/v3.0.0/'))
    after = keys(deployment)
    assert {stage for stage in before if before[stage] != after[stage]} == {'analysis', 'runtime'}


def test_python_lock_does_not_invalidate_native_groups(deployment):
    """Python-only changes require runtime assembly, never native recompilation."""
    before = keys(deployment)
    lock = deployment / 'uv.lock'
    lock.write_text(lock.read_text() + '\n# changed Python dependency inputs\n')
    after = keys(deployment)
    assert {stage for stage in before if before[stage] != after[stage]} == {'runtime'}


def test_openroad_pin_and_parent_digest(deployment):
    """Changing OpenROAD inputs invalidates its dependencies and assembled runtime."""
    before = keys(deployment)
    lock = deployment / 'src/flexsoc/tasks/core/toolchain/toolchain.lock'
    lock.write_text(lock.read_text().replace('f552262465b0bfef8f097e258f94bc501d01e19d', 'd' * 40))
    after = keys(deployment)
    assert {stage for stage in before if before[stage] != after[stage]} == {'implementation-deps', 'runtime'}
    assert key(deployment, 'openroad', PARENT) != key(deployment, 'openroad', OTHER)
    assert key(deployment, 'runtime', *([PARENT] * 5)) != key(
        deployment, 'runtime', *([PARENT] * 4), OTHER)


def test_stage_recipe_changes_are_selective(deployment):
    """A change to the Analysis installer does not invalidate unrelated builders."""
    before = keys(deployment)
    script = deployment / 'deploy/scripts/install-toolchain.sh'
    script.write_text(script.read_text().replace('--enable-gtk3', '--disable-gtk3'))
    after = keys(deployment)
    assert {stage for stage in before if before[stage] != after[stage]} == {'analysis'}
    # The runtime identity also changes when the rebuilt Analysis digest changes.
    parents = [PARENT] * 5
    original = key(deployment, 'runtime', *parents)
    parents[2] = OTHER
    assert key(deployment, 'runtime', *parents) != original


def test_untracked_recipe_pin_is_rejected(deployment):
    """Fail closed if a new group consumes an unrelated lock variable."""
    script = deployment / 'deploy/scripts/install-toolchain.sh'
    script.write_text(script.read_text().replace('    rtl)\n', '    rtl)\n        echo "$CUDD_VERSION"\n'))
    result = invoke(deployment, 'rtl')
    assert result.returncode != 0
    assert 'Untracked rtl pins' in result.stderr


def test_digest_and_base_validation(deployment):
    """Refuse mutable parent/base tags and account for platform build inputs."""
    assert invoke(deployment, 'openroad').returncode != 0
    assert invoke(deployment, 'openroad', 'ghcr.io/example/image:latest').returncode != 0
    assert invoke(deployment, 'rtl', base='ubuntu:24.04').returncode != 0
    assert invoke(deployment, 'rtl', jobs='0').returncode != 0
    assert key(deployment, 'rtl') != key(deployment, 'rtl', jobs='3')
    assert key(deployment, 'rtl') != key(deployment, 'rtl', base=BASE[:-1] + 'b')
    result = invoke(deployment, 'rtl')
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == key(deployment, 'rtl')


def test_workflow_persists_before_verification_and_freeze(deployment):
    """Check real workflow boundaries, retry independence and digest-only consumption."""
    workflow = yaml.safe_load((deployment / '.github/workflows/toolchain-image.yml').read_text())
    jobs = workflow['jobs']
    assert jobs['native']['strategy']['fail-fast'] is False
    assert jobs['native']['needs'] == jobs['implementation_deps']['needs'] == 'plan'
    assert set(jobs['openroad']['needs']) == {'plan', 'implementation_deps'}
    assert set(jobs['runtime']['needs']) == {'plan', 'native', 'openroad'}
    assert jobs['verify']['needs'] == 'runtime'
    assert jobs['publish']['needs'] == 'verify'
    assert jobs['verify']['env']['IMAGE'] == '${{ needs.runtime.outputs.ref }}'
    assert jobs['publish']['env']['IMAGE'] == '${{ needs.verify.outputs.ref }}'
    assert set(jobs['dispatch']['needs']) == {'plan', 'publish'}
    for name, job in jobs.items():
        commands = '\n'.join(step.get('run', '') for step in job['steps'])
        assert ('image.sh freeze' in commands) == (name == 'publish')
        assert ('git push' in commands) == (name == 'publish')
    script = (deployment / 'deploy/scripts/build.sh').read_text()
    assert '--push' in script and 'mode=max' in script
    assert 'docker-image://${parents[0]}' in script
    assert 'docker-image://${parents[i]}' in script
