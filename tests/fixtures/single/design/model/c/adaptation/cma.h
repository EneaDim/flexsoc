#ifndef DEMO_CMA_H
#define DEMO_CMA_H
#include "demo_model.h"
int64_t cma_error(int16_t result);
int64_t cma_gradient(int64_t error, int32_t sample);
#endif
