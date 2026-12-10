#ifndef DSP_FIXED_H
#define DSP_FIXED_H
#include <stdint.h>
/* All callers constrain products to signed 64-bit range. No signed left shift. */
int64_t dsp_round(int64_t value, unsigned shift);
int64_t dsp_sat(int64_t value, unsigned width);
#endif
