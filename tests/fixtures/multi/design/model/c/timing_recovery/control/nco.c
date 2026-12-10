#include "nco.h"
#include "fixed.h"

void next_positions(int64_t target, int64_t correction, int64_t *symbol, int64_t *midpoint) {
    *symbol = target + 4 * (INT64_C(1) << 20) + correction;
    *midpoint = (target + *symbol) / 2;
}
