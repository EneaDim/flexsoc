#include "demo_model.h"
#include "scenarios.h"
#include <stdio.h>
#include <inttypes.h>

/* Check a half-sample phase with a signed complex ramp and no loop correction. */
static bool check_open_loop(void) {
    DemoModel model;
    DemoIQ output;
    int count = 0;
    demo_reset(&model, false, INT64_C(1) << 19);
    for (int n = 0; n < 19; ++n) {
        DemoIQ sample = {(int16_t)(2 * n), (int16_t)(-4 * n)};
        if (demo_compute(&model, sample, &output)) {
            if (output.i != 1 + 8 * count || output.q != -2 - 16 * count) {
                return false;
            }
            ++count;
        }
    }
    return count == 5;
}

/* Replay immutable vectors, including valid gaps and both loop-state values. */
static bool check_cross_language(void) {
    DemoModel model;
    DemoIQ output;
    demo_reset(&model, true, 0);
    FILE *stream = fopen("known_vectors.csv", "r");
    if (!stream) {
        return false;
    }
    int i, q, valid, expected_i, expected_q;
    int64_t integral, error;
    int count = 0;
    while (fscanf(stream, "%d,%d,%d,%d,%d,%" SCNd64 ",%" SCNd64,
                  &i, &q, &valid, &expected_i, &expected_q, &integral, &error) == 7) {
        bool observed = demo_compute(&model, (DemoIQ){(int16_t)i, (int16_t)q}, &output);
        if (observed != !!valid || (observed && (output.i != expected_i || output.q != expected_q))
                || model.integral != integral || model.error != error) {
            fclose(stream);
            return false;
        }
        ++count;
    }
    fclose(stream);
    return count == 1024;
}

int main(void) {
    /* Preserve the native runner's fail-fast protocol and scenario identities. */
    if (!check_open_loop()) {
        return 1;
    }
    printf("PASS %s\n", SCENARIOS[0]);
    if (!check_cross_language()) {
        return 1;
    }
    printf("PASS %s\n", SCENARIOS[1]);
    return 0;
}
