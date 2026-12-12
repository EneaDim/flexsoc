/* Native fixed-point known-answer tests. Keep each scenario self-contained. */
#include "demo_model.h"
#include "scenarios.h"
#include <stdio.h>
#include <inttypes.h>

static bool check_impulse_response(void) {
    /* Adaptation is frozen so the impulse exposes the signed FIR coefficients. */
    DemoModel model;
    int32_t taps[DEMO_TAPS] = {32768, -16384, 8192};
    const int16_t samples[] = {16384, 0, 0};
    const int16_t expected[] = {8192, -4096, 2048};
    demo_reset(&model, taps, false);

    for (unsigned i = 0; i < sizeof(samples) / sizeof(samples[0]); ++i) {
        if (demo_compute(&model, samples[i]) != expected[i]) {
            fprintf(stderr, "Impulse response mismatch at sample %u\n", i);
            return false;
        }
    }
    return true;
}

static bool check_cross_language(void) {
    /* The immutable CSV is an independent oracle shared with Python and Octave. */
    DemoModel model;
    int32_t initial_taps[DEMO_TAPS] = {65536};
    demo_reset(&model, initial_taps, true);

    FILE *vectors = fopen("known_vectors.csv", "r");
    if (!vectors) {
        perror("known_vectors.csv");
        return false;
    }

    int sample, expected_output, expected_taps[DEMO_TAPS];
    int count = 0;
    bool passed = true;
    /* Preserve model state between rows and compare every intermediate tap. */
    while (fscanf(vectors, "%d,%d,%d,%d,%d,%d,%d,%d,%d,%d",
                  &sample, &expected_output, &expected_taps[0], &expected_taps[1],
                  &expected_taps[2], &expected_taps[3], &expected_taps[4],
                  &expected_taps[5], &expected_taps[6], &expected_taps[7]) == 10) {
        if (demo_compute(&model, (int16_t)sample) != expected_output) {
            fprintf(stderr, "Output mismatch at vector %d\n", count);
            passed = false;
            break;
        }
        for (unsigned k = 0; k < DEMO_TAPS; ++k) {
            if (model.taps[k] != expected_taps[k]) {
                fprintf(stderr, "Tap %u mismatch at vector %d\n", k, count);
                passed = false;
                break;
            }
        }
        if (!passed) {
            break;
        }
        ++count;
    }
    fclose(vectors);
    return passed && count == 1024;
}

int main(void) {
    /* Keep the native runner's scenario IDs and fail-fast result protocol. */
    if (!check_impulse_response()) {
        return 1;
    }
    printf("PASS %s\n", SCENARIOS[0]);
    if (!check_cross_language()) {
        return 1;
    }
    printf("PASS %s\n", SCENARIOS[1]);
    return 0;
}
