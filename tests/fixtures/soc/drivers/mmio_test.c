/* Test the actual selected package's register-access API on host memory.
 * Device behavior, including W1C, is tested separately by the RTL E2E.
 */
#include <assert.h>
#include <stdint.h>
#include "gpio_regs.h"
#include "rv_timer_regs.h"
#include "uart_regs.h"
#include GPIO_DRIVER_HEADER
#include RV_TIMER_DRIVER_HEADER
#include UART_DRIVER_HEADER

int main(void)
{
    uint32_t gpio_bank[4] = {0};
    uint32_t second_gpio_bank[4] = {0};
    uint32_t timer_bank[8] = {0};
    uint32_t uart_bank[8] = {0};
    gpio_device_t gpio, second_gpio;
    rv_timer_device_t timer;
    uart_device_t uart;
    gpio_bank[GPIO_DIRECT_REG_OFFSET / 4] = 0xa5u;
    gpio_init(&gpio, (uintptr_t)gpio_bank);
    gpio_init(&second_gpio, (uintptr_t)second_gpio_bank);
    rv_timer_init(&timer, (uintptr_t)timer_bank);
    uart_init(&uart, (uintptr_t)uart_bank);
    assert(gpio_bank[GPIO_DIRECT_REG_OFFSET / 4] == 0xa5u);
    gpio_write32(&gpio, GPIO_DIRECT_REG_OFFSET, 0xf5u);
    gpio_write32(&second_gpio, GPIO_DIRECT_REG_OFFSET, 0xfau);
    assert(gpio_read32(&gpio, GPIO_DIRECT_REG_OFFSET) == 0xf5u);
    assert(gpio_read32(&second_gpio, GPIO_DIRECT_REG_OFFSET) == 0xfau);
    timer_bank[RV_TIMER_CTRL_REG_OFFSET / 4] = 0x55u;
    rv_timer_write32(&timer, RV_TIMER_INTR_STATE0_REG_OFFSET,
                     UINT32_C(1) << RV_TIMER_INTR_STATE0_IS_0_BIT);
    assert(timer_bank[RV_TIMER_INTR_STATE0_REG_OFFSET / 4] == 1u);
    assert(rv_timer_read32(&timer, RV_TIMER_CTRL_REG_OFFSET) == 0x55u);
    uart_bank[UART_FIFO_CTRL_REG_OFFSET / 4] = 0x55u;
    uart_write32(&uart, UART_CTRL_REG_OFFSET, 8192u << UART_CTRL_NCO_OFFSET);
    assert(uart_read32(&uart, UART_CTRL_REG_OFFSET) == (8192u << UART_CTRL_NCO_OFFSET));
    assert(uart_bank[UART_FIFO_CTRL_REG_OFFSET / 4] == 0x55u);
    return 0;
}
