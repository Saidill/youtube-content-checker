"""Render docs/images/model-comparison.png from docs/evaluation/results.json.

Usage (from backend/): python -m scripts.plot_results
"""
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from scripts.common import REPO_ROOT  # noqa: E402

TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
HIGHLIGHT, OTHER = "#257de0", "#9c9c9c"
DEFAULT = "cnn_bilstm_attention"


def main():
    res = json.loads((REPO_ROOT / "docs/evaluation/results.json").read_text())["results"]
    keys = list(res)  # 4 models + ensemble, in registry order
    labels = [res[k]["label"] + (" (default)" if k == DEFAULT else "") for k in keys]
    colors = [HIGHLIGHT if k == DEFAULT else OTHER for k in keys]
    ys = list(range(len(keys)))[::-1]

    panels = [("Accuracy", "accuracy"), ("Macro F1", "f1_macro"), ("ROC-AUC", "roc_auc")]
    fig, axes = plt.subplots(1, 4, figsize=(15, 3.6), sharey=True,
                             gridspec_kw={"width_ratios": [1, 1, 1, 1.1], "wspace": 0.08})
    plt.rcParams["font.family"] = "DejaVu Sans"

    for ax, (title, m) in zip(axes[:3], panels, strict=False):
        vals = [res[k]["test"][m] for k in keys]
        lo, hi = min(vals), max(vals)
        pad = (hi - lo) * 0.6 + 0.002
        ax.set_xlim(lo - pad, hi + pad)
        ax.hlines(ys, lo - pad, vals, color=GRID, linewidth=2, zorder=1)
        ax.scatter(vals, ys, s=90, c=colors, edgecolors="white", linewidths=2, zorder=3)
        for v, y, k in zip(vals, ys, keys, strict=False):
            ax.annotate(f"{v:.4f}", (v, y), xytext=(0, 9), textcoords="offset points", ha="center",
                        fontsize=9, color=TEXT, fontweight="bold" if k == DEFAULT else "normal")
        ax.set_title(title, loc="left", fontsize=11, color=TEXT, fontweight="bold")

    ax = axes[3]
    lat_keys = [k for k in keys if "latency_ms" in res[k]]
    lat = [res[k]["latency_ms"]["p50"] for k in lat_keys]
    lat_y = [ys[keys.index(k)] for k in lat_keys]
    ax.barh(lat_y, lat, height=0.45, color=[colors[keys.index(k)] for k in lat_keys], zorder=2)
    for v, y in zip(lat, lat_y, strict=False):
        ax.annotate(f"{v:.1f} ms", (v, y), xytext=(4, 0), textcoords="offset points", va="center",
                    fontsize=9, color=TEXT)
    ens_y = ys[keys.index("ensemble_mean")]
    ax.annotate("sum of all four", (0, ens_y), xytext=(4, 0), textcoords="offset points",
                va="center", fontsize=9, color=MUTED, style="italic")
    ax.set_xlim(0, max(lat) * 1.45)
    ax.set_title("CPU latency p50 (single video)", loc="left", fontsize=11, color=TEXT, fontweight="bold")

    for a in axes:
        a.tick_params(colors=MUTED, labelsize=9, length=0)
        a.grid(axis="x", color=GRID, linewidth=0.8, zorder=0)
        for s in a.spines.values():
            s.set_visible(False)
    axes[0].set_yticks(ys, labels, fontsize=10, color=TEXT)
    axes[0].set_ylim(-0.6, len(keys) - 0.4)

    fig.suptitle("Test set, n = 6,007 videos · threshold 0.5 · axes zoomed to show differences",
                 x=0.125, ha="left", y=1.02, fontsize=10, color=MUTED)
    out = REPO_ROOT / "docs/images/model-comparison.png"
    fig.savefig(out, dpi=160, bbox_inches="tight", facecolor="white")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
