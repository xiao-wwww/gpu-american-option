"""Display two prices and isolated call timings for the fixed V2 benchmark portfolio."""
import argparse
import csv
import io
from pathlib import Path
import statistics
import subprocess


def rows(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"{cmd[0].name} failed (exit {p.returncode})\n{p.stderr}{p.stdout}")
    return list(csv.DictReader(io.StringIO(p.stdout)))


def fmt(value):
    return f"{float(value):.6f}" if value != "" else "-"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="directory containing crr_demo_prices and crr_bench")
    parser.add_argument("--calibration", type=Path, help="validated V2 table for this build and device")
    parser.add_argument("--gpu", action="store_true", help="also call explicit GPU rolling and values256")
    args = parser.parse_args()
    table = [args.calibration] if args.calibration else []
    price, = rows([(args.build/"crr_demo_prices").resolve(), *table])
    n,b = price["steps"],price["batch"]
    print(f"Fixed V2 American CRR portfolio: steps={n}, batch={b}, K=100, T=1, r=0.04")
    print(f"put[0] S=90: {price['first_put_price']}   call[1] S=91: {price['second_call_price']}")
    print(f"Context route={price['actual']} reason={price['reason']}; "
          f"max abs error vs same-N CPU ({b} prices)={price['max_abs_error']}")
    methods = ["cpu-rolling"]
    if args.gpu:
        methods += ["gpu-rolling","gpu-values256"]
    methods += ["auto","auto-reuse"]
    print("One fresh benchmark process per method, 2 warmups and 3 measured calls; times in ms.")
    print("requested actual reason init first_call init_plus_first warm_median")
    for method in methods:
        cmd = [(args.build/"crr_bench").resolve(),method,n,b,"2","3"]
        if method in ("auto","auto-reuse"):
            cmd.extend(table)
        data = rows(cmd)
        if len(data) != 3 or any(not 0 <= float(r["max_abs_error"]) <= 1e-8 for r in data):
            raise SystemExit(f"incomplete or inaccurate output for {method}")
        first = data[0]
        init = first["init_ms"]
        startup = float(init or 0) + float(first["first_call_ms"])
        warm = statistics.median(float(row["e2e_ms"]) for row in data)
        print(method,first["actual_method"],first["selection_reason"],fmt(init),
              fmt(first["first_call_ms"]),fmt(startup),fmt(warm))
    print("init = reusable table construction; first_call = first warmup in that process.")
    print("warm_median includes each call's complete pricing workspace, transfers and synchronization.")


if __name__ == "__main__":
    main()
