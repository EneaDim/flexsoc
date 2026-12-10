#include "fir.h"
#include "fixed.h"

int16_t fir_sample(DemoModel *model, int16_t sample) {
    int64_t acc = 0;
    for (unsigned k = DEMO_TAPS - 1; k > 0; --k) {
        model->delay[k] = model->delay[k - 1];
    }
    model->delay[0] = sample;
    for (unsigned k = 0; k < DEMO_TAPS; ++k) {
        acc += (int64_t)model->taps[k] * model->delay[k];
    }
    int64_t raw = dsp_round(acc, 16);
    int64_t result = dsp_sat(raw, 16);
    model->clips += (raw != result);
    return (int16_t)result;
}
