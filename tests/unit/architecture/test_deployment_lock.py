"""Exercise the deployment digest contract without claiming a native image build."""

import shutil
import subprocess

from tests.support.paths import REPOSITORY


def test_image_identity_rejects_stale_and_invalid_lock(tmp_path):
    """Use the real shell lock utility against isolated copies of its build inputs."""
    inputs = (
        'deploy/dockerfile', 'deploy/dockerfile.dockerignore', 'deploy/runtime.lock',
        'deploy/scripts/install-toolchain.sh', 'deploy/scripts/verify-toolchain.sh',
        'deploy/scripts/image.sh', 'deploy/scripts/build.sh', 'deploy/scripts/checkpoint.py',
        '.github/workflows/toolchain-image.yml',
        'src/flexsoc/tasks/core/toolchain/toolchain.lock', 'pyproject.toml', 'uv.lock',
    )
    for name in inputs:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPOSITORY / name, target)
    script = tmp_path / 'deploy/scripts/image.sh'

    def invoke(*args):
        """Run the actual metadata utility, never a fake Docker executable."""
        return subprocess.run(['bash', str(script), *args], cwd=tmp_path,
                              capture_output=True, text=True, check=False)

    assert invoke('resolve').returncode != 0
    assert invoke('freeze', 'invalid').returncode != 0
    # A synthetic digest is used only to test metadata syntax, not image verification.
    digest = 'sha256:' + 'a' * 64
    assert invoke('freeze', digest).returncode == 0
    lock = tmp_path / 'deploy/image.lock'
    original = lock.read_bytes()
    result = invoke('resolve')
    assert result.returncode == 0
    assert result.stdout.strip().endswith('@' + digest)
    assert lock.read_bytes() == original
    (tmp_path / 'deploy/runtime.lock').write_text('changed\n')
    assert invoke('resolve').returncode != 0
    assert lock.read_bytes() == original
    assert invoke('freeze', digest).returncode == 0
    assert invoke('resolve').returncode == 0
    lock.write_text(lock.read_text() + 'unexpected=value\n')
    assert invoke('resolve').returncode != 0
