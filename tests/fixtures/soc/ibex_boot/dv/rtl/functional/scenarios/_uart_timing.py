"""Authored serial timing shared by the real firmware and pin-level peer."""

CLOCK_HZ = 100_000_000
# UART NCO is 16 bits and advances the 16x oversampling clock on carry.
# 8192 gives exactly 128 clocks per bit (781250 baud). The released reset
# value, 1208, selects the slower nominal 115200 baud reference profile.
NCO = 8192
if not 1208 <= NCO <= (1_000_000 * (1 << 20)) // CLOCK_HZ:
    raise ValueError("Ibex serial test requires nominal 115200 to 1000000 baud")
BIT_CYCLES = round((1 << 20) / NCO)
BAUD = CLOCK_HZ * NCO / (1 << 20)
