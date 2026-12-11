"""Independent cycle contract for the ten-state controller."""

# State order is part of the public encoded state contract.
STATUS = {
    "RESET": (1, 0, 0, 0, 0), "IDLE": (0, 0, 0, 0, 0),
    "WAIT_CMD": (1, 0, 0, 0, 0), "PREFETCH": (1, 0, 0, 0, 1),
    "EXECUTE": (1, 1, 0, 0, 0), "WRITEBACK": (1, 1, 0, 0, 0),
    "FLUSH": (1, 0, 0, 0, 1), "ERROR": (0, 0, 1, 0, 1),
    "LOW_POWER": (0, 0, 0, 1, 0), "SHUTDOWN": (0, 0, 1, 0, 1),
}
INPUTS = ("reset_done_i", "cmd_pending_i", "sleep_req_i", "wake_i", "cmd_valid_i",
          "flush_req_i", "prefetch_done_i", "exec_done_i", "error_i", "writeback_done_i",
          "flush_done_i", "fatal_error_i", "clear_error_i", "restart_i")
OUTPUTS = ("busy_o", "valid_o", "error_o", "low_power_o", "dbg_o")


def inputs(*active):
    """Return a complete input vector with only named events asserted."""
    if not set(active) <= set(INPUTS):
        raise ValueError("Unknown controller input")
    return {name: int(name in active) for name in INPUTS}


def outputs(state):
    """Return the encoded state and five simultaneous registered status values."""
    return {"state_o": tuple(STATUS).index(state), **dict(zip(OUTPUTS, STATUS[state]))}


def step(state, i):
    """Evaluate one rising edge using independently authored event precedence."""
    if state == "RESET" and i["reset_done_i"]:
        return "IDLE"
    if state == "IDLE":
        if i["cmd_pending_i"]:
            return "WAIT_CMD"
        if i["sleep_req_i"]:
            return "LOW_POWER"
    if state == "LOW_POWER" and i["wake_i"]:
        return "IDLE"
    if state == "WAIT_CMD":
        if i["flush_req_i"]:
            return "FLUSH"
        if i["cmd_valid_i"]:
            return "PREFETCH"
    if state == "PREFETCH" and i["prefetch_done_i"]:
        return "EXECUTE"
    if state == "EXECUTE":
        if i["error_i"]:
            return "ERROR"
        if i["exec_done_i"]:
            return "WRITEBACK"
    if (state == "WRITEBACK" and i["writeback_done_i"] or
            state == "FLUSH" and i["flush_done_i"]):
        return "WAIT_CMD" if i["cmd_pending_i"] else "IDLE"
    if state == "ERROR":
        if i["fatal_error_i"]:
            return "SHUTDOWN"
        if i["clear_error_i"]:
            return "IDLE"
    if state == "SHUTDOWN" and i["restart_i"]:
        return "RESET"
    return state
