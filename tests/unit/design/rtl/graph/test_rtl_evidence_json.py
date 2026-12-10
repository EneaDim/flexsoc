"""Check JSON Evidence states without invoking RTL producers."""
from __future__ import annotations

from pathlib import Path

import pytest

from flexsoc.tasks.design.rtl.flist.flist import FilelistResult
from flexsoc.tasks.design.rtl.graph.graph import GraphResult


@pytest.mark.component
@pytest.mark.parametrize("status,expected", [
    ("CLEAN", "CLEAN"),
    ("STALE", "STALE"),
    ("MISSING", "MISSING"),
    ("CORRUPT", "INVALID"),
])
def test_rtl_producer_json_evidence_state(status, expected):
    """Expose the same user-facing Evidence state for Filelist and Graph."""
    filelist = FilelistResult("summary", "reg_iface", "demo", Path("rtl.f"),
                              (), (), status, "UNKNOWN", "MISSING")
    graph = GraphResult("summary", "reg_iface", "demo", status,
                        Path("ast.json"), Path("graph.json"), Path("slang.log"),
                        "UNKNOWN", "MISSING")
    for result in (filelist, graph):
        payload = result.as_dict()
        assert payload["evidence_state"] == expected
        assert payload["status"] == status
