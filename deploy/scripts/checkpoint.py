#!/usr/bin/env python3
"""Derive a checkpoint identity from its actual build inputs, not the whole checkout."""

import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
LOCK = 'src/flexsoc/tasks/core/toolchain/toolchain.lock'
RUNTIME = 'deploy/runtime.lock'
GROUPS = {
    'rtl': ('SLANG_', 'VERILATOR_', 'VERIBLE_', 'IVERILOG_'),
    'formal': ('BOOST_', 'YOSYS_', 'SBY_', 'EQY_', 'BITWUZLA_', 'BOOLECTOR_'),
    'analysis': ('CUDD_', 'OPENSTA_', 'GTKWAVE_', 'SURFER_'),
    'sv2v': ('SV2V_', 'STACK_'),
    'implementation-deps': ('ORFS_', 'OPENROAD_', 'KLAYOUT_VERSION'),
}
DEPS = {
    'openroad': ('implementation-deps',),
    'runtime': ('rtl', 'formal', 'analysis', 'sv2v', 'openroad'),
}
DIGEST_REF = re.compile(r'[^\s@]+@sha256:[0-9a-f]{64}')


def lock_values(path):
    """Read the canonical assignment-only deployment and engineering locks."""
    values = {}
    for line in (ROOT / path).read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            name, value = line.split('=', 1)
            if name in values or not re.fullmatch(r'[A-Z][A-Z0-9_]*', name):
                raise ValueError(f'Invalid lock assignment: {name}')
            values[name] = value
    return values


def identity(stage, base, jobs, source, dependencies):
    """Hash the selected recipes, pins, base and immutable parent references."""
    if not DIGEST_REF.fullmatch(base) or jobs < 1:
        raise ValueError('A pinned base image and positive build job count are required')
    required = DEPS.get(stage, ())
    if len(dependencies) != len(required) or not all(
            DIGEST_REF.fullmatch(ref) for ref in dependencies):
        raise ValueError(f'{stage} requires digest references for {required}')
    dockerfile = (ROOT / 'deploy/dockerfile').read_text()
    parts = re.split(r'^FROM .*? AS ([a-z0-9-]+)\s*\n', dockerfile, flags=re.M)
    stages = dict(zip(parts[1::2], parts[2::2]))
    # Include the FROM lines as well as stage bodies (including base inheritance).
    headers = {name: header for header, name in re.findall(
        r'^(FROM .*? AS ([a-z0-9-]+))\s*$', dockerfile, flags=re.M)}
    data = {'schema': 1, 'stage': stage, 'platform': 'linux/amd64', 'base': base,
            'dockerfile_header': parts[0], 'parents': dict(zip(required, dependencies)),
            'ignore': (ROOT / 'deploy/dockerfile.dockerignore').read_text()}
    if stage in GROUPS:
        data['jobs'] = jobs
        names = ('implementation-deps',) if stage == 'implementation-deps' else (
            'native-base', f'{stage}-builder', f'{stage}-checkpoint')
        pins = lock_values(LOCK) | lock_values(RUNTIME)
        data['pins'] = {key: value for key, value in pins.items()
                        if key.startswith(GROUPS[stage])}
        if stage == 'analysis':
            # Deployment uses the release URL, not the obsolete engineering URL.
            data['pins'].pop('CUDD_URL')
        if stage != 'implementation-deps':
            script = (ROOT / 'deploy/scripts/install-toolchain.sh').read_text()
            common, cases = script.split('case "$group" in\n', 1)
            body = re.search(rf'^    {stage}\)\n(.*?)^        ;;', cases, re.M | re.S)
            if body is None:
                raise ValueError(f'Missing installer recipe for {stage}')
            data['installer'] = common + body.group(0)
    elif stage == 'openroad':
        data['jobs'] = jobs
        names = ('implementation-builder', 'openroad-checkpoint')
    elif stage == 'runtime':
        names = ('runtime',)
        data['source'] = source
        data['files'] = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                         for name in (LOCK, RUNTIME, 'pyproject.toml', 'uv.lock',
                                      'deploy/scripts/verify-toolchain.sh')}
    else:
        raise ValueError(f'Unknown checkpoint: {stage}')
    data['recipes'] = {name: headers[name] + '\n' + stages[name] for name in names}
    if stage in GROUPS:
        # Fail if a new recipe starts consuming a lock pin outside its identity.
        recipe = data.get('installer', '') + '\n'.join(data['recipes'].values())
        references = set(re.findall(r'\$\{?([A-Z][A-Z0-9_]*)', recipe))
        missing = (references & pins.keys()) - data['pins'].keys()
        if missing:
            raise ValueError(f'Untracked {stage} pins: {sorted(missing)}')
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def main():
    """Print the identity for use by both CI and the local build script."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=(*GROUPS, *DEPS))
    parser.add_argument('base')
    parser.add_argument('jobs', type=int)
    parser.add_argument('source')
    parser.add_argument('dependencies', nargs='*')
    args = parser.parse_args()
    try:
        print(identity(args.stage, args.base, args.jobs, args.source, args.dependencies))
    except (ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
