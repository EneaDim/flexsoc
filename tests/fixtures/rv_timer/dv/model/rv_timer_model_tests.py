"""Known-answer RV timer model checks sharing real RTL scenario settings."""
import pytest
from rv_timer_model import RvTimerModel
from scenarios import cases as scenarios


@pytest.mark.parametrize("case_id", scenarios.MODEL_CASES)
def test_model_case(case_id):
    if case_id == "timer":
        cfg = scenarios.TIMER
        timer = RvTimerModel(active=cfg.active, prescaler=cfg.prescaler,
                             step=cfg.step, mtime=cfg.mtime,
                             compare=cfg.compare, irq_enable=cfg.irq_enable)
        assert timer.cycle() == {"tick": 1, "mtime": 1, "irq_state": 1, "irq": 1}
        timer.write_compare(0xFFFFFFFF)
        assert timer.irq_state is False
        assert timer.cycle()["irq"] == 0
    elif case_id == "reconfig":
        before, after = scenarios.RECONFIG_BEFORE, scenarios.RECONFIG_AFTER
        timer = RvTimerModel(active=before.active, prescaler=before.prescaler,
                             step=before.step, mtime=before.mtime,
                             compare=before.compare, irq_enable=before.irq_enable)
        assert timer.cycle()["mtime"] == before.mtime
        timer.prescaler, timer.step = after.prescaler, after.step
        timer.mtime, timer.compare = after.mtime, after.compare
        assert timer.cycle()["mtime"] == after.mtime
        assert timer.irq_state is False
    else:
        raise AssertionError(case_id)


def test_counting():
    timer = RvTimerModel(active=True, prescaler=3, step=5, mtime=0xfffffffe)
    assert [timer.cycle()["mtime"] for _ in range(4)] == [0xfffffffe] * 3 + [3]
    timer.active = False
    assert timer.cycle()["mtime"] == 3 and timer.tick_count == 0


def test_capture():
    timer = RvTimerModel(gpio_select=0)
    assert timer.cycle(1)["mtime"] == 0
    assert timer.cycle(0)["mtime"] == 1
    assert timer.cycle(1)["mtime"] == 2
    assert timer.cycle(0)["mtime"] == 2
