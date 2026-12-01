"""Run the CRR calibration matrix, validate auto, and generate an offline report."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
from collections import defaultdict

from fusion_study import now, probe, record_context


CPU, ROLL, FUSED = "cpu-rolling", "gpu-rolling", "gpu-values256"
METHODS = (CPU, ROLL, FUSED)
TARGET = (1024, 1024)
STEPS = (256, 512, 1024, 2048, 4096, 8192)
BATCHES = (1, 2, 4, 8, 16, 32, 64, 256, 1024)
MEMORY_FIELDS = ("workspace_bytes", "device_allocated_bytes", "shared_bytes",
                 "shared_limit_bytes", "active_blocks_per_sm", "fallback")
SENSORS = ("temperature.gpu", "clocks.current.sm", "clocks.current.memory", "pstate",
           "power.draw", "power.limit", "utilization.gpu", "memory.used", "memory.free")


def clean(text):
    return text.replace(str(Path.cwd()) + "/", "./")


def write_table(path, rows):
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def append_row(path, row):
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        if new:
            writer.writeheader()
        writer.writerow(row)


def read_table(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def status(folder, item, result, detail):
    append_row(folder / "status.csv", dict(utc=now(), item=item, status=result, detail=clean(detail)))


def fingerprint(exe):
    result = subprocess.run([str(exe), "--fingerprint"], capture_output=True, text=True, check=True)
    value = result.stdout.rstrip("\r\n")
    if not value or len(value.splitlines()) != 1:
        raise ValueError("benchmark must return a one-line runtime fingerprint")
    return value


def snapshot(folder, run_id, when):
    fields = ",".join(SENSORS)
    response = probe(["nvidia-smi", "-i", "0", "--query-gpu=" + fields, "--format=csv,noheader,nounits"])
    values = next(csv.reader(io.StringIO(response), skipinitialspace=True), [])
    processes = probe(["nvidia-smi", "-i", "0", "--query-compute-apps=pid", "--format=csv,noheader,nounits"])
    pids = processes.strip().splitlines()
    count = len(pids) if pids and all(p.strip().isdigit() for p in pids) else (
        0 if processes == "exit 0" else "")
    good = len(values) == len(SENSORS)
    row = dict(utc=now(), run_id=run_id, position=when, visible_compute_processes=count)
    row.update(zip(SENSORS, values if good else [""] * len(SENSORS)))
    row["query_status"] = "" if good else response
    row["process_query_status"] = "" if count != "" else processes
    append_row(folder / "telemetry.csv", row)
    return row


def power_state():
    ps = shutil.which("powershell.exe")
    if not ps:
        return "Windows power status unavailable"
    return probe([ps, "-NoProfile", "-Command",
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); "
        "Add-Type -AssemblyName System.Windows.Forms; "
        "[Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus; powercfg /getactivescheme"])


def p95(values):
    return sorted(values)[math.ceil(len(values) * .95) - 1]


def groups(rows, keys):
    out = defaultdict(list)
    for row in rows:
        out[tuple(row[k] for k in keys)].append(row)
    return out


def statistics_rows(rows, keys):
    summary = []
    for key, block in groups(rows, keys).items():
        t = [float(row["e2e_ms"]) for row in block]
        med = statistics.median(t)
        row = dict(zip(keys, key))
        row.update(samples=len(t), median_ms=med, p95_ms=p95(t), min_ms=min(t), max_ms=max(t),
                   options_per_s=int(row["batch"]) * 1000 / med,
                   max_abs_error=max(float(r["max_abs_error"]) for r in block))
        for name in (*MEMORY_FIELDS, "actual_method", "selection_reason"):
            row[name] = "|".join(sorted({r.get(name, "") for r in block}))
        summary.append(row)
    return summary


def nominate_explicit(rows):
    """Screen explicit methods only. Publication requires independent public-auto measurements."""
    by_method = groups(rows, ["method"])
    times = {m: statistics.median(float(r["e2e_ms"]) for r in by_method[(m,)]) for m in METHODS}
    per_round = groups(rows, ["round", "method"])
    eligible = []
    for method in (ROLL, FUSED):
        if any(int(r["fallback"]) for r in by_method[(method,)]):
            continue
        ratios = [statistics.median(float(r["e2e_ms"]) for r in per_round[(num, CPU)]) /
                  statistics.median(float(r["e2e_ms"]) for r in per_round[(num, method)])
                  for num in {r["round"] for r in rows}]
        if times[CPU] / times[method] >= 1.05 and min(ratios) > 1.0:
            eligible.append(method)
    chosen = min(eligible, key=lambda k: times[k]) if eligible else CPU
    return chosen, times


class Runner:
    def __init__(self, build, output, phase):
        self.build, self.out, self.phase = build, output, phase
        self.exe = (build / "crr_bench").resolve()
        self.rows = []
        self.run_id = 0
        self.tag = phase

    def run(self, stage, n, batch, methods, rounds, warm, reps, calibration=None, expected=None,
            expected_reason="calibrated"):
        for k in range(rounds):
            # Cyclic Latin order, reversing alternate triplets across a longer study.
            ordered = list(methods[k % len(methods):] + methods[:k % len(methods)])
            if (k // len(methods)) % 2:
                ordered.reverse()
            for method in ordered:
                self.run_id += 1
                run_id = self.tag + "-" + str(self.run_id)
                cmd = [str(self.exe), method, str(n), str(batch), str(warm), str(reps)]
                if method == "auto":
                    cmd.append(str(calibration or self.out / "calibration.csv"))
                snapshot(self.out, run_id, "before")
                start = now()
                p = subprocess.run(cmd, capture_output=True, text=True)
                stop = now()
                snapshot(self.out, run_id, "after")
                append_row(self.out / "commands.csv", dict(run_id=run_id, start_utc=start,
                    end_utc=stop, command=clean(" ".join(cmd)), exit_code=p.returncode))
                block = list(csv.DictReader(io.StringIO(p.stdout)))
                if p.returncode or len(block) != reps:
                    (self.out / (run_id + "-failure.txt")).write_text(clean(p.stdout + p.stderr))
                    raise RuntimeError(f"failed or incomplete benchmark {run_id}")
                for i, row in enumerate(block, 1):
                    if (row["method"] != method or int(row["steps"]) != n or int(row["batch"]) != batch
                        or int(row["rep"]) != i or not 0 <= float(row["max_abs_error"]) <= 1e-8
                        or not math.isfinite(float(row["e2e_ms"])) or float(row["e2e_ms"]) <= 0):
                        (self.out / (run_id + "-failure.txt")).write_text(p.stdout)
                        raise RuntimeError(f"invalid benchmark row {run_id}, rep {i}")
                    row = dict(stage=stage, round=k+1, run_id=run_id, **row)
                    if not row.get("actual_method"):
                        row["actual_method"] = ROLL if int(row["fallback"]) else method
                    row.setdefault("selection_reason", "explicit")
                    if method == "auto" and (row["actual_method"] != expected or
                                             row["selection_reason"] != expected_reason):
                        (self.out / (run_id + "-failure.txt")).write_text(p.stdout)
                        raise RuntimeError(f"{run_id}: auto selected {row['actual_method']}/{row['selection_reason']}, "
                                           f"expected {expected}/{expected_reason}")
                    append_row(self.out / ("auto-samples.csv" if self.phase == "auto" else "samples.csv"), row)
                    self.rows.append(row)
        print(stage, n, batch, flush=True)


def triangle_bytes(n, batch):
    return 8 * ((n+1)*(n+2)//2 + 2*n+1) * batch + 48*batch


def measure(args):
    folder = args.output
    runner = Runner(args.build, folder, "measure")
    if folder.exists() and any(folder.iterdir()):
        raise ValueError("new measurements require an empty output directory")
    folder.mkdir(parents=True, exist_ok=True)
    running = {"profile": args.profile, "start_utc": now(), "power_start": power_state(),
               "fingerprint": fingerprint(runner.exe), "binary_sha256": hashlib.sha256(runner.exe.read_bytes()).hexdigest()}
    (folder / "session.json").write_text(json.dumps(running, ensure_ascii=False, indent=2))
    args.exe, args.cache = runner.exe, args.build / "CMakeCache.txt"
    with (folder / "environment.txt").open("w") as log:
        record_context(log, args)
        for cmd in (["c++", "--version"], ["cmake","--version"], ["nvcc","--version"]):
            print(cmd[0], probe(cmd), file=log)
    try:
        full = args.profile == "full"
        runner.run("target", *TARGET, METHODS, 9 if full else 2, 2 if full else 1, 11 if full else 2)
        shared_limit = max(int(r["shared_limit_bytes"]) for r in runner.rows)
        max_fused = shared_limit // 16 - 1
        known = {TARGET}
        def cell(stage, n, b):
            if (n,b) not in known:
                runner.run(stage, n,b,METHODS, 2 if full else 1, 1, 3 if full else 2)
                known.add((n,b))

        ns = STEPS if full else (256,1024)
        for n in ns:
            bs = (1,16,256 if n <= 2048 else 64) if full else (1,64)
            for b in bs: cell("coarse",n,b)
        for n in ns:
            # Bisect each observed crossing on the discrete batch grid, including inversions.
            while full:
                shape_rows = groups([r for r in runner.rows if int(r["steps"]) == n], ["batch"])
                measured = sorted((int(key[0]), nominate_explicit(block)[0] != CPU) for key,block in shape_rows.items())
                pending = []
                for (a,left),(b,right) in zip(measured,measured[1:]):
                    interior = [v for v in BATCHES if a<v<b]
                    if left != right and interior:
                        pending.append(interior[len(interior)//2])
                last_b, last_gpu = measured[-1]
                if not last_gpu and last_b < 1024:
                    higher = next(v for v in BATCHES if v > last_b)
                    if n*n*higher//2 <= 2_200_000_000: pending.append(higher)
                if not pending: break
                for b in pending: cell("refine",n,b)
        if full:
            for n in (max_fused, max_fused+1):
                for b in (1,16): cell("boundary",n,b)
        status(folder,"explicit matrix","passed",f"{len(known)} measured shapes")
        cap = 128 * 1024 * 1024
        memory = []
        for n,b in sorted(known):
            required = triangle_bytes(n,b)
            memory.append(dict(steps=n,batch=b,cpu_tree_workspace=triangle_bytes(n,1)-48,
                gpu_tree_allocation=required, safety_budget_bytes=cap,
                decision="skip: allocation exceeds study budget" if required > cap else
                         ("measure" if (n,b)==(256,1) else "skip: full tree outside crossover comparison")))
        write_table(folder/"full-tree-plan.csv", memory)
        runner.run("full-tree-check",256,1,("cpu-full","gpu-full"),1,1,2)
        status(folder,"full-tree safety","passed","(256,1) measured. Other estimates and decisions in full-tree-plan.csv")
        points = []
        for (n,b),block in groups([r for r in runner.rows if r["method"] in METHODS],["steps","batch"]).items():
            chosen,times = nominate_explicit(block)
            points.append(dict(steps=int(n),batch=int(b),method=chosen))
        points.sort(key=lambda r:(r["steps"],r["batch"]))
        write_table(folder/"nominees.csv", points)
        running.update(end_utc=now(),power_end=power_state(),last_fused_step=max_fused)
        (folder/"session.json").write_text(json.dumps(running,ensure_ascii=False,indent=2))
        status(folder,"nomination","passed",f"{len(points)} explicit cells for independent admission")
    except Exception as e:
        status(folder,"measurement","failed",str(e))
        raise
    summarize(folder)


def summarize(folder):
    rows = read_table(folder/"samples.csv")
    if (folder/"auto-samples.csv").exists():
        rows += read_table(folder/"auto-samples.csv")
    for file, keys in [("rounds.csv", ["stage","steps","batch","method","round"]),
                       ("summary.csv",["stage","steps","batch","method"])]:
        write_table(folder/file, statistics_rows(rows,keys))


def finish(args):
    out = args.output
    runner = Runner(args.build,out,"auto")
    meta = json.loads((out/"session.json").read_text())
    if meta["profile"] != args.profile or fingerprint(runner.exe) != meta["fingerprint"]:
        raise RuntimeError("measurement profile or implementation fingerprint changed; recalibrate in a new directory")
    progress_file = out/"validation-progress.json"
    state = json.loads(progress_file.read_text()) if progress_file.exists() else {}
    identity = [hashlib.sha256(runner.exe.read_bytes()).hexdigest(),
                hashlib.sha256((out/"nominees.csv").read_bytes()).hexdigest()]
    attempt = state.get("attempt",0)+1
    archive = out/"verification-history"/f"before-{attempt}"
    def preserve(names):
        for name in names:
            path = out/name
            if path.exists():
                archive.mkdir(parents=True,exist_ok=True)
                path.rename(archive/name)
    if state.get("identity") != identity:
        preserve(["validation-context.txt","validation-progress.json","ctest.txt","convergence.csv",
                  "convergence.log","auto-samples.csv","calibration.csv","admission","diagnostics"])
        state = {"identity":identity}
    state["attempt"] = attempt
    runner.tag = f"auto-{attempt}"
    def checkpoint():
        temporary = progress_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(state,indent=2))
        temporary.replace(progress_file)
    dependencies = {
        "ctest": [args.build/f for f in ("cpu_tests","gpu_tests","auto_tests","selector_device_test","CTestTestfile.cmake")],
        "convergence": [args.build/"crr_convergence"],
        "auto": [runner.exe,out/"samples.csv",Path(__file__),Path("bench/auto_study.py"),Path("bench/auto_policy.py")],
        "diagnostics": [runner.exe,args.build/"gpu_tests",Path("bench/diagnostics.py")]
    }
    products = {
        "ctest": ["ctest.txt"], "convergence": ["convergence.csv","convergence.log"],
        "auto": ["auto-samples.csv","calibration.csv","admission/manifest.json"],
        "diagnostics":["diagnostics/timing.csv","diagnostics/timing.md","diagnostics/timing-commands.txt",
                       "diagnostics/sanitizer.txt","diagnostics/profile-archive.csv","diagnostics/limits.md"]
    }
    def hashes(paths):
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None for p in paths}
    def evidence(stage):
        artifacts = {out/name for name in products[stage]}
        if stage=="diagnostics" and (out/"diagnostics").exists():
            artifacts.update(p for p in (out/"diagnostics").iterdir() if p.is_file())
        return {"inputs":hashes(dependencies[stage]),"outputs":hashes(artifacts)}
    def completed(stage):
        current = evidence(stage)
        return (all(current["inputs"].values()) and all(current["outputs"].values())
                and current == state.get(stage))
    def done(stage):
        record = evidence(stage)
        if not all(record["inputs"].values()) or not all(record["outputs"].values()):
            raise RuntimeError(f"{stage} did not produce its required evidence")
        state[stage] = record
        checkpoint()
    checkpoint()
    with (out/"validation-context.txt").open("a") as f:
        print("attempt",attempt,"UTC",now(),"commit",probe(["git","rev-parse","HEAD"]),file=f)
        print("binary SHA256",identity[0],"nominees SHA256",identity[1],file=f)
    try:
        if not completed("ctest"):
            preserve(["ctest.txt"])
            ctest = subprocess.run(["ctest","--test-dir",str(args.build),"-V"],capture_output=True,text=True)
            (out/"ctest.txt").write_text(clean(ctest.stdout + ctest.stderr))
            ctest.check_returncode()
            status(out,"CTest","passed","ctest --test-dir " + str(args.build) + " -V")
            done("ctest")
        if not completed("convergence"):
            preserve(["convergence.csv","convergence.log"])
            conv_cmd = [str((args.build/"crr_convergence").resolve()), "--gpu"]
            if args.profile=="quick": conv_cmd.append("--quick")
            conv = subprocess.run(conv_cmd,capture_output=True,text=True)
            (out/"convergence.csv").write_text(conv.stdout)
            (out/"convergence.log").write_text(clean(" ".join(conv_cmd)+"\n"+conv.stderr))
            conv.check_returncode()
            status(out,"convergence","passed","convergence.csv")
            done("convergence")
        if not completed("auto"):
            preserve(["auto-samples.csv","calibration.csv","admission"])
            subprocess.run([sys.executable,"bench/auto_study.py",args.profile,str(args.build),
                            str(out/"samples.csv"),str(out/"admission")],check=True)
            shutil.copyfile(out/"admission"/"calibration.csv",out/"calibration.csv")
            verify_auto(args,runner)
            status(out,"auto","passed","auto-samples.csv")
            done("auto")
        if not completed("diagnostics"):
            preserve(["diagnostics"])
            subprocess.run([sys.executable,"bench/diagnostics.py",args.profile,
                            str(args.build),str(out)],check=True)
            done("diagnostics")
    except Exception as e:
        status(out,"verification","failed",str(e))
        raise
    finally:
        summarize(out)


def verify_auto(args,runner):
    out=args.output
    with (out/"calibration.csv").open() as stream:
        stream.readline()
        stream.readline()
        selected = {(int(r["steps"]),int(r["batch"])):r["method"] for r in csv.DictReader(stream)}
    times = groups(read_table(out/"samples.csv"),["steps","batch"])
    def distance(shape):
        _,t = nominate_explicit(times[tuple(map(str,shape))])
        return abs(math.log(t[CPU]/min(t[ROLL],t[FUSED])))
    boundary = min((shape for shape in selected if shape != TARGET),key=distance)
    for n,b in (TARGET,boundary):
        picked = selected[n,b]
        controls = (CPU, FUSED if picked==CPU else picked, "auto")
        runner.run("auto-validation",n,b,controls,3,2,5,expected=picked,
                   expected_reason="calibrated-cpu" if picked==CPU else "calibrated")
    runner.run("auto-missing",256,1,("auto",),1,1,2,calibration=out/"missing-table.csv",
               expected=CPU,expected_reason="missing-calibration")
    runner.run("auto-outside",255,3,("auto",),1,1,2,expected=CPU,expected_reason="unmeasured-shape")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",choices=["quick","full"])
    parser.add_argument("build",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--phase",choices=["all","measure","finish","report"],default="all")
    args=parser.parse_args()
    if args.phase in ("all","measure") and args.output.exists() and any(args.output.iterdir()):
        parser.error("previous results present; choose a new measurement directory")
    active = args.phase
    try:
        if args.phase in ("all","measure"):
            active = "measure"
            measure(args)
        if args.phase in ("all","finish"):
            active = "finish"
            finish(args)
        if args.phase in ("all","finish","report"):
            active = "report"
            from study_report import render
            render(args.output)
    except (Exception,KeyboardInterrupt) as exc:
        args.output.mkdir(exist_ok=True,parents=True)
        detail=clean(str(exc)) or type(exc).__name__
        status(args.output,active,"failed",detail)
        report=args.output/"REPORT.md"
        if report.exists():
            stamp=now().replace(":","-")
            report.rename(args.output/f"REPORT-before-failure-{stamp}.md")
        rows=[]
        for file in ("samples.csv","auto-samples.csv"):
            if (args.output/file).is_file():
                with (args.output/file).open(encoding="utf-8",errors="replace") as stream:
                    count=max(0,sum(1 for _ in stream)-1)
                rows.append(f"- [{file}]({file}) 已写入 {count} 行数据")
        report.write_text(f"# 实验未完成\n\n失败阶段 `{active}`，{detail}。\n\n"
                          f"执行命令 `{clean(' '.join(sys.argv))}`。退出状态为失败。\n\n"
                          +"\n".join(rows)+"\n\n[阶段状态](status.csv)\n",encoding="utf-8")
        raise
