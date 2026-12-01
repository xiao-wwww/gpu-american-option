"""Generate the top-level auto study report from archived evidence on a CPU host."""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


CPU, AUTO, REUSE = "cpu-rolling", "auto", "auto-reuse"
TARGET = (1024, 1024)


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def shape(row):
    return int(row["steps"]), int(row["batch"])


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(headers, rows):
    def row(values):
        return "| " + " | ".join(str(x).replace("|", "\\|") for x in values) + " |"
    return [row(headers), row(["---"] * len(headers)), *(row(r) for r in rows)]


def number(value, digits=3):
    return f"{float(value):.{digits}f}" if value not in (None, "") else "—"


def latency(r):
    return number(r["median_ms"]) + " / " + number(r["p95_ms"])


def comparison(folder):
    groups, rounds = defaultdict(dict), defaultdict(dict)
    for r in read(folder/"comparison/summary.csv"):
        groups[shape(r)][r["version"]] = r
    for r in read(folder/"comparison/rounds.csv"):
        rounds[shape(r), r["version"]][r["round"]] = float(r["median_ms"])
    order = ((256,64), (256,32), TARGET)
    labels = ("cpu", "v1", "v2", "context")
    lines = ["## 修复前后的同轮完整成本", "",
             "同输入按轮次交错运行四种入口，每种入口独立启动进程。"
             "下表的时延为预热后的整批中位数 / P95（ms）；V2 一次性调用每次计入读表。", ""]
    data = []
    comments = []
    for n,b in order:
        cell = groups[n,b]
        if set(cell) != set(labels):
            raise ValueError(f"incomplete V1/V2 comparison at {n},{b}")
        per_process = [rounds[(n,b),v] for v in labels]
        ids = set(per_process[0])
        if not ids or any(set(rr)!=ids for rr in per_process):
            raise ValueError(f"comparison lacks paired rounds at {n},{b}")
        if len({r["samples"] for r in cell.values()}) != 1:
            raise ValueError(f"comparison sample counts differ at {n},{b}")
        cpu_ms = float(cell["cpu"]["median_ms"])
        ratio = cpu_ms/float(cell["v2"]["median_ms"])
        reuse = cpu_ms/float(cell["context"]["median_ms"])
        data.append((n,b,f"{len(ids)} / {cell['cpu']['samples']}",*(latency(cell[v]) for v in labels),
                     cell["v1"]["actual"]+" → "+cell["v2"]["actual"],number(ratio),number(reuse)))
        if (n,b)==(256,64):
            text = ("一次性调用仍慢于同轮显式 CPU。" if ratio < 1 else
                    "一次性调用的中位数低于或等于同轮显式 CPU。")
            comments.append(f"原反例 N=256、batch=64 的 V2 选路原因为 `{cell['v2']['reason']}`。{text}"
                            f"复用上下文的同轮 CPU 加速比为 {reuse:.3f}×。")
        if cell["v2"]["actual"] != CPU:
            for name in ("v2","context"):
                ratios = [rounds[(n,b),"cpu"][i]/rounds[(n,b),name][i] for i in ids]
                overall = cpu_ms/float(cell[name]["median_ms"])
                if overall < 1.05 or min(ratios) <= 1:
                    comments.append(f"额外交错对照在 ({n},{b}) 的 {name} 路径未满足准入门槛，"
                                    f"总体 {overall:.3f}×，最低轮次 {min(ratios):.3f}×。本对照独立留档。")
    lines += table(("N","batch","每方法进程 / 样本","直接 CPU","V1 一次性","V2 一次性","V2 复用",
                    "V1 → V2 实际路径","CPU/V2","CPU/复用"),data)
    lines += ["", *comments, "", "[原始调用](comparison/samples.csv) · [逐轮统计](comparison/rounds.csv)"
              " · [二进制与校准表标识](comparison/inputs.txt)"]
    return lines


def lifecycle(folder):
    lines = ["## 单次调用、初始化和复用", "",
             "V2 一次性入口在域内读取当前文件并选择方法。上下文构造或显式刷新时读取并验证整张表，"
             "并发调用各持有一个完整快照。调用者发布新文件后显式刷新，或创建新的上下文。"
             "CPU 行、缺表及未测格点直接使用 CPU；GPU 行在调用线程检查当前设备。", "",
             "下表由独立插桩进程给出。读表、解析、身份、路由和定价的计时区间都落在同一次调用内，"
             "每列分别汇总，分项中位数之和可能与整体中位数不同。"
             "初始化栏为每进程单次构造实测。首次调用和初始化在正式非插桩测量中另列。", ""]
    data = []
    for v in ("v1","v2"):
        part = folder/f"{v}-probe"
        costs = defaultdict(dict)
        raw = read(part/"samples.csv")
        shapes = {(r["scenario"],r["method"]):shape(r) for r in raw}
        for r in read(part/"components.csv"):
            key = (r["scenario"],r["method"])
            costs[key][r["component"]] = r
        for key, records in sorted(costs.items()):
            total = records["e2e_ms"]
            n,b = shapes[key]
            def cost(name):
                return number(records.get(name,{}).get("median_ms"),5)
            data.append((v, key[0], f"{n}/{b}", key[1], total["actual_method"], total["reason"],
                         *(cost(s) for s in ("read_ms","parse_ms","identity_ms","route_ms",
                                             "price_ms","e2e_ms","init_ms"))))
    lines += table(("版","场景","N/batch","入口","实际","原因","读 ms","解析 ms","身份 ms","路由 ms",
                    "定价 ms","整批 ms","初始化 ms"),data)
    lines += ["", "各分项的 P95、样本数及初始化内部读表/解析/身份开销见原始诊断。"
              "[V1](v1-probe/components.csv) · [V2](v2-probe/components.csv)"]
    return lines


def admission(folder, meta):
    base = folder/"admission"
    release = meta["release"]
    revisions = meta["revisions"]
    if not revisions or release != revisions[-1]["folder"]:
        raise ValueError("release is not the last completed revision")
    if digest(base/"calibration.csv") != revisions[-1]["sha256"]:
        raise ValueError("released calibration does not match its frozen digest")
    lines = ["## 提名、撤销和冻结后的独立验收", "",
             "显式历史样本只用于提名。每一个 GPU 提名都用一次性和可复用 auto 与同轮单线程 CPU 重新比较。"
             "两个入口均须总体至少 1.05×，且逐轮中位数均领先。"
             "每次冻结之后另起进程验收；若撤销失败格，整张修订表使用新进程重新验收。", ""]
    history = []
    for rev in revisions:
        path = base/rev["folder"]
        if digest(path/"frozen.csv") != rev["sha256"]:
            raise ValueError(f"frozen table checksum mismatch: {path.name}")
        rows = read(path/"decisions.csv")
        for stage in ("selection","final"):
            cells = [r for r in rows if r["stage"]==stage]
            if not cells:
                continue
            rejected = [r for r in cells if r["expected"]!=CPU and r["performance_status"]!="accepted"]
            bad = ", ".join(f"{r['steps']}/{r['batch']} ({r['performance_status']})" for r in rejected)
            history.append((f"[{path.name}](admission/{path.name}/REPORT.md)",stage,len(cells),
                            sum(r["functional_status"]=="passed" for r in cells),
                            sum(r["performance_status"]=="accepted" for r in cells),bad or "—"))
    lines += table(("冻结版本","阶段","格点","功能通过","GPU 性能通过","GPU 撤销或未通过 N/batch"),history)
    path = base/release
    final = sorted((r for r in read(path/"decisions.csv") if r["stage"]=="final"), key=shape)
    summary = {(shape(r),r["method"]):r for r in read(path/"summary.csv") if r["stage"]=="final"}
    counts = Counter(r["decision"] for r in final)
    lines += ["",f"发布表 `{release}` 共 {len(final)} 格，实际分配为 "+
              "、".join(f"{m} {count} 格" for m,count in sorted(counts.items()))+"。"
              "下表的进程数 / 定价样本数分别取自各方法的实际输出。"
              "`cpu-control` 表示保守 CPU 路由的实测成本；当 CPU/auto 小于 1，直接 CPU 较快。", ""]
    data, cold = [], []
    for r in final:
        point = shape(r)
        methods = [summary[point,m] for m in (CPU,AUTO,REUSE)]
        data.append((*point,r["decision"],r["functional_status"],r["performance_status"],
                     *(f"{m['processes']}/{m['samples']}" for m in methods),
                     number(r["one_shot_speedup"]),number(r["reuse_speedup"])))
        if point in ((256,32),(256,64),TARGET):
            for m in methods:
                cold.append((*point,m["method"],m["first_processes"],number(m["init_median_ms"]),
                             number(m["first_median_ms"]),number(m["init_plus_first_median_ms"]),
                             number(m["init_plus_first_p95_ms"])))
    lines += table(("N","batch","实际","功能","性能","CPU 进程/样本","一次性进程/样本","复用进程/样本",
                    "CPU/一次性","CPU/复用"),data)
    lines += ["","### 初始化与首次调用", "",
              "首次调用取每个进程的第一次预热定价，构造成本按同一进程加入首次调用后再汇总。"
              "稳态仍计入每次定价的全部工作区申请、传输、同步和释放。", ""]
    lines += table(("N","batch","方法","进程","初始化中位 ms","首次调用中位 ms",
                    "合计中位 ms","合计 P95 ms"),cold)
    relevant = [r for r in read(path/"rounds.csv") if r["stage"]=="final" and shape(r)==TARGET]
    lines += ["","### 目标格逐轮表现", ""]
    data = []
    for m in (CPU,AUTO,REUSE):
        overall = summary[TARGET,m]
        rs = sorted((r for r in relevant if r["method"]==m), key=lambda r:int(r["round"]))
        ratios = [float(r["cpu_speedup"]) for r in rs]
        data.append((m,latency(overall),number(overall["cpu_speedup"]),
                     "、".join(number(x) for x in ratios),f"{sum(x>=5 for x in ratios)}/{len(rs)}"))
    lines += table(("入口","总体中位 / P95 ms","总体 CPU 加速","各轮 CPU 加速","达到 5 倍的轮次"),data)
    lines += ["", f"[发布校准表](admission/calibration.csv) · [逐轮中位数与 P95](admission/{release}/rounds.csv)"
              f" · [过程样本](admission/{release}/samples.csv) · [各轮遥测](admission/{release}/telemetry.csv)"]
    return lines


def verification(folder):
    base = folder/"admission"
    log = (base/"ctest.txt").read_text(encoding="utf-8")
    match = re.search(r"([\d.]+)% tests passed, (\d+) tests failed out of (\d+)", log)
    if not match:
        raise ValueError("missing CTest completion record")
    conv = read(base/"convergence.csv")
    errors = [float(r[k]) for r in conv for k in
              ("abs_gpu_rolling_minus_cpu_same_n","abs_gpu_values256_minus_cpu_same_n") if r[k]]
    max_envelope = max(float(r["abs_diff_to_archived_16384"])/float(r["regression_envelope"]) for r in conv)
    return ["## 数值与环境覆盖", "",
            f"CUDA 构建 CTest 共 {match[3]} 项，失败 {match[2]} 项。固定案例收敛检查共 {len(conv)} 行，"
            f"通过 {sum(r['passed']=='1' for r in conv)} 行。同 N CPU/GPU 最大绝对差为 {max(errors):.4g}。"
            f"与归档 16384 步数值参考的偏差最大占对应案例回归包络的 {max_envelope:.1%}；"
            "回归包络允许奇偶层波动。对现价、执行价的单调性在其他参数固定时检查。"
            "[测试日志](admission/ctest.txt) · [收敛与参考稳定性](admission/convergence.csv)", "",
            "第二类 GPU 架构、WDDM 调试接口上的 Compute Sanitizer、可靠的进程显存峰值和 profiling 文件独立备份"
            "仍为外部待办。本轮沿用已记录的环境限制。供电模式在阶段起止采集，各轮设备遥测独立存档，"
            "慢轮的具体成因尚未确定。[上一轮环境记录](../repro-20261201/diagnostics/limits.md)"]


def render(folder):
    folder = Path(folder)
    meta = json.loads((folder/"admission/manifest.json").read_text(encoding="utf-8"))
    if not meta.get("release"):
        raise ValueError("admission has no completed release; use the per-revision records")
    lines = ["# 美式期权 auto 性能修正与独立验收", "",
             "校准仅覆盖实测的精确 (N,batch) 和有序合约序列。序号 i 从零起，执行价 100、期限 1 年、"
             "利率 0.04，现价 90+i%21，股息率 0.01×(i%4)，波动率 0.18+0.01×(i%5)，"
             "偶数序号看跌、奇数序号看涨，均为美式。域外走 CPU rolling。"
             "本机、构建和协议指纹见[测量清单](admission/manifest.json)。", "",
             f"测量配置 `{meta['profile']}`，提名数据 SHA256 `{meta['source_sha256']}`。"
             "[代码版本、硬件与构建参数](admission/environment.txt)"]
    if (folder/"toolchain.txt").is_file():
        lines[-1] += " · [工具链版本](toolchain.txt)"
    for section in (comparison(folder), admission(folder,meta), lifecycle(folder), verification(folder)):
        lines += ["", *section]
    if (folder/"cpu-checks.txt").is_file():
        cpu_log = (folder/"cpu-checks.txt").read_text(encoding="utf-8")
        cpu = re.search(r"100% tests passed, 0 tests failed out of (\d+)", cpu_log)
        python = re.search(r"Ran (\d+) tests in .*?\n\nOK",cpu_log)
        if not cpu or not python: raise ValueError("incomplete CPU-only test log")
        lines += ["",f"独立 CPU-only 构建通过 {cpu[1]} 项 CTest，Python 策略与报告回归通过 {python[1]} 项。"
                  "[CPU 检查](cpu-checks.txt) · [CPU 收敛](cpu-convergence.csv)"]
    if (folder/"identity-check.txt").is_file():
        lines += ["", "隔离构建回归逐项修改文档、策略、负载、定时协议和选择器源码，验证旧表的实际选路原因。"
                  "[版本失效检查](identity-check.txt)"]
    if (folder/"quick-integration.txt").is_file():
        lines += ["", "完整入口的 quick 配置另在新目录运行。[集成检查日志](quick-integration.txt)"]
        if (folder/"quick/REPORT.md").exists():
            lines[-1] += " · [quick 报告及原始数据](quick/REPORT.md)"
    result = folder/"REPORT.md"
    tmp = result.with_suffix(".md.tmp")
    tmp.write_text("\n".join(lines)+"\n", encoding="utf-8")
    tmp.replace(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    render(parser.parse_args().folder)
