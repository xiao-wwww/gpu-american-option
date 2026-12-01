"""Time selector stages within individual calls, outside the performance gate."""
import argparse
import csv
import hashlib
import io
from pathlib import Path
import statistics
import subprocess
import sys

from study import append_row, clean, fingerprint, now, p95, write_table


def run(version, exe, table, out):
    if out.exists() and any(out.iterdir()):
        raise ValueError("choose an empty diagnostic directory")
    out.mkdir(parents=True, exist_ok=True)
    lines = table.read_text().splitlines()
    if lines[1] != fingerprint(exe):
        raise ValueError("probe table does not match this executable")
    stale = out/"stale.csv"
    stale.write_text("\n".join([lines[0], lines[1].replace("engine=", "engine=changed-"), *lines[2:]])+"\n")
    (out/"context.txt").write_text(
        f"start_utc={now()}\ncommand={clean(' '.join(sys.argv))}\n"
        f"binary_sha256={hashlib.sha256(exe.read_bytes()).hexdigest()}\n"
        f"table_sha256={hashlib.sha256(table.read_bytes()).hexdigest()}\n")
    routes = {(int(r["steps"]),int(r["batch"])):r["method"] for r in csv.DictReader(lines[2:])}
    original_gpu = routes.get((256,256),"cpu-rolling")
    cases = [("gpu",256,256,table,original_gpu), ("cpu",256,32,table,"cpu-rolling"),
             ("missing",256,64,out/"missing.csv","cpu-rolling"),
             ("stale",256,256,stale,"cpu-rolling"), ("unmeasured",255,3,table,"cpu-rolling"),
             ("edge",256,64,table,None)]
    if original_gpu == "cpu-rolling":
        active = [shape for shape,method in routes.items() if method.startswith("gpu-")]
        if active:
            n,b = min(active,key=lambda s:s[0]*s[0]*s[1])
            cases.append(("accepted-gpu",n,b,table,routes[n,b]))
    samples = []
    for round_no in range(1,4):
        for scenario,n,b,path,expected in cases:
            for method in (("auto",) if version=="v1" else ("auto","auto-reuse")):
                cmd = [str(exe.resolve()),method,str(n),str(b),"2","5",str(path)]
                if version == "v2": cmd.append("--auto-probe")
                proc = subprocess.run(cmd, capture_output=True, text=True)
                append_row(out/"commands.csv",dict(utc=now(),round=round_no,scenario=scenario,
                           method=method,command=clean(" ".join(cmd)),exit_code=proc.returncode))
                block = list(csv.DictReader(io.StringIO(proc.stdout)))
                if proc.returncode or len(block)!=5:
                    (out/"failure.txt").write_text(proc.stdout+proc.stderr)
                    raise RuntimeError(f"probe failed: {scenario}/{method}")
                for row in block:
                    reasons = {"missing":"missing-calibration","stale":"stale-calibration","unmeasured":"unmeasured-shape"}
                    if (expected and row["actual_method"]!=expected or
                        scenario in reasons and row["selection_reason"]!=reasons[scenario] or
                        not 0<=float(row["max_abs_error"])<=1e-8):
                        raise ValueError(f"unexpected prices/path {row}")
                    r = dict(scenario=scenario,round=round_no,**row)
                    append_row(out/"samples.csv",r)
                    samples.append(r)
    stats = []
    for key in sorted({(r["scenario"],r["method"]) for r in samples}):
        rows = [r for r in samples if (r["scenario"],r["method"])==key]
        for field in ("e2e_ms","read_ms","parse_ms","identity_ms","route_ms","price_ms",
                      "init_ms","first_call_ms","init_read_ms","init_parse_ms","init_identity_ms"):
            values = [float(r[field]) for r in rows if r.get(field)]
            if values:
                stats.append(dict(scenario=key[0],method=key[1],actual_method=rows[0]["actual_method"],
                                  reason=rows[0]["selection_reason"],component=field,samples=len(values),
                                  median_ms=statistics.median(values),p95_ms=p95(values)))
    write_table(out/"components.csv",stats)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("version",choices=("v1","v2"))
    for arg in ("exe","table","out"): p.add_argument(arg,type=Path)
    args = p.parse_args()
    run(args.version,args.exe,args.table,args.out)
