#include "cma.h"
#include "fixed.h"

int64_t cma_error(int16_t result) {
    int64_t y = result;
    return dsp_round(y * ((INT64_C(1) << 28) - y * y), 30);
}

int64_t cma_gradient(int64_t error, int32_t sample) {
    return error * sample;
}
