#ifndef DEMO_LOOP_FILTER_H
#define DEMO_LOOP_FILTER_H
#include "demo_model.h"
int64_t loop_step(int64_t error, int64_t *integral, bool enable);
#endif
