#include "interpolator.h"
#include "fixed.h"

DemoIQ interpolate(DemoIQ left, DemoIQ right, int64_t fraction) {
    DemoIQ result = {
        (int16_t)dsp_sat(left.i + dsp_round(((int64_t)right.i - left.i) * fraction, 20), 16),
        (int16_t)dsp_sat(left.q + dsp_round(((int64_t)right.q - left.q) * fraction, 20), 16)
    };
    return result;
}
