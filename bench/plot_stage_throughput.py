"""Plot the six measured batch sizes from the single-GPU explicit-method study."""
import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import StrMethodFormatter


SERIES = (
    ("cpu-rolling", "CPU rolling", "#33465d", "o"),
    ("gpu-rolling", "GPU rolling", "#a14717", "s"),
    ("gpu-values256", "GPU values256", "#006b5e", "D"),
)
BATCHES = (1, 4, 8, 16, 256, 1024)


def plot(source, output):
    with source.open(encoding="utf-8", newline="") as stream:
        observations = defaultdict(list)
        for row in csv.DictReader(stream):
            if row["steps"] == "1024" and row["stage"] in {"coarse", "refine", "target"}:
                observations[row["method"], int(row["batch"])].append(row)

    fig, ax = plt.subplots(figsize=(8.8, 4.9))
    fig.subplots_adjust(left=.11, right=.88, bottom=.22, top=.80)
    for method, label, color, marker in SERIES:
        rates = []
        for batch in BATCHES:
            rows = observations[method, batch]
            processes, repetitions = (9, 11) if batch == 1024 else (2, 3)
            counts = Counter(row["run_id"] for row in rows)
            if len(counts) != processes or set(counts.values()) != {repetitions}:
                raise ValueError(f"incomplete reference sample for {method}, batch={batch}")
            if any(row["actual_method"] != method or int(row["fallback"]) for row in rows):
                raise ValueError(f"unexpected execution path for {method}, batch={batch}")
            rates.append(1000 * batch / median(float(row["e2e_ms"]) for row in rows))
        ax.plot(BATCHES, rates, label=label, color=color, marker=marker, linewidth=2, markersize=5)
        ax.annotate(f"{rates[-1]:,.0f}", (BATCHES[-1], rates[-1]),
                    xytext=(9, 0), textcoords="offset points", va="center", color=color)

    ax.set(xscale="log", yscale="log", xlim=(.8, 1700), ylim=(60, 43000),
           xlabel="Contracts per batch (log scale)", ylabel="Contracts per second (log scale)")
    ax.set_xticks(BATCHES, [str(b) for b in BATCHES])
    ax.set_yticks((100, 300, 1000, 3000, 10000, 30000))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.minorticks_off()
    ax.grid(axis="y", alpha=.24)
    ax.spines[["right", "top"]].set_visible(False)
    ax.legend(loc="lower right", frameon=False)
    fig.suptitle("Measured throughput at 1,024 CRR steps", x=.11, y=.97,
                 ha="left", fontsize=16, fontweight="bold")
    fig.text(.11, .865, "RTX 5060 Laptop GPU  /  Ryzen 9 8940HX, single CPU thread")
    fig.text(.11, .045, "Batch / median end-to-end seconds.  "
             "Batches 1–256 use 2 processes × 3 samples. Batch 1,024 uses 9 × 11.", fontsize=9)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plot(args.samples, args.output)
