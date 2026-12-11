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


def test_stack_pin_invalidates_only_sv2v_and_runtime(deployment):
    """The Stack bootstrap is a verified input of SV2V, not of other native builders."""
    before = keys(deployment)
    lock = deployment / 'deploy/runtime.lock'
    values = runpy.run_path(str(deployment / 'deploy/scripts/checkpoint.py'))['lock_values'](
        'deploy/runtime.lock')
    assert values['STACK_VERSION'] in values['STACK_URL']
    assert len(values['STACK_SHA256']) == 64
    int(values['STACK_SHA256'], 16)
    lock.write_text(lock.read_text().replace(values['STACK_SHA256'], 'e' * 64))
    after = keys(deployment)
    assert {stage for stage in before if before[stage] != after[stage]} == {'sv2v', 'runtime'}
    installer = (deployment / 'deploy/scripts/install-toolchain.sh').read_text()
    preflight = (deployment / 'deploy/scripts/build.sh').read_text()
    assert installer.index('archive "$STACK_URL" "$STACK_SHA256"') < installer.index(
        '"$stack_bin" --jobs')
    assert 'archive "$STACK_URL" "$STACK_SHA256"' in preflight


def test_tk_dependencies_are_group_local(deployment):
    """Adding Tk to Analysis and runtime must not invalidate expensive native peers."""
    before = keys(deployment)
    dockerfile = deployment / 'deploy/dockerfile'
    text = dockerfile.read_text()
    assert 'tk-dev' not in text.split('FROM ${UBUNTU_IMAGE} AS native-base', 1)[1].split(
        'FROM native-base AS rtl-builder', 1)[0]
    assert 'tk-dev' in text.split('FROM native-base AS analysis-builder', 1)[1].split(
        'FROM scratch AS analysis-checkpoint', 1)[0]
    assert 'libtk8.6' in text.split('FROM ${UBUNTU_IMAGE} AS runtime', 1)[1]
    dockerfile.write_text(text.replace('tk-dev', 'tk8.6-dev').replace('libtk8.6', 'tk8.6'))
    after = keys(deployment)
    assert {stage for stage in before if before[stage] != after[stage]} == {'analysis', 'runtime'}


def test_manual_branch_preview_cannot_publish(deployment):
    """Manual preview reaches native verification without freezing or dispatching main."""
    workflow = yaml.safe_load((deployment / '.github/workflows/toolchain-image.yml').read_text())
    triggers = workflow.get('on', workflow.get(True))
    assert triggers['push']['branches'] == ['main']
    assert triggers['workflow_dispatch']['inputs']['base_image']['default'] == ''
    assert workflow['concurrency']['group'] == 'flexsoc-toolchain-image'
    jobs = workflow['jobs']
    assert "github.event_name == 'workflow_dispatch'" in jobs['plan']['if']
    assert "startsWith(github.ref, 'refs/heads/')" in jobs['plan']['if']
    assert jobs['publish']['if'] == "github.ref == 'refs/heads/main'"
    assert "github.ref == 'refs/heads/main'" in jobs['dispatch']['if']
    assert 'GITHUB_STEP_SUMMARY' in jobs['verify']['steps'][-1]['run']
    plan = jobs['plan']['steps'][-1]['run']
    assert '"$GITHUB_REF" == refs/heads/main' in plan
    assert '"$REQUESTED_BASE"' in plan
    assert 'build.sh digest "$REQUESTED_BASE"' in plan
    for job in jobs.values():
        for step in job['steps']:
            if 'run' in step:
                result = subprocess.run(['bash', '-n'], input=step['run'], text=True,
                                        capture_output=True, check=False)
                assert result.returncode == 0, result.stderr


def test_invalid_preview_base_is_rejected_before_registry(deployment):
    """Run the actual plan shell against a mutable base and fail before Docker access."""
    workflow = yaml.safe_load((deployment / '.github/workflows/toolchain-image.yml').read_text())
    plan = workflow['jobs']['plan']['steps'][-1]['run']
    output = deployment / 'github-output'
    result = subprocess.run(
        ['bash', '-e', '-o', 'pipefail', '-c', plan], cwd=deployment,
        env={**os.environ, 'GITHUB_REF': 'refs/heads/deploy/fix', 'FORCE_REBUILD': 'false',
             'REQUESTED_BASE': 'ubuntu:24.04', 'GITHUB_OUTPUT': str(output)},
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2
    assert 'base_image must be a pinned' in result.stderr
    assert output.read_text() == 'current=false\n'


def test_formal_release_tags_are_locked(deployment):
    """Fetch only the locked release tags and verify their commit and banner before publishing."""
    before = keys(deployment)
    script = deployment / 'deploy/scripts/install-toolchain.sh'
    text = script.read_text()
    for tool in ('sby', 'eqy'):
        name = tool.upper()
        assert f'git -C {tool} fetch --depth=1 origin "refs/tags/v${{{name}_VERSION}}:refs/tags/v${{{name}_VERSION}}"' in text
        assert f'test "$(git -C {tool} rev-parse "v${{{name}_VERSION}}^{{commit}}")" = "${name}_REF"' in text
        assert f'"YOSYS_RELEASE_VERSION={name} v${{{name}_VERSION}}"' in text
        assert f'test "$("$prefix/bin/{tool}" --version)" = "{name} v${{{name}_VERSION}}"' in text
    script.write_text(text.replace('refs/tags/v${SBY_VERSION}:refs/tags/v${SBY_VERSION}', 'refs/tags/v${SBY_VERSION}:refs/tags/alternate'))
    after = keys(deployment)
    assert {stage for stage in before if before[stage] != after[stage]} == {'formal'}


def test_formal_python_dependency_and_early_validation(deployment):
    """Keep the frontend dependency local and validate it before the expensive compiler build."""
    before = keys(deployment)
    dockerfile = deployment / 'deploy/dockerfile'
    text = dockerfile.read_text()
    native = text.split('FROM ${UBUNTU_IMAGE} AS native-base', 1)[1].split(
        'FROM native-base AS rtl-builder', 1)[0]
    formal = text.split('FROM native-base AS formal-builder', 1)[1].split(
        'FROM scratch AS formal-checkpoint', 1)[0]
    assert 'python3-click' not in native
    assert 'python3-click' in formal and 'python3-click' in text.split('AS runtime', 1)[1]
    installer = (deployment / 'deploy/scripts/install-toolchain.sh').read_text()
    formal_recipe = installer.split('    formal)\n', 1)[1].split('        ;;', 1)[0]
    assert formal_recipe.index('import click, sqlite3') < formal_recipe.index('cmake_install yosys')
    assert formal_recipe.index('bin/sby" --version') < formal_recipe.index('cmake_install yosys')
    assert formal_recipe.index('git -C eqy rev-parse') < formal_recipe.index('cmake_install yosys')
    dockerfile.write_text(text.replace('install -y --no-install-recommends python3-click',
                                       'install -y --no-install-recommends python3-click python3-foo'))
    after = keys(deployment)
    assert {stage for stage in before if before[stage] != after[stage]} == {'formal'}


def test_runtime_verifier_reports_failed_commands_and_exercises_eqy(deployment):
    """Preserve native error output and require an actual bounded EQY smoke proof."""
    verifier = (deployment / 'deploy/scripts/verify-toolchain.sh').read_text()
    function = verifier.split('version() {', 1)[1].split('\n}', 1)[0]
    result = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c',
                             'version() {' + function + '\n}\n'
                             "version expected bash -c 'echo missing-module >&2; exit 7'"],
                            capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert 'Version command failed:' in result.stderr and 'missing-module' in result.stderr
    assert 'version "SBY v${SBY_VERSION}" sby --version' in verifier
    assert 'version "EQY v${EQY_VERSION}" eqy --version' in verifier
    assert 'timeout --kill-after=5s 120s eqy -f -j 1 equiv.eqy' in verifier
    assert 'test -f equiv/PASS' in verifier


def test_sv2v_release_identity_is_group_local(deployment):
    """Keep the release validation local to SV2V and require a converted runtime smoke."""
    before = keys(deployment)
    script = deployment / 'deploy/scripts/install-toolchain.sh'
    text = script.read_text()
    recipe = text.split('    sv2v)\n', 1)[1]
    fetch = 'git -C sv2v fetch --depth=1 origin "refs/tags/v${SV2V_VERSION}:refs/tags/v${SV2V_VERSION}"'
    check = 'test "$(git -C sv2v rev-parse "v${SV2V_VERSION}^{commit}")" = "$SV2V_REF"'
    assert recipe.index(fetch) < recipe.index(check) < recipe.index('"$stack_bin" --jobs')
    assert recipe.index('"$stack_bin" --jobs') < recipe.index('bin/sv2v" --version')
    assert '"sv2v v${SV2V_VERSION}"|"sv2v ${SV2V_VERSION}")' in recipe
    script.write_text(text.replace(fetch, fetch + ' # changed release recipe'))
    after = keys(deployment)
    assert {stage for stage in before if before[stage] != after[stage]} == {'sv2v'}
    verifier = deployment / 'deploy/scripts/verify-toolchain.sh'
    text = verifier.read_text()
    assert 'version "$SV2V_VERSION" sv2v --version' in text
    assert 'sv2v dut.sv > converted.v' in text
    assert 'iverilog -g2005 -s dut -o converted-check converted.v' in text
    assert 'iverilog -g2012 -s tb -o converted-sim converted.v tb.sv' in text
    assert 'vvp converted-sim' in text
    verifier.write_text(text + '\n# changed runtime smoke\n')
    final = keys(deployment)
    assert {stage for stage in after if after[stage] != final[stage]} == {'runtime'}


@pytest.mark.parametrize('matching_tag', [True, False])
def test_sv2v_release_tag_checks_real_git(deployment, tmp_path, matching_tag):
    """Execute the installer tag check against a real shallow checkout of an annotated tag."""
    source = tmp_path / 'source'
    source.mkdir()

    def git(directory, *args):
        """Run Git with local identity and return its stdout."""
        return subprocess.check_output(
            ['git', '-C', str(directory), '-c', 'user.name=FlexSoC Test',
             '-c', 'user.email=test@example.invalid', *args], text=True,
        ).strip()

    git(source, 'init', '-q')
    git(source, 'commit', '--allow-empty', '-qm', 'Pinned source')
    pinned = git(source, 'rev-parse', 'HEAD')
    if not matching_tag:
        git(source, 'commit', '--allow-empty', '-qm', 'Wrong release')
    git(source, 'tag', '-a', 'v0.0.13', '-m', 'Release')
    checkout = tmp_path / 'sv2v'
    checkout.mkdir()
    git(checkout, 'init', '-q')
    git(checkout, 'remote', 'add', 'origin', source.as_uri())
    git(checkout, 'fetch', '--depth=1', 'origin', pinned)
    git(checkout, 'checkout', '--detach', 'FETCH_HEAD')
    assert git(checkout, 'tag', '--list') == ''
    recipe = (deployment / 'deploy/scripts/install-toolchain.sh').read_text()
    recipe = recipe.split('    sv2v)\n', 1)[1]
    commands = '\n'.join(line for line in recipe.splitlines() if
                         'git -C sv2v fetch' in line or 'git -C sv2v rev-parse' in line)
    assert len(commands.splitlines()) == 2
    result = subprocess.run(
        ['bash', '-e', '-o', 'pipefail', '-c', commands], cwd=tmp_path,
        env={**os.environ, 'SV2V_VERSION': '0.0.13', 'SV2V_REF': pinned},
        capture_output=True, text=True, check=False,
    )
    assert (result.returncode == 0) is matching_tag, result.stderr
    assert git(checkout, 'rev-parse', 'HEAD') == pinned
    if matching_tag:
        assert git(checkout, 'describe', '--tags', '--exact-match') == 'v0.0.13'
