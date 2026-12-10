"""Verify reset guard recognition in the elaborated Slang process shape."""

from flexsoc.tasks.design.rtl.graph.analysis import _conditional_guards


def _timed_reset(condition):
    """Build a minimal real-shaped timed statement without simulating Slang."""
    return {"kind": "Timed", "stmt": {"kind": "Block", "body": {
        "kind": "Conditional", "conditions": [{"expr": condition}]}}}


def test_scalar_bitwise_inverted_reset_is_a_proven_guard():
    """Slang's scalar ~rst_n form must identify the reset, not a clock."""
    guard = {"kind": "UnaryOp", "op": "BitwiseNot", "type": "logic",
             "operand": {"kind": "NamedValue", "symbol": "25 rst_ni"}}
    assert _conditional_guards(_timed_reset(guard)) == {"25"}


def test_logical_not_reset_is_still_recognized():
    """The existing logical-negation reset behavior remains supported."""
    guard = {"kind": "UnaryOp", "op": "LogicalNot", "type": "logic",
             "operand": {"kind": "NamedValue", "symbol": "26 rst_ni"}}
    assert _conditional_guards(_timed_reset(guard)) == {"26"}


def test_vector_bitwise_inversion_does_not_prove_a_scalar_reset():
    """Do not interpret a vector complement as one scalar reset event."""
    guard = {"kind": "UnaryOp", "op": "BitwiseNot", "type": "logic[3:0]",
             "operand": {"kind": "NamedValue", "symbol": "27 reset_bus"}}
    assert _conditional_guards(_timed_reset(guard)) == set()


def test_compound_guard_is_not_promoted_to_reset():
    """An expression involving two signals must stay unresolved."""
    guard = {"kind": "BinaryOp", "op": "LogicalAnd",
             "left": {"kind": "NamedValue", "symbol": "28 rst_ni"},
             "right": {"kind": "NamedValue", "symbol": "29 enable"}}
    assert _conditional_guards(_timed_reset(guard)) == set()
