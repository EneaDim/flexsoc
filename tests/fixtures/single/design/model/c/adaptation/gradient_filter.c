#include "gradient_filter.h"
#include "fixed.h"

int64_t filter_gradient(int64_t previous, int64_t gradient) {
    return previous + dsp_round(gradient - previous, 2);
}
