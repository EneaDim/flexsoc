#include "gardner.h"
#include "fixed.h"

int64_t gardner_error(DemoIQ previous, DemoIQ current, DemoIQ midpoint) {
    return ((int64_t)previous.i - current.i) * midpoint.i
         + ((int64_t)previous.q - current.q) * midpoint.q;
}
