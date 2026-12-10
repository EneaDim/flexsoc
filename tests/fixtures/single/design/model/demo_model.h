#ifndef DEMO_MODEL_H
#define DEMO_MODEL_H
#include <stdint.h>
#include <stdbool.h>
#define DEMO_TAPS 8
/* Fixed-point default contract: samples Q15, taps Q16, gradient and power Q30. */
typedef struct {
    int32_t taps[DEMO_TAPS];
    int32_t delay[DEMO_TAPS];
    int64_t gradient[DEMO_TAPS], power;
    bool adapt;
    uint32_t samples, updates, clips;
} DemoModel;
void demo_reset(DemoModel *model, const int32_t taps[DEMO_TAPS], bool adapt);
int16_t demo_compute(DemoModel *model, int16_t sample);
#endif
