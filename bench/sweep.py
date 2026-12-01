"""Run one executable at a time, retain raw rows, and summarize per-method latency."""
import argparse
import csv
import io
import math
import pathlib
import statistics
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--warmups", type=int, default=2)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    exe = args.exe.resolve()
    summary = []
    methods = ["cpu-full", "cpu-rolling"]
    if args.gpu:
        methods.extend(["gpu-full", "gpu-rolling"])
    with (args.output / "commands.txt").open("w", encoding="utf-8") as log, (
        args.output / "samples.csv"
    ).open("w", newline="", encoding="utf-8") as raw:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        print("Code commit", commit, file=log)
        writer = None
        for steps, batch in [(256, 1), (256, 64), (1024, 64), (1024, 1024)]:
            for method in methods:
                # At the throughput target the full GPU tree alone needs over 4 GiB.
                if method == "gpu-full" and (steps, batch) == (1024, 1024):
                    continue
                command = [str(exe), method, str(steps), str(batch),
                           str(args.warmups), str(args.repeats)]
                print("$", exe.name, *command[1:], file=log, flush=True)
                process = subprocess.run(command, capture_output=True, text=True)
                print("exit", process.returncode, process.stderr.strip(), file=log, flush=True)
                reader = csv.DictReader(io.StringIO(process.stdout))
                rows = list(reader)
                if rows:
                    if writer is None:
                        writer = csv.DictWriter(raw, reader.fieldnames)
                        writer.writeheader()
                    writer.writerows(rows)
                    raw.flush()
                process.check_returncode()
                if len(rows) != args.repeats:
                    raise RuntimeError("incomplete samples")
                times = sorted(float(row["e2e_ms"]) for row in rows)
                median = statistics.median(times)
                p95 = times[math.ceil(len(times)*0.95)-1]
                summary.append([method, steps, batch, len(rows), median, p95,
                                1000*batch/median, max(float(r["max_abs_error"]) for r in rows)])
                print(method, steps, batch, f"{median:.3f} ms", flush=True)
    with (args.output / "summary.csv").open("w", newline="", encoding="utf-8") as out:
        table = csv.writer(out)
        table.writerow(["method", "steps", "batch", "samples", "median_ms",
                        "p95_nearest_rank_ms", "options_per_s_at_median", "max_abs_error"])
        table.writerows(summary)


if __name__ == "__main__":
    main()
