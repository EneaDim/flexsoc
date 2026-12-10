"""Reuse the released UART, GPIO and RV Timer functional models."""

# 1. Independent serial command and expected bus transaction.
SCENARIO = "functional"
GPIO = 0x80000000
COMMAND = [0xA5, 1, 1, 4, 0, 0, 0x80, 0xA3, 0, 0, 0]


# 2. Exercise components directly; no Python model of the fabric.
def verify(model):
    """Check serial framing, GPIO interrupt behavior and timer progression."""
    uart = model.peripheral("uart0")
    gpio = model.peripheral("gpio0")
    timer = model.peripheral("timer0")
    command = uart.HostRequest(GPIO + 4, write=True, data=0xA3, byte_enable=1)
    assert command.encode() == COMMAND
    assert command.bus_outputs() == {"addr_o": GPIO + 4, "we_o": 1,
                                     "wdata_o": 0xA3, "be_o": 1}
    assert uart.HostResponse(0xA3).encode() == [0x5A, 1, 0, 0, 0, 0, 0, 0xA3]
    assert uart.uart_frame(0xA5) == [0, 1, 0, 1, 0, 0, 1, 0, 1, 1]
    assert gpio.interrupt_value(0, 1, gpio.InterruptConfig(rising=1)) == 1
    assert gpio.interrupt_value(1, 0, gpio.InterruptConfig(rising=1)) == 0
    assert gpio.interrupt_value(1, 0, gpio.InterruptConfig(falling=1)) == 1
    filt = gpio.InputFilter()
    assert all(filt.step(1, 1) == 0 for _ in range(15))
    assert filt.step(1, 1) == 1
    counter = timer.RvTimerModel(active=True, irq_enable=True)
    counter.write_compare(10)
    assert counter.run(10)["irq"] == 0
    assert counter.cycle()["irq"] == 1
    counter.reset()
    assert counter.mtime == 0 and not counter.irq_state
