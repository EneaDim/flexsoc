"""Publish authored numerical artifacts and optional engineering figures."""
import json
import os
from pathlib import Path

import numpy as np


def plot(title, x, x_label, y_label, *series, kind="line", scale="linear", limits=(), equal_axes=False):
    """Describe a physical plot explicitly, rather than guessing CSV columns."""
    return {"title": title, "x": x, "x_label": x_label, "y_label": y_label,
            "series": [{"column": column, "label": label} for column, label in series],
            "kind": kind, "scale": scale, "limits": list(limits), "equal_axes": equal_axes}


def save(name, metrics, columns, *, case, plots, configuration=None):
    """Record full numerical vectors and authored metadata, then render optional SVGs."""
    root = os.environ.get("FLEXSOC_MODEL_ARTIFACTS")
    if not root:
        return
    folder = Path(root) / name
    folder.mkdir(parents=True, exist_ok=True)
    keys = list(columns)
    values = np.column_stack([columns[key] for key in keys])
    if not np.all(np.isfinite(values)):
        raise ValueError("Non-finite engineering vectors")
    np.savetxt(folder / "vectors.csv", values, delimiter=",", header=",".join(keys),
               comments="", fmt="%.17g")
    (folder / "metrics.json").write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
    # The numerical test remains independent of optional plotting dependencies.
    # Missing matplotlib is explicit in the metadata; CSV and browser plots remain usable.
    try:
        import matplotlib
    except ModuleNotFoundError as exc:
        if exc.name != "matplotlib":
            raise
        static_status = "NOT_GENERATED: matplotlib is not installed"
    else:
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        palette = ("#1675b7", "#e17c19", "#239366", "#8c62b5", "#65748a", "#b44b68")
        for index, definition in enumerate(plots):
            fig, ax = plt.subplots(figsize=(9, 4.8), layout="constrained")
            try:
                x = np.asarray(columns[definition["x"]])
                for i, series in enumerate(definition["series"]):
                    y = np.asarray(columns[series["column"]])
                    color = palette[i % len(palette)]
                    if definition["kind"] == "scatter":
                        ax.scatter(x, y, s=6, alpha=.35, label=series["label"], color=color)
                    else:
                        ax.plot(x, y, lw=1.1, label=series["label"], color=color)
                for limit in definition["limits"]:
                    ax.axhline(limit["value"], color="#239366", ls="--", label=limit["label"])
                ax.set(title=definition["title"], xlabel=definition["x_label"],
                       ylabel=definition["y_label"], yscale=definition["scale"])
                if definition["equal_axes"]:
                    ax.set_aspect("equal", adjustable="datalim")
                ax.grid(True, alpha=.2)
                ax.legend(loc="best", fontsize=8, ncol=2)
                filename = f"plot-{index+1:02d}.svg"
                fig.savefig(folder / filename, metadata={"Date": None})
                definition["image"] = filename
            finally:
                plt.close(fig)
        static_status = "GENERATED"
    payload = {"schema": 1, "case": case, "configuration": configuration or {},
               "rows": len(values), "static_status": static_status, "plots": plots}
    (folder / "plots.json").write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
