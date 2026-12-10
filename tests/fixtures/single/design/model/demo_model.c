#include "demo_model.h"
#include "fir.h"
#include "power_estimator.h"
#include "cma.h"
#include "gradient_filter.h"
#include "coefficient_update.h"
#include <string.h>

/* Restore the programmed coefficient bank and clear all transaction state. */
void demo_reset(DemoModel *model, const int32_t taps[DEMO_TAPS], bool adapt) {
    memset(model, 0, sizeof(*model));
    memcpy(model->taps, taps, sizeof(model->taps));
    model->adapt = adapt;
}

/* Filter using old taps, then update the bank for the next accepted sample. */
int16_t demo_compute(DemoModel *model, int16_t sample) {
    int16_t result = fir_sample(model, sample);
    model->power = estimate_power(sample, model->power);
    ++model->samples;
    if (model->adapt && model->power >= (INT64_C(1) << 20)) {
        int64_t error = cma_error(result);
        for (unsigned k = 0; k < DEMO_TAPS; ++k) {
            int64_t gradient = cma_gradient(error, model->delay[k]);
            model->gradient[k] = filter_gradient(model->gradient[k], gradient);
            model->taps[k] = update_coefficient(model->taps[k], model->gradient[k], &model->clips);
        }
        ++model->updates;
    }
    return result;
}
