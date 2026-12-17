"""Conformance boundaries shared by the standalone runtime and framework."""

import pytest

from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Scoreboard, StreamExpectation


async def sequence(tb):
    """Define an independent authored sequence without a Model dependency."""
    await tb.send("input")
    await tb.wait_checked("output")


def test_model_is_optional_for_independent_exact_expectations():
    """An independently specified transaction does not require Model Evidence."""
    case = Scenario("directed", sequence, inputs={"input": ({"data": 3},)},
                    expected={"output": (StreamExpectation(({"data": 9},)),)})
    case.validate()
    assert case.vector_dependencies == ()
    board = Scoreboard()
    board.expect("output", case.expected["output"][0])
    board.observe("output", {"data": 9}, 0)
    board.finish()
    assert board.metrics()["passed_checks"] == 1


def test_later_expectation_cannot_change_existing_queue():
    """A subsequent configuration must not rewrite earlier expected values."""
    board = Scoreboard()
    first = {"data": 6}
    board.expect("output", StreamExpectation((first,)))
    first["data"] = 9
    board.expect("output", StreamExpectation(({"data": 9},)))
    board.observe("output", {"data": 6}, 0)
    board.observe("output", {"data": 9}, 0)
    board.finish()
    with pytest.raises(AssertionError, match="unexpected"):
        board.observe("output", {"data": 9}, 0)
