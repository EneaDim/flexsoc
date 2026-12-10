#ifndef DEMO_MODEL_H
#define DEMO_MODEL_H
#include <stdint.h>
#include <stdbool.h>
typedef struct {int16_t i,q;} DemoIQ;
typedef struct {
    int64_t index,next_symbol,next_midpoint,position,integral,error;
    DemoIQ left,previous,midpoint;
    bool have_left,have_previous,have_midpoint_schedule,enable;
    uint32_t symbols;
} DemoModel;
void demo_reset(DemoModel *m, bool enable, int64_t phase);
bool demo_compute(DemoModel *m, DemoIQ sample, DemoIQ *output);
#endif
