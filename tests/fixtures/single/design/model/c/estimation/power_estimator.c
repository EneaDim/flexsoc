#include "power_estimator.h"
#include "fixed.h"

int64_t estimate_power(int16_t sample, int64_t previous) {
    return previous + dsp_round((int64_t)sample * sample - previous, 4);
}
