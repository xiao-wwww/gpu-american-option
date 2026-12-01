"""Summarize sequential CRR launches from an Nsight Systems SQLite export."""

import argparse
import csv
import sqlite3
import sys
from collections import defaultdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("steps", type=int)
    parser.add_argument("warmups", type=int)
    parser.add_argument("--fused-levels", type=int, default=0)
    args = parser.parse_args()
    with sqlite3.connect(f"file:{args.database}?mode=ro", uri=True) as db:
        kernels = list(db.execute("""
            SELECT kernel.start, kernel.end, name.value
            FROM CUPTI_ACTIVITY_KIND_KERNEL AS kernel
            JOIN StringIds AS name ON name.id = kernel.shortName
            ORDER BY kernel.start
        """))

    if not 0 <= args.fused_levels <= args.steps:
        parser.error("invalid number of fused levels")
    expected = ["build_stocks"]
    if args.fused_levels < args.steps:
        expected += ["terminal"] + ["rollback"] * (args.steps - args.fused_levels)
    if args.fused_levels:
        expected.append("fused_rollback")
    launches = len(expected)
    if not kernels or len(kernels) % launches:
        raise ValueError(f"expected groups of {launches} kernels, found {len(kernels)} total")
    output = csv.writer(sys.stdout, lineterminator="\n")
    output.writerow(["phase", "iteration", "kernel", "count", "active_ns", "span_ns"])
    for offset in range(0, len(kernels), launches):
        group = kernels[offset:offset + launches]
        counts = defaultdict(list)
        for start, end, name in group:
            counts[name].append(end - start)
        if any(symbol not in kernel[2] for symbol, kernel in zip(expected, group)):
            raise ValueError("unexpected kernel sequence")
        run = offset // launches
        phase = "warmup" if run < args.warmups else "measured"
        index = (run if run < args.warmups else run - args.warmups) + 1
        for name, durations in counts.items():
            output.writerow([phase, index, name, len(durations), sum(durations), ""])
        total = sum(end - start for start, end, _ in group)
        span = group[-1][1] - group[0][0]
        output.writerow([phase, index, "all", len(group), total, span])


if __name__ == "__main__":
    main()
