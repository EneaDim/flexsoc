"""Exercise malformed sealed records and safe publication of file inventories."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import hashlib
import json

import pytest

from flexsoc.tasks.core.evidence.evidence import EvidenceRequest, EvidenceTask

from flexsoc.tasks.core.evidence.store import EvidenceStore


def sealed_record(run, payload):
    """Write deliberately invalid bytes with a matching seal for inspection."""
    path = run / '.flexsoc/evidence/config/evidence.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(payload).encode() if isinstance(payload, dict) else payload
    path.write_bytes(content)
    path.with_suffix('.sha256').write_text(hashlib.sha256(content).hexdigest() + '\n')
    return path


@pytest.mark.parametrize('case', ['empty', 'overlap', 'accepted-output', 'noncanonical', 'duplicate-key'])
def test_invalid_sealed_record(tmp_path, case):
    """A matching seal must not make an invalid record trustworthy."""
    source = tmp_path / 'source.txt'
    source.write_text('source')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    payload = {'state': 'RECORDED', 'inputs': {source.name: digest}, 'outputs': {}}
    if case == 'empty':
        payload['inputs'] = {}
    elif case == 'overlap':
        payload['inputs'][source.name] = '0' * 64
        payload['outputs'][source.name] = digest
    elif case == 'accepted-output':
        payload.update(state='ACCEPTED', inputs={}, outputs={source.name: digest})
    elif case == 'noncanonical':
        payload['inputs'] = {'./source.txt': digest}
    else:
        payload = ('{"state":"RECORDED","inputs":{},"inputs":'
                   + json.dumps({source.name: digest}) + ',"outputs":{}}').encode()
    path = sealed_record(tmp_path, payload)
    before = path.read_bytes()
    entry = EvidenceTask(EvidenceRequest(tmp_path, stage='config')).run().entries[0]
    assert entry.integrity == 'CORRUPT'
    assert entry.reason
    assert path.read_bytes() == before


def test_reject_ambiguous_write_without_replacing_record(tmp_path):
    """Refuse overlapping input/output roles before changing either record file."""
    source = tmp_path / 'source.txt'
    source.write_text('source')
    files = {source.name: source}
    entry = EvidenceTask(EvidenceRequest(tmp_path, 'accept', 'config', files)).run().entries[0]
    paths = (entry.record, entry.record.with_suffix('.sha256'))
    before = [path.read_bytes() for path in paths]
    with pytest.raises(ValueError, match='overlap'):
        EvidenceTask(EvidenceRequest(tmp_path, 'record', 'config', files, files)).run()
    assert [path.read_bytes() for path in paths] == before


def test_intermediate_symlink_rejected(tmp_path):
    """An in-workspace directory symlink is unsafe in both read and write paths."""
    real = tmp_path / 'real'
    real.mkdir()
    source = real / 'source.txt'
    source.write_text('source')
    path = tmp_path / 'alias'
    path.symlink_to(real, target_is_directory=True)
    name = 'alias/source.txt'
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    sealed_record(tmp_path, {'state': 'ACCEPTED', 'inputs': {name: digest}, 'outputs': {}})
    task = EvidenceStore(tmp_path)
    assert task.inspect_one("config").integrity == 'CORRUPT'
    with pytest.raises(ValueError, match='unsafe'):
        task.fingerprint({name: path / source.name})


def test_invalid_record_does_not_hide_other_stages(tmp_path, capsys):
    """Public inspection reports reasons without repairing damaged records."""
    from flexsoc.interfaces.cli.core.evidence.command import EvidenceCLI

    source = tmp_path / 'source.txt'
    source.write_text('source')
    valid = EvidenceTask(EvidenceRequest(tmp_path, 'accept', 'spec', {source.name: source})).run().entries[0]
    path = sealed_record(tmp_path, {'state': 'ACCEPTED', 'inputs': {}, 'outputs': {}})
    malformed = path.parent.parent / 'invalid stage' / 'evidence.json'
    malformed.parent.mkdir()
    malformed.write_text('{}')
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.rglob('*') if p.is_file()}
    cli = EvidenceCLI()
    assert cli.run(['--ws', str(tmp_path), '--show', '--json']) == 0
    rows = {row['stage']: row for row in json.loads(capsys.readouterr().out)['stages']}
    assert rows['config']['evidence_state'] == 'INVALID'
    assert 'empty evidence inventory' in rows['config']['reason']
    assert rows['invalid stage']['evidence_state'] == 'INVALID'
    assert rows[valid.stage]['evidence_state'] == 'CLEAN'
    assert cli.run(['--ws', str(tmp_path), '--show', '--plain']) == 0
    assert 'empty evidence inventory' in capsys.readouterr().out
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before} == before


def test_published_ip_evidence_is_unchanged(tmp_path):
    """Inspect the four checked-in L2 releases without migrating their records."""

    from flexsoc.tasks.core.package.release import Release
    library = TEST_REPOSITORY / 'hw/ips'
    for ip in ('ethernet', 'gpio', 'rv_timer', 'uart'):
        release = tmp_path / ip
        Release(library / ip / '1.0.0').materialize(release)
        paths = tuple((release / '.flexsoc/evidence').rglob('evidence.json'))
        assert paths
        entries = EvidenceTask(EvidenceRequest(release)).run().entries
        records = {entry.record for entry in entries if entry.integrity == 'VERIFIED'}
        assert records == set(paths)
        assert all(entry.freshness == 'CLEAN' for entry in entries if entry.record in records)


def test_invalid_soc_inventory_does_not_abort_inspection(tmp_path):
    """Malformed dependency metadata cannot abort the rest of the inventory."""
    settings = tmp_path / '.flexsoc/settings.json'
    settings.parent.mkdir()
    settings.write_text('{}')
    source = tmp_path / 'design/model/model.py'
    source.parent.mkdir(parents=True)
    source.write_text('pass\n')
    task = EvidenceTask(EvidenceRequest(tmp_path, 'accept', 'design/model',
                                       {source.relative_to(tmp_path).as_posix(): source}))
    assert task.run().entries[0].freshness == 'CLEAN'
    settings.write_text('[]')
    entries = EvidenceTask(EvidenceRequest(tmp_path)).run().entries
    model = next(entry for entry in entries if entry.stage == 'design/model')
    assert model.integrity == 'CORRUPT'
    assert 'invalid model dependency settings' in model.reason
    assert any(entry.stage == 'spec' and entry.state == 'MISSING' for entry in entries)
