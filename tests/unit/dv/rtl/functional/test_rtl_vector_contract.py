"""FIFO checking contracts, distinct from real simulator verification."""
import pytest
from flexsoc.tasks.dv.rtl.functional.tests import Scoreboard, StreamExpectation


def test_fifo_tickets_and_frame_gap():
    """Match every field in order and distinguish consecutive frame tickets."""
    board = Scoreboard()
    first = board.expect('out', StreamExpectation(({'data': 1}, {'data': 2}), contiguous=True))
    second = board.expect('out', StreamExpectation(({'data': 3},), min_idle_cycles=2))
    assert first == ('out', 2) and second == ('out', 3)
    board.observe('out', {'data': 1}, 5)
    board.observe('out', {'data': 2}, 0)
    board.observe('out', {'data': 3}, 2)
    board.finish()
    assert board.completed == {'out': 3} and board.executed == 3


@pytest.mark.parametrize('failure', ['missing', 'extra', 'mismatch', 'gap', 'fields'])
def test_scoreboard_rejects_bad_observations(failure):
    """Detect missing, extra and corrupted data independently of EDA."""
    board = Scoreboard()
    board.expect('out', StreamExpectation(({'data': 1},), min_idle_cycles=2))
    with pytest.raises(AssertionError):
        if failure == 'missing':
            board.finish()
        elif failure == 'extra':
            board.observe('out', {'data': 1}, 2)
            board.observe('out', {'data': 1}, 2)
        elif failure == 'mismatch':
            board.observe('out', {'data': 2}, 2)
        elif failure == 'gap':
            board.observe('out', {'data': 1}, 1)
        else:
            board.observe('out', {'wrong': 1}, 2)
    assert board.failed == 1
