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
    args = parser.parse_args()
    with sqlite3.connect(f"file:{args.database}?mode=ro", uri=True) as db:
        kernels = list(db.execute("""
            SELECT kernel.start, kernel.end, name.value
            FROM CUPTI_ACTIVITY_KIND_KERNEL AS kernel
            JOIN StringIds AS name ON name.id = kernel.shortName
            ORDER BY kernel.start
        """))

    launches = args.steps + 2
    if not kernels or len(kernels) % launches:
        raise ValueError(f"expected groups of {launches} kernels, found {len(kernels)} total")
    output = csv.writer(sys.stdout, lineterminator="\n")
    output.writerow(["phase", "iteration", "kernel", "count", "active_ns", "span_ns"])
    for offset in range(0, len(kernels), launches):
        group = kernels[offset:offset + launches]
        counts = defaultdict(list)
        for start, end, name in group:
            counts[name].append(end - start)
        if ("build_stocks" not in group[0][2] or "terminal" not in group[1][2]
                or any("rollback" not in name for _, _, name in group[2:])):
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
