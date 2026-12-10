#include "demo_model.h"
#include "interpolator.h"
#include "gardner.h"
#include "loop_filter.h"
#include "nco.h"
#include <string.h>
#define UNIT (INT64_C(1) << 20)

/* Start a new accepted-sample time axis. */
void demo_reset(DemoModel *model, bool enable, int64_t phase) {
    memset(model, 0, sizeof(*model));
    model->index = -1;
    model->next_symbol = phase;
    model->enable = enable;
}

/* Accept one complex sample and interpolate at most one scheduled point. */
bool demo_compute(DemoModel *model, DemoIQ sample, DemoIQ *output) {
    ++model->index;
    if (!model->have_left) {
        model->left = sample;
        model->have_left = true;
        return false;
    }
    int64_t base = (model->index - 1) * UNIT;
    int64_t upper = model->index * UNIT;
    int64_t target = model->have_midpoint_schedule ? model->next_midpoint : model->next_symbol;
    bool valid = false;
    if (base <= target && target < upper) {
        DemoIQ value = interpolate(model->left, sample, target - base);
        if (model->have_midpoint_schedule) {
            model->midpoint = value;
            model->have_midpoint_schedule = false;
        } else {
            model->error = model->have_previous
                ? gardner_error(model->previous, value, model->midpoint) : 0;
            int64_t correction = loop_step(model->error, &model->integral, model->enable);
            model->previous = value;
            model->have_previous = true;
            model->position = target;
            ++model->symbols;
            next_positions(target, correction, &model->next_symbol, &model->next_midpoint);
            model->have_midpoint_schedule = true;
            *output = value;
            valid = true;
        }
    }
    model->left = sample;
    return valid;
}
