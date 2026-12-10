#include "coefficient_update.h"
#include "fixed.h"

int32_t update_coefficient(int32_t tap, int64_t gradient, uint32_t *clips) {
    int64_t raw = tap + dsp_round(gradient, 17);
    int32_t result = (int32_t)dsp_sat(raw, 18);
    *clips += (raw != result);
    return result;
}
