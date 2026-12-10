# 📊 Engineering numerical plots

Plots answer a specific engineering question. Do not select columns by ordinal
position, derive acceptance from rendered pixels, or infer physical units from a
name. Each authored scenario owns its measurements and the plot definition.

## Data and metadata

Write numeric results under `FLEXSOC_MODEL_ARTIFACTS/<dataset>/` during the
explicit Model Tests producer. Each dataset contains `vectors.csv` (header and
full finite numeric rows), `metrics.json` (measured metrics), and `plots.json`:

```json
{
  "schema": 1,
  "case": "blind_acquisition",
  "rows": 16384,
  "configuration": {"seed": 1, "window_samples": 256},
  "static_status": "GENERATED",
  "plots": [{
    "title": "Equalization convergence",
    "x": "sample",
    "x_label": "Sample index",
    "y_label": "MSE (normalized amplitude squared)",
    "kind": "line",
    "scale": "log",
    "series": [{"column": "mse_after", "label": "Equalized"}],
    "limits": [{"value": 0.0002, "label": "Final-tail MSE reference"}],
    "equal_axes": false,
    "image": "plot-01.svg"
  }]
}
```

This is an illustrative schema, not a result. The actual metadata refers to
columns that were recorded. `kind` is `line` or `scatter`; `scale` is the y-axis
scale (`linear` or `log`). `equal_axes` requests equal physical axis scaling
(e.g. I/Q constellation, not a time-versus-amplitude eye diagram). `image` is
optional and must refer to an actual recorded SVG in the same folder. Threshold
lines are references: define separately whether they apply to each point, a
window, a tail statistic, or the complete dataset. Keep characterization
separate from acceptance. Every acceptance assertion uses full numerical data,
not the report preview.

## Presentation

- Use meaningful titles, quantity names and physical units on both axes.
- Identify measured, reference, floating-point and fixed-point series in the
  legend. Use a consistent blue/orange/green/purple palette and legible grid.
- Use dB for spectral magnitude; document the finite display floor. Exclude
  undefined phase or group delay at spectral nulls rather than inventing values.
- For convergence, state the averaging window, seed, channel, initial state and
  acceptance interval. Log plots omit nonpositive values rather than changing them.
- For fixed-point values, state whether the CSV holds integer codes or already
  scaled values. Q15 code / 32768 and Q16 code / 65536 are different contracts.
- Keep I/Q axes equally scaled. Distinguish eye samples from reconstructed
  continuous-time traces; retain the phase reference used for folding.
- Preserve full original CSV. Report previews may be bounded; do not silently
  downsample or interpolate the numerical oracle.

The Single and Multi fixture utilities generate SVGs with Matplotlib when it is
available. They still record full numerical data and plot metadata when it is
absent; `static_status` says so explicitly. The browser does not need Matplotlib.
The optional pin is in each DSP's `design/model/requirements.txt`. For example:

```bash
uv pip install --python .venv/bin/python -r tests/fixtures/single/design/model/requirements.txt
```

Or use the documented explicit uv runtime overlay for the model tests. FlexSoC
never installs plot dependencies implicitly and the global lockfile is unchanged.

## Reference walkthroughs

Single: inspect impulse response, magnitude, phase and group delay; trailing MSE,
coefficient/gradient histories, input power, CMA error, input/output waveform,
channel versus cascade response, fixed-minus-floating deviation, and the step
shift sweep. The sweep is characterization, not a convergence guarantee.

Multi: inspect the Gardner S-curve, residual timing error, applied versus
estimated frequency correction, recovered I/Q constellation, TED error,
fixed-minus-floating position and representative phase-folded ADC eye samples.
The latter uses known stimulus timing, not a measured RTL clock. All these
plots describe Model Tests; RTL internal state must come from actual RTL traces.
