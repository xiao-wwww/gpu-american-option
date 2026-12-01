"""Admit exact-cell GPU routes using released one-shot and reusable calls."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import uuid
from types import SimpleNamespace

from auto_policy import assess, render
from fusion_study import record_context
from study import (CPU, METHODS, TARGET, append_row, clean, fingerprint, groups, nominate_explicit,
                   now, power_state, read_table, snapshot)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(path, identity, cells):
    with path.open("x", newline="") as f:
        f.write(f"CRR_CALIBRATION_V2\n{identity}\nsteps,batch,method\n")
        writer = csv.writer(f, lineterminator="\n")
        for (n,b), method in sorted(cells.items()):
            writer.writerow((n,b,method))
    return sha(path)


def proposals(source, profile):
    rows = [r for r in read_table(source) if r["method"] in METHODS]
    points = {}
    for (n,b), block in groups(rows, ("steps","batch")).items():
        if any(not 0 <= float(r["max_abs_error"]) <= 1e-8 for r in block):
            raise ValueError(f"invalid explicit nomination data: {n},{b}")
        points[int(n),int(b)] = nominate_explicit(block)[0]
    if profile == "quick":
        points = {k:v for k,v in points.items() if k in ((256,1),(256,32),(256,64),TARGET)}
    if TARGET not in points: raise ValueError("missing target nomination")
    return points


def priority(shape):
    # Previous counterexample and the sampled sides of each crossover first.
    edge = ((256,64),TARGET,(256,32),(512,16),(512,32),(1024,8),(1024,16),
            (2048,4),(2048,8),(4096,4),(4096,8),(8192,4),(8192,8))
    return (edge.index(shape) if shape in edge else len(edge), shape)


def measure(out, exe, table, cells, stage, profile, experiment):
    digest = sha(table)
    decisions = {}
    for n,b in sorted(cells,key=priority):
        expected = cells[n,b]
        rounds,reps = (2,3) if profile == "quick" else ((5,7) if (n,b)==TARGET else (3,5))
        append_row(out/"plan.csv",dict(stage=stage,steps=n,batch=b,expected=expected,rounds=rounds,reps=reps))
        methods = [CPU,"auto","auto-reuse"]
        if expected != CPU: methods.append(expected)
        cell = []
        for k in range(rounds):
            order = methods[k%len(methods):] + methods[:k%len(methods)]
            if k%2: order.reverse()
            for method in order:
                key = f"{experiment}-{out.name}-{stage}-{n}-{b}-{k+1}-{method}"
                cmd = [str(exe.resolve()),method,str(n),str(b),"2",str(reps)]
                if method.startswith("auto"): cmd.append(str(table))
                start = now()
                # Sensors at round boundaries keep telemetry out of pricing.
                if method == order[0]: snapshot(out,key,"before-round")
                p = subprocess.run(cmd,capture_output=True,text=True)
                if method == order[-1]: snapshot(out,key,"after-round")
                append_row(out/"commands.csv",dict(run_id=key,start_utc=start,end_utc=now(),
                           command=clean(shlex.join(cmd)),exit_code=p.returncode))
                block = list(csv.DictReader(io.StringIO(p.stdout)))
                if p.returncode or len(block)!=reps or any(
                    (r["method"],int(r["steps"]),int(r["batch"]))!=(method,n,b) for r in block):
                    (out/(key+"-failure.txt")).write_text(clean(p.stdout+p.stderr))
                    raise RuntimeError(f"failed process {key}")
                for row in block:
                    raw = dict(stage=stage, round=k+1, run_id=key, **row)
                    append_row(out/"samples.csv", raw)
                    cell.append(raw)
        gate = assess(cell,expected,stage=stage,rounds=rounds,reps=reps)
        print(out.name,stage,n,b,expected,gate["performance_status"],flush=True)
        if gate["functional_status"]!="passed":
            raise RuntimeError(f"functional failure {n},{b}: {gate['reason']}")
        decisions[n,b] = gate
    if sha(table)!=digest: raise RuntimeError("calibration changed during measurement")
    return decisions


def study(profile, build, source, output):
    if output.exists() and any(output.iterdir()): raise ValueError("choose a new output directory")
    output.mkdir(parents=True,exist_ok=True)
    exe = build/"crr_bench"
    identity = fingerprint(exe)
    cells = proposals(source,profile)
    with (output/"environment.txt").open("w") as log:
        record_context(log,SimpleNamespace(exe=exe,cache=build/"CMakeCache.txt"))
    experiment = uuid.uuid4().hex[:12]
    meta = dict(run=experiment,profile=profile,source=str(source),source_sha256=sha(source),
                fingerprint=identity,start=now(),power_start=power_state(),revisions=[])
    manifest = output/"manifest.json"
    def save():
        manifest.write_text(json.dumps(meta,indent=2,ensure_ascii=False)+"\n")
    save()
    checks = subprocess.run(["ctest","--test-dir",str(build),"-V"],capture_output=True,text=True)
    (output/"ctest.txt").write_text(clean(checks.stdout+checks.stderr))
    checks.check_returncode()
    conv = [str((build/"crr_convergence").resolve()),"--gpu"]
    if profile=="quick": conv.append("--quick")
    with (output/"convergence.csv").open("w") as f:
        p = subprocess.run(conv,stdout=f,stderr=subprocess.PIPE,text=True)
    (output/"convergence.log").write_text(clean(shlex.join(conv))+"\n"+p.stderr)
    p.check_returncode()
    trial = output/"trial.csv"
    meta["trial_sha256"] = freeze(trial,identity,cells)
    save()
    earlier = []
    while True:
        out = output / f"revision-{len(earlier)+1}"
        out.mkdir()
        try:
            if not earlier:
                screened = measure(out,exe,trial,cells,"selection",profile,experiment)
                cells = {shape:r["decision"] for shape,r in screened.items()}
            else:
                (out/"prior-samples.txt").write_text("".join(f"../{p.name}/samples.csv\n" for p in earlier))
            table = out/"frozen.csv"
            info = dict(folder=out.name,frozen_utc=now(),sha256=freeze(table,identity,cells))
            meta["revisions"].append(info)
            save()
            gate = measure(out,exe,table,cells,"final",profile,experiment)
            rejected = [s for s,g in gate.items() if cells[s]!=CPU and g["performance_status"]!="accepted"]
            passed = render(out)
            info.update(completed_utc=now(),performance_failures=rejected)
            save()
            if not rejected:
                if not passed: raise RuntimeError("inconsistent final evidence")
                shutil.copyfile(table,output/"calibration.csv")
                meta.update(release=out.name,end=now(),power_end=power_state())
                save()
                return
            for s in rejected: cells[s] = CPU
            earlier.append(out)
        except Exception:
            if (out/"plan.csv").exists(): render(out)
            raise


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("profile",choices=("quick","full"))
    for name in ("build","nomination_samples","output"): p.add_argument(name,type=Path)
    args = p.parse_args()
    study(args.profile,args.build,args.nomination_samples,args.output)
