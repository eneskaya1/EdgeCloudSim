#!/usr/bin/env python3
"""Plot the final deadline_app results.

Reads the CSV written by summarize.py (mean and 95% CI over iterations) and
writes the figures used in the report and the slides as PNG and PDF.

Usage:
    python scripts/deadline_app/python/plot_results.py \
        [--csv scripts/deadline_app/results/final_summary.csv] \
        [--out scripts/deadline_app/results/figures]
"""

import argparse
import csv
import os
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "results"))

# Chart ink (light surface)
SURFACE = "#ffffff"
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"

# Fixed colour per policy (categorical palette, fixed order; the colour follows
# the policy in every figure). Markers are a second identity channel.
STYLE = {
    "ECT":               dict(color="#257de0", marker="o", label="ECT (proposed)"),
    "NETWORK_BASED":     dict(color="#f47230", marker="s", label="NETWORK_BASED"),
    "RANDOM":            dict(color="#00b894", marker="^", label="RANDOM"),
    "UTILIZATION_BASED": dict(color="#f2a600", marker="D", label="UTILIZATION_BASED"),
    "ECT_NO_FB":         dict(color="#6a4ce2", marker="v", label="ECT_NO_FB (no feedback)"),
    "ECT_BASIC":         dict(color="#ee7fac", marker="P", label="ECT_BASIC (no feedback, no adm. control)"),
    "ECT_AVG":           dict(color="#008a17", marker="X", label="ECT_AVG (average task profile)"),
}
MAIN = ["ECT", "NETWORK_BASED", "RANDOM", "UTILIZATION_BASED"]
ABLATION = ["ECT", "ECT_NO_FB", "ECT_BASIC", "ECT_AVG"]
APPS = [("AUGMENTED_REALITY", "Augmented reality (deadline 2.5 s)"),
        ("HEALTH_APP", "Health (deadline 1.0 s)"),
        ("INFOTAINMENT_APP", "Infotainment (deadline 3.0 s)")]
# Tiers are ordered by distance, so they use one ordinal (blue) ramp
TIERS = [("local_pct", "Local edge (WLAN)", "#84b9f3", INK),
         ("remote_pct", "Remote edge (WLAN + MAN)", "#257de0", "#ffffff"),
         ("cloud_pct", "Cloud (WAN)", "#0f4a96", "#ffffff")]


def load(path):
    """Return {(policy, app): {devices: row}} with float values."""
    data = defaultdict(dict)
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["tag"] != "default":
                continue
            vals = {k: float(v) for k, v in row.items() if k not in ("tag", "policy", "app")}
            data[(row["policy"], row["app"])][int(row["devices"])] = vals
    return data


def style_axes(ax, xlabel=None, ylabel=None):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=INK_2, length=0, labelsize=9)
    if xlabel:
        ax.set_xlabel(xlabel, color=INK_2, fontsize=9)
    if ylabel:
        ax.set_ylabel(ylabel, color=INK_2, fontsize=9)


def end_labels(ax, items, min_gap, fmt):
    """Value labels at the right end of each line; spread apart with a leader if needed."""
    items = sorted(items, key=lambda t: t[1])
    x0, x1 = ax.get_xlim()
    dx = (x1 - x0) * 0.035
    placed = []
    for x, y, _ in items:
        ly = y if not placed or y - placed[-1] >= min_gap else placed[-1] + min_gap
        placed.append(ly)
        leader = dict(arrowstyle="-", color=AXIS, lw=0.8, shrinkA=0, shrinkB=5) if abs(ly - y) > 1e-9 else None
        ax.annotate(fmt.format(y), xy=(x, y), xytext=(x + dx, ly), textcoords="data",
                    va="center", ha="left", fontsize=8.5, color=INK, annotation_clip=False,
                    arrowprops=leader)


def line_chart(ax, data, policies, app, metric, ci=True):
    last = []
    for p in policies:
        series = data.get((p, app))
        if not series:
            continue
        xs = sorted(series)
        ys = [series[x][metric + "_mean"] for x in xs]
        st = STYLE[p]
        if ci:
            err = [series[x][metric + "_ci95"] for x in xs]
            ax.fill_between(xs, [y - e for y, e in zip(ys, err)], [y + e for y, e in zip(ys, err)],
                            color=st["color"], alpha=0.12, linewidth=0)
        ax.plot(xs, ys, color=st["color"], linewidth=1.8, solid_capstyle="round",
                solid_joinstyle="round", marker=st["marker"], markersize=6,
                markeredgecolor=SURFACE, markeredgewidth=1.2, label=st["label"], zorder=3)
        last.append((xs[-1], ys[-1], st["color"]))
    return last


def legend(fig_or_ax, ncol, **kw):
    lg = fig_or_ax.legend(frameon=False, fontsize=8.5, ncol=ncol, labelcolor=INK,
                          handlelength=2.2, columnspacing=1.6, **kw)
    return lg


def title(ax, text, sub=None):
    ax.set_title(text, loc="left", fontsize=11, color=INK, fontweight="bold", pad=24 if sub else 8)
    if sub:
        ax.text(0, 1.02, sub, transform=ax.transAxes, fontsize=8.5, color=INK_2, va="bottom")


def save(fig, out, name):
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(out, f"{name}.{ext}"), dpi=200, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {name}.png/.pdf")


def fig_metric(data, out, name, metric, ylabel, heading, sub, policies, ylim=None, fmt="{:.1f}",
               min_gap=None):
    fig, ax = plt.subplots(figsize=(7.2, 4.2), facecolor=SURFACE)
    last = line_chart(ax, data, policies, "ALL_APPS", metric)
    style_axes(ax, "Number of mobile devices", ylabel)
    if ylim:
        ax.set_ylim(*ylim)
    lo, hi = ax.get_ylim()
    end_labels(ax, last, min_gap if min_gap is not None else (hi - lo) * 0.05, fmt)
    xs = sorted({x for p in policies for x in data.get((p, "ALL_APPS"), {})})
    ax.set_xticks(xs)
    title(ax, heading, sub)
    legend(ax, 2, loc="upper center", bbox_to_anchor=(0.5, -0.16))
    save(fig, out, name)


def fig_per_app(data, out):
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.9), sharey=True, facecolor=SURFACE)
    for ax, (app, label) in zip(axes, APPS):
        last = line_chart(ax, data, MAIN, app, "on_time_pct")
        style_axes(ax, "Number of mobile devices", "On-time tasks (%)" if ax is axes[0] else None)
        ax.set_ylim(0, 100)
        end_labels(ax, last, 6, "{:.0f}")
        ax.set_xticks([200, 800, 1400, 2000])
        ax.set_title(label, loc="left", fontsize=9.5, color=INK, fontweight="bold")
    fig.suptitle("On-time rate per application", x=0.06, ha="left", fontsize=11, color=INK,
                 fontweight="bold")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=8.5, ncol=4, labelcolor=INK,
               loc="lower center", bbox_to_anchor=(0.5, -0.06))
    fig.tight_layout(rect=(0, 0.04, 1, 0.97), w_pad=3)
    save(fig, out, "fig4_on_time_per_app")


def fig_tiers(data, out, devices=(800, 2000)):
    policies = MAIN
    fig, axes = plt.subplots(len(devices), 1, figsize=(7.2, 1.0 + 1.25 * len(devices) * len(policies) / 4 * 1.6),
                             facecolor=SURFACE)
    for ax, dev in zip(axes, devices):
        ys = list(range(len(policies)))[::-1]
        for y, p in zip(ys, policies):
            row = data[(p, "ALL_APPS")][dev]
            left = 0
            for key, _, color, txt in TIERS:
                w = row[key + "_mean"]
                if w <= 0:
                    continue
                ax.barh(y, w, left=left, height=0.62, color=color, edgecolor=SURFACE, linewidth=1.5)
                if w >= 9:
                    ax.text(left + 1.2, y, f"{w:.0f}%", va="center", ha="left", fontsize=8, color=txt)
                left += w
        ax.set_yticks(ys)
        ax.set_yticklabels([STYLE[p]["label"] for p in policies], fontsize=8.5, color=INK)
        ax.set_xlim(0, 100)
        style_axes(ax)
        ax.grid(False)
        ax.spines["bottom"].set_visible(False)
        ax.set_xticks([])
        ax.set_title(f"{dev} devices", loc="left", fontsize=9.5, color=INK, fontweight="bold")
    fig.suptitle("Where the offloaded tasks are executed", x=0.02, ha="left", fontsize=11, color=INK,
                 fontweight="bold")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for _, _, c, _ in TIERS]
    fig.legend(handles, [lbl for _, lbl, _, _ in TIERS], frameon=False, fontsize=8.5, ncol=3,
               labelcolor=INK, loc="lower center", bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=(0, 0.05, 1, 0.96), h_pad=1.5)
    save(fig, out, "fig5_tier_distribution")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", default=os.path.join(RESULTS_DIR, "final_summary.csv"))
    p.add_argument("--out", default=os.path.join(RESULTS_DIR, "figures"))
    args = p.parse_args()
    os.makedirs(args.out, exist_ok=True)
    plt.rcParams["font.family"] = "DejaVu Sans"
    data = load(args.csv)

    fig_metric(data, args.out, "fig1_on_time", "on_time_pct", "On-time tasks (%)",
               "Tasks completed within their deadline",
               "All applications; mean of 10 iterations, band = 95% CI",
               MAIN, ylim=(0, 100), fmt="{:.1f}%")
    fig_metric(data, args.out, "fig2_service_time", "avg_service_time_s", "Average service time (s)",
               "Average service time of completed tasks",
               "Upload + execution + download; mean of 10 iterations, band = 95% CI",
               MAIN, ylim=(0, None), fmt="{:.2f} s")
    fig_metric(data, args.out, "fig3_failed", "failed_pct", "Failed tasks (%)",
               "Tasks that were not completed",
               "Rejected, failed in the network, or dropped by ECT's admission control",
               MAIN, ylim=(0, None), fmt="{:.1f}%")
    fig_per_app(data, args.out)
    fig_tiers(data, args.out)
    fig_metric(data, args.out, "fig6_ablation_on_time", "on_time_pct", "On-time tasks (%)",
               "Ablation: contribution of each part of ECT",
               "All applications; mean of 10 iterations, band = 95% CI",
               ABLATION, ylim=(0, 100), fmt="{:.1f}%")
    fig_metric(data, args.out, "fig7_ablation_estimation_error", "est_mean_abs_error_s",
               "Mean absolute estimation error (s)",
               "Accuracy of the completion-time estimate",
               "|actual - estimated service time| of completed tasks",
               ABLATION, ylim=(0, None), fmt="{:.2f} s")


if __name__ == "__main__":
    main()
