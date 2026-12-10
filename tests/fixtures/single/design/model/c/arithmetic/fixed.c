#include "fixed.h"
/* Symmetric round-to-nearest, ties-to-even without implementation-defined signed shifts. */
int64_t dsp_round(int64_t value, unsigned shift) {
    if (!shift) return value;
    int64_t divisor = INT64_C(1) << shift;
    int64_t q = value / divisor, r = value % divisor;
    if (r < 0) { --q; r += divisor; }
    if (r > divisor/2 || (r == divisor/2 && q % 2 != 0)) ++q;
    return q;
}
int64_t dsp_sat(int64_t value, unsigned width) {
    int64_t limit = INT64_C(1) << (width-1);
    return value < -limit ? -limit : value >= limit ? limit-1 : value;
}
