"""Interleave CPU, original GPU rolling and fused CRR benchmarks on one device."""

import argparse
import csv
import hashlib
import io
import math
import pathlib
import shlex
import shutil
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone


BASE = "gpu-rolling"
CANDIDATES = ("gpu-tail128", "gpu-tail256", "gpu-values128", "gpu-values256",
              "gpu-stocks128", "gpu-stocks256")
TARGET = (1024, 1024)
EXPANSION = ((1024, 1), (1024, 64), TARGET, (256, 64), (2048, 256))
RESOURCE_FIELDS = ("workspace_bytes", "device_allocated_bytes", "fused_levels",
                   "threads_per_block", "active_blocks_per_sm", "shared_bytes",
                   "shared_limit_bytes", "fallback")
SENSORS = ["temperature.gpu", "clocks.current.sm", "clocks.current.memory",
           "pstate", "power.draw", "power.limit"]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def schedule(candidates, round_no, control=BASE, include_cpu=True):
    """Keep each candidate next to its own control, reversing order across rounds."""
    pairs = []
    start = (round_no - 1) % len(candidates)
    for j in range(len(candidates)):
        idx = (start + j) % len(candidates)
        candidate = candidates[idx]
        methods = [control, candidate]
        if (round_no + idx) % 2 == 0:
            methods.reverse()
        pairs.extend((candidate, method) for method in methods)
    cpu = [("cpu-reference", "cpu-rolling")] if include_cpu else []
    return cpu + pairs if round_no % 2 else pairs + cpu


def probe(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, errors="replace",
                                timeout=12)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    return (result.stdout.strip() or result.stderr.strip() or f"exit {result.returncode}")


def record_context(log, args):
    def record(label, value):
        value = str(value).replace(str(pathlib.Path.cwd()) + "/", "./")
        print(label, value, file=log, flush=True)
    record("UTC start", now())
    record("Command", shlex.join(sys.argv))
    record("Source commit", probe(["git", "rev-parse", "HEAD"]))
    record("Binary SHA256", hashlib.sha256(args.exe.read_bytes()).hexdigest())
    cache = args.cache or args.exe.resolve().parent / "CMakeCache.txt"
    if cache.is_file():
        keys = ("CMAKE_BUILD_TYPE", "CMAKE_CUDA_ARCHITECTURES", "CMAKE_CXX_FLAGS",
                "CMAKE_CUDA_FLAGS", "CMAKE_CUDA_FLAGS_RELEASE", "CMAKE_CXX_FLAGS_RELEASE")
        for line in cache.read_text().splitlines():
            if line.partition(":")[0] in keys:
                record("CMake", line)
        for flags in sorted((cache.parent / "CMakeFiles").glob("*.dir/flags.make")):
            for line in flags.read_text().splitlines():
                if line.startswith(("CUDA_FLAGS =", "CXX_FLAGS =")):
                    record(flags.parent.name, line)
    else:
        record("CMake cache", "unavailable (supply --cache for copied binaries)")
    record("Kernel", probe(["uname", "-sr"]))
    record("GPU", probe(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                         "--format=csv,noheader"]))
    # WSL's Windows interop allows observing laptop power without changing it.
    ps = shutil.which("powershell.exe")
    if ps:
        record("Power source", probe([ps, "-NoProfile", "-Command",
               "Add-Type -AssemblyName System.Windows.Forms; "
               "[Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus"]))
        record("Power scheme", probe([ps, "-NoProfile", "-Command",
               "[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); powercfg /getactivescheme"]))
    else:
        record("Windows power status", "PowerShell interop unavailable")


def telemetry(table, run_id, position):
    response = probe(["nvidia-smi", "-i", "0", "--query-gpu=" + ",".join(SENSORS),
                      "--format=csv,noheader,nounits"])
    values = next(csv.reader(io.StringIO(response), skipinitialspace=True), [])
    good = len(values) == len(SENSORS)
    table.writerow([now(), run_id, position, *(values if good else [""]*len(SENSORS)),
                    "" if good else response])


def summarize(rows, output, control=BASE):
    groups = defaultdict(list)
    controls = defaultdict(dict)
    for row in rows:
        shape = (int(row["steps"]), int(row["batch"]))
        groups[(*shape, row["method"])].append(row)
        if row["method"] != "cpu-rolling":
            key = (*shape, int(row["round"]), row["pair"])
            controls[key].setdefault(row["method"], []).append(float(row["e2e_ms"]))

    with (output / "summary.csv").open("w", newline="") as out:
        table = csv.writer(out)
        table.writerow(["steps", "batch", "method", "samples", "median_ms", "min_ms", "max_ms",
                        "p95_nearest_rank_ms", "options_per_s_at_median", "device_median_ms",
                        "max_abs_error", *RESOURCE_FIELDS])
        for (steps, batch, method), group in groups.items():
            times = sorted(float(row["e2e_ms"]) for row in group)
            med = statistics.median(times)
            dev = [float(row["device_ms"]) for row in group if row["device_ms"]]
            resources = ["|".join(sorted({row[k] for row in group})) for k in RESOURCE_FIELDS]
            table.writerow([steps, batch, method, len(times), med, times[0], times[-1],
                            times[math.ceil(.95*len(times))-1], 1000*batch/med,
                            statistics.median(dev) if dev else "",
                            max(float(row["max_abs_error"]) for row in group), *resources])
    with (output / "pairs.csv").open("w", newline="") as out:
        table = csv.writer(out)
        label = "original" if control == BASE else control
        table.writerow(["steps", "batch", "round", "candidate", "order", label + "_median_ms",
                        "candidate_median_ms", label + "_div_candidate", "saved_ms"])
        for (steps, batch, round_no, candidate), pair in controls.items():
            a, b = statistics.median(pair[control]), statistics.median(pair[candidate])
            table.writerow([steps, batch, round_no, candidate, " ".join(pair), a, b, a/b, a-b])


def run(args):
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("select an empty output directory to preserve previous measurements")
    matrix = EXPANSION if args.stage == "expand" else [TARGET]
    control = BASE
    candidates = CANDIDATES
    if args.stage == "expand":
        candidates = [args.winner]
    elif args.stage == "finalists":
        control, candidates = "gpu-values256", ["gpu-stocks256"]
    all_rows = []
    with (output / "commands.txt").open("w", encoding="utf-8") as log, (
        output / "samples.csv").open("w", newline="") as raw, (
        output / "telemetry.csv").open("w", newline="") as sensors:
        record_context(log, args)
        writer = None
        sensor_table = csv.writer(sensors)
        sensor_table.writerow(["utc", "run_id", "position", *SENSORS, "query_error"])
        run_id = 0
        for n, batch in matrix:
            for round_no in range(1, args.rounds+1):
                for pair, method in schedule(candidates, round_no, control, args.stage != "finalists"):
                    run_id += 1
                    cmd = [str(args.exe.resolve()), method, str(n), str(batch),
                           str(args.warmups), str(args.repeats)]
                    telemetry(sensor_table, run_id, "before")
                    print(now(), run_id, "round", round_no, "pair", pair, "$", args.exe.name,
                          *cmd[1:], file=log, flush=True)
                    proc = subprocess.run(cmd, capture_output=True, text=True)
                    telemetry(sensor_table, run_id, "after")
                    sensors.flush()
                    print("exit", proc.returncode, file=log, flush=True)
                    if proc.stderr.strip():
                        print(proc.stderr.strip(), file=log, flush=True)
                    if proc.returncode:
                        print(proc.stdout, file=log, flush=True)
                        proc.check_returncode()
                    block = list(csv.DictReader(io.StringIO(proc.stdout)))
                    if len(block) != args.repeats:
                        raise RuntimeError(f"incomplete output from run {run_id}")
                    for ordinal, row in enumerate(block, 1):
                        if (row["method"] != method or int(row["rep"]) != ordinal or
                                (int(row["steps"]), int(row["batch"])) != (n, batch) or
                                not (float(row["max_abs_error"]) <= 1e-8)):
                            raise RuntimeError(f"unexpected sample in run {run_id}: {row}")
                        row = {"run_id": run_id, "round": round_no, "pair": pair, **row}
                        if writer is None:
                            writer = csv.DictWriter(raw, fieldnames=row.keys())
                            writer.writeheader()
                        writer.writerow(row)
                        all_rows.append(row)
                    raw.flush()
                print(f"N={n} batch={batch} round {round_no}/{args.rounds}", flush=True)
        print("UTC end", now(), file=log)
    summarize(all_rows, output, control)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("screen", "finalists", "expand"))
    parser.add_argument("exe", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    parser.add_argument("--winner", choices=CANDIDATES)
    parser.add_argument("--cache", type=pathlib.Path)
    parser.add_argument("--rounds", type=int)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--repeats", type=int, default=7)
    arguments = parser.parse_args()
    if arguments.rounds is None:
        arguments.rounds = 6 if arguments.stage == "finalists" else 4
    if arguments.stage == "expand" and not arguments.winner:
        parser.error("expand requires --winner")
    if min(arguments.rounds, arguments.warmups, arguments.repeats) < 1:
        parser.error("rounds, warmups and repeats must be positive")
    run(arguments)
