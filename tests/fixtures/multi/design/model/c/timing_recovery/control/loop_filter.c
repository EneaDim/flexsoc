#include "loop_filter.h"
#include "fixed.h"

static int64_t clamp(int64_t value, int64_t limit) {
    return value < -limit ? -limit : value > limit ? limit : value;
}

int64_t loop_step(int64_t error, int64_t *integral, bool enable) {
    if (!enable) {
        return 0;
    }
    *integral = clamp(*integral + dsp_round(error, 19), 41943);
    return clamp(*integral + dsp_round(error, 12), 209715);
}
