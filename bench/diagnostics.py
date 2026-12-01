"""Post-benchmark diagnostics; run from the repository root on the test machine."""
import argparse
import csv
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import time

from study import clean, now, read_table, status, write_table


def capture(command):
    return subprocess.run(list(map(str, command)), capture_output=True, text=True, errors="replace")


def archive(folder):
    expected = {}
    for sums in Path("results").rglob("SHA256SUMS"):
        for line in sums.read_text().splitlines():
            digest, name = line.split(maxsplit=1)
            expected[Path(name.lstrip("*"))] = digest
    local = Path(".local/profiles")
    paths = set(expected) | {p for p in local.rglob("*")
                             if p.suffix in {".nsys-rep", ".sqlite", ".ncu-rep", ".qdstrm"}}
    rows = []
    for path in sorted(paths):
        present = path.is_file()
        digest = ""
        if present:
            h = hashlib.sha256()
            with path.open("rb") as f:
                for block in iter(lambda: f.read(1024*1024), b""):
                    h.update(block)
            digest = h.hexdigest()
        previous = expected.get(path, "")
        rows.append(dict(path=path.as_posix(), bytes=path.stat().st_size if present else "",
                         sha256=digest, archived_sha256=previous,
                         verification=("absent" if not present else "first-inventory" if not previous
                                       else "matched" if digest == previous else "MISMATCH"),
                         backup="no independent copy verified"))
    write_table(folder/"profile-archive.csv", rows)
    if any(r["verification"] == "MISMATCH" for r in rows):
        raise RuntimeError("local profiler artifact failed its recorded checksum")


def clocks(out, build, quick):
    folder = out/"diagnostics"
    exe = build/"crr_bench"
    rows, memory = [], []
    commands = []
    for i in range(2 if quick else 8):
        method = ("gpu-rolling", "gpu-values256")[i % 2]
        cmd = [str(exe.resolve()), method, "1024", "1024", "2", "9", "--clock-probe"]
        commands.append(clean(" ".join(cmd)))
        started = now()
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if not quick and i == 0:
            # Outside all formal timing. Only this diagnostic process is sampled.
            for _ in range(14):
                if proc.poll() is not None:
                    break
                ps = capture(["nvidia-smi", "--query-compute-apps=pid,used_gpu_memory",
                              "--format=csv,noheader,nounits"])
                memory.append(dict(utc=now(), benchmark_pid=proc.pid, exit_code=ps.returncode,
                                   reported=(ps.stdout or ps.stderr).strip()))
                time.sleep(.03)
        stdout, stderr = proc.communicate()
        if proc.returncode:
            (folder/"probe-error.txt").write_text(clean(stdout+stderr))
            raise RuntimeError("clock probe failed")
        for r in csv.DictReader(io.StringIO(stdout)):
            rows.append(dict(run=i+1, process_pid=proc.pid, start_utc=started, **r))
    write_table(folder/"timing.csv", rows)
    write_table(folder/"process-memory.csv", memory)
    (folder/"timing-commands.txt").write_text("\n".join(commands)+"\n")
    def anomaly(block):
        delta = [float(r["device_ms"])-float(r["e2e_ms"]) for r in block if r["device_ms"]]
        return f"{sum(d>0 for d in delta)}/{len(delta)}，最大超出 {max([0,*delta]):.6f} ms"
    raw = Path("/sys/devices/system/clocksource/clocksource0/current_clocksource")
    hosts = [float(r["host_event_window_ms"]) for r in rows]
    raw_times = [float(r["raw_event_window_ms"]) for r in rows]
    inner_exceeds = sum(h > float(r["e2e_ms"]) for h,r in zip(hosts,rows))
    event_exceeds = sum(float(r["device_ms"]) > h for h,r in zip(hosts,rows))
    screen = read_table(Path("results/fusion/screen/samples.csv"))
    memory_note = "首个诊断进程额外采样设备进程显存。" if not quick else "quick 跳过进程显存采样。"
    text = f"""# CUDA event 与主机端到端时间

原筛选同一原始行的异常为 {anomaly(screen)}，集中于进程 8–25，覆盖全部七种 GPU 方法。代码审查确认两种时长来自同一次调用。主机 steady_clock 从进入定价前计到返回后，CUDA 在同一流记录开始、结束事件，等待结束事件，随后回传根节点、释放临时分配。CSV 汇总没有把不同调用进行配对。

当前显式矩阵的异常为 {anomaly(read_table(out/"samples.csv"))}。另建独立诊断，节点计算、精度与工作区均沿用原版。仅在诊断路径上用 steady_clock 和 CLOCK_MONOTONIC_RAW 包围 cudaEventRecord(begin) 至 cudaEventSynchronize(end) 返回。其 {len(rows)} 行的 event 超过外层 e2e 为 {anomaly(rows)}。event 超过嵌套主机间隔 {event_exceeds} 行，内层 steady_clock 超过外层 steady_clock {inner_exceeds} 行。两种嵌套主机时长最大绝对差 {max(abs(h-r) for h,r in zip(hosts,raw_times)):.6f} ms。Linux clocksource 为 `{raw.read_text().strip() if raw.exists() else 'unavailable'}`。{memory_note}诊断样本独立于正式性能样本。

这些记录能检查计时窗口的包含关系。历史异常期间缺少同场双主机时钟和设备时基的独立参考，根因仍未确定。全部样本保留，加速比始终取主机端到端时间。[探针原始数据](timing.csv) · [命令](timing-commands.txt)
"""
    (folder/"timing.md").write_text(text,encoding="utf-8")
    status(out,"timing probe","passed",f"{len(rows)} independent diagnostic samples; historical cause unresolved")


def sanitizer(out, build, quick):
    folder = out/"diagnostics"
    exe = os.environ.get("COMPUTE_SANITIZER") or shutil.which("compute-sanitizer")
    if not exe:
        exe = next(iter(Path(".local/toolchain").glob("fusion/*/usr/local/cuda-*/compute-sanitizer/compute-sanitizer")),None)
    logs, states = [], []
    for tool in ("memcheck","racecheck","synccheck"):
        if quick or not exe or "interface unavailable" in states:
            state = "skipped" if quick else "limited"
            detail = "quick profile" if quick else "tool or shared debugger interface unavailable"
        else:
            cmd = [exe, "--tool",tool,"--error-exitcode","2",build/"gpu_tests","--sanitizer"]
            proc = capture(cmd)
            output = clean(proc.stdout+proc.stderr)
            logs.append("$ "+" ".join(map(str,cmd))+"\n"+output+f"\nexit={proc.returncode}\n")
            if "Failed to initialize WDDM debugger interface" in output:
                states.append("interface unavailable")
                state, detail = "limited","WDDM debugger interface unavailable; 未完成"
            else:
                state = "failed" if proc.returncode else "passed"
                detail = f"exit={proc.returncode}"
        logs.append(f"{tool}: {state} ({detail})\n")
        states.append(state)
        status(out,tool,state,detail)
    (folder/"sanitizer.txt").write_text("\n".join(logs),encoding="utf-8")
    return "failed" not in states


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",choices=("quick","full"))
    parser.add_argument("build",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    folder=args.out/"diagnostics"
    folder.mkdir(exist_ok=True)
    quick=args.profile=="quick"
    clocks(args.out,args.build,quick)
    ok=sanitizer(args.out,args.build,quick)
    archive(folder)
    inventory=capture(["nvidia-smi","--query-gpu=index,name,compute_cap","--format=csv"])
    (folder/"limits.md").write_text(
        "# 本次环境覆盖\n\n本机设备清单\n\n```text\n"+inventory.stdout.strip()+"\n```\n\n"
        "本次运行仅使用当前 CUDA 设备。另一种架构的授权计算环境待提供，复测需在该设备重新构建和校准。"
        "设备总显存和命令前后的利用率已记录。进程显存快照即使有读数也只覆盖部分时刻，"
        "无法可靠确定进程峰值。全局数组、显式 cudaMalloc 总量、每块共享内存分别报告。"
        "大型报告清单位于 [profile-archive.csv](profile-archive.csv)，独立备份尚未验证。"
        "各项动态检查状态见 [sanitizer.txt](sanitizer.txt)。\n",encoding="utf-8")
    status(args.out,"second GPU architecture","external","only current device measured; independent recalibration required")
    status(args.out,"process VRAM peak","limited","instantaneous snapshots cannot establish a process peak")
    if not ok:
        raise SystemExit("Compute Sanitizer reported an application error")


if __name__=="__main__":
    main()
