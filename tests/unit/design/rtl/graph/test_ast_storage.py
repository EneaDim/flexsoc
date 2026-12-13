"""Verify native AST storage without substituting a tool for Slang."""
import gzip
import json

import pytest

from flexsoc.tasks.design.rtl.graph.ast import ast_name, compress_ast, read_ast
from flexsoc.tasks.design.rtl.graph.graph import Graph


def test_ast_storage_preserves_original_bytes_and_json(tmp_path):
    """Native bytes, whitespace and source coordinates survive gzip exactly."""
    raw = tmp_path / "ast.json"
    original = b'{\n  "design": {"members": []}, "definitions": []\n}\n'
    raw.write_bytes(original)
    compressed = tmp_path / "ast.json.gz"
    compress_ast(raw, compressed)
    assert gzip.decompress(compressed.read_bytes()) == original
    assert read_ast(raw) == read_ast(compressed) == json.loads(original)
    again = tmp_path / "second.gz"
    compress_ast(raw, again)
    assert again.read_bytes() == compressed.read_bytes()
    assert raw.read_bytes() == original
    assert ast_name({"schema": 1}) == raw.name
    assert ast_name({"schema": 2, "ast_file": compressed.name}) == compressed.name


@pytest.mark.parametrize("index", [
    {"schema": 2}, {"schema": 3, "ast_file": "ast.json.gz"},
    {"schema": 1, "ast_file": "ast.json.gz"},
    {"schema": 2, "ast_file": "../ast.json.gz"},
])
def test_index_cannot_select_an_arbitrary_ast(index):
    with pytest.raises(ValueError, match="storage schema"):
        ast_name(index)


def test_ast_rejects_duplicate_keys_and_symlinks(tmp_path):
    raw = tmp_path / "ast.json"
    raw.write_text('{"design": {}, "design": {}}')
    compressed = tmp_path / "ast.json.gz"
    compress_ast(raw, compressed)
    for path in (raw, compressed):
        with pytest.raises(ValueError, match="duplicate JSON key"):
            read_ast(path)
    compressed.unlink()
    compressed.symlink_to(raw)
    with pytest.raises(ValueError, match="unsafe AST"):
        read_ast(compressed)


def test_graph_storage_selection_does_not_migrate_or_guess(tmp_path):
    # Exercise selection alone: no Filelist or native Evidence is fabricated.
    graph = object.__new__(Graph)
    graph.raw_ast = tmp_path / "ast.json"
    graph.compressed_ast = tmp_path / "ast.json.gz"
    assert graph.ast == graph.compressed_ast
    graph.raw_ast.write_bytes(b'{}\n')
    assert graph.ast == graph.raw_ast
    assert not graph.compressed_ast.exists()
    compress_ast(graph.raw_ast, graph.compressed_ast)
    with pytest.raises(ValueError, match="ambiguous Graph AST"):
        _ = graph.ast
    graph.raw_ast.unlink()
    assert graph.ast == graph.compressed_ast
