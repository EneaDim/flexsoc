"""Known-answer checks of the authored controller cycle model."""
from fsm_ip_model import STATUS, inputs, outputs, step


# One independent event vector for every specified transition.
EDGES = (
    ("RESET", ("reset_done_i",), "IDLE"),
    ("IDLE", ("cmd_pending_i",), "WAIT_CMD"),
    ("IDLE", ("sleep_req_i",), "LOW_POWER"),
    ("LOW_POWER", ("wake_i",), "IDLE"),
    ("WAIT_CMD", ("cmd_valid_i",), "PREFETCH"),
    ("WAIT_CMD", ("flush_req_i",), "FLUSH"),
    ("PREFETCH", ("prefetch_done_i",), "EXECUTE"),
    ("EXECUTE", ("exec_done_i",), "WRITEBACK"),
    ("EXECUTE", ("error_i",), "ERROR"),
    ("WRITEBACK", ("writeback_done_i",), "IDLE"),
    ("WRITEBACK", ("writeback_done_i", "cmd_pending_i"), "WAIT_CMD"),
    ("FLUSH", ("flush_done_i",), "IDLE"),
    ("FLUSH", ("flush_done_i", "cmd_pending_i"), "WAIT_CMD"),
    ("ERROR", ("fatal_error_i",), "SHUTDOWN"),
    ("ERROR", ("clear_error_i",), "IDLE"),
    ("SHUTDOWN", ("restart_i",), "RESET"),
)


def test_reset_and_hold():
    """Check the reset code and status and inactive events in every state."""
    assert outputs("RESET") == {"state_o": 0, "busy_o": 1, "valid_o": 0,
                                "error_o": 0, "low_power_o": 0, "dbg_o": 0}
    for state in STATUS:
        assert step(state, inputs()) == state


def test_transition_contract():
    """Check all sixteen directed transition decisions and distinct state codes."""
    assert len({(source, target) for source, _, target in EDGES}) == 16
    for source, active, target in EDGES:
        assert step(source, inputs(*active)) == target
    assert [outputs(state)["state_o"] for state in STATUS] == list(range(10))


def test_priority():
    """Check each conflicting event pair independently of the RTL generator."""
    assert step("IDLE", inputs("cmd_pending_i", "sleep_req_i")) == "WAIT_CMD"
    assert step("WAIT_CMD", inputs("cmd_valid_i", "flush_req_i")) == "FLUSH"
    assert step("EXECUTE", inputs("exec_done_i", "error_i")) == "ERROR"
    assert step("ERROR", inputs("clear_error_i", "fatal_error_i")) == "SHUTDOWN"
