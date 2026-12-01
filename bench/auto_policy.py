"""Gate GPU selection on the measured public auto paths and report offline."""
import argparse
import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path

from study import CPU, FUSED, ROLL, p95


AUTO = "auto"
REUSE = "auto-reuse"
REQUIRED = (CPU, AUTO, REUSE)
MARGIN = 1.05


def latency(rows):
    values = [float(row["e2e_ms"]) for row in rows]
    return statistics.median(values), p95(values)


def _check(rows, expected, stage, rounds, reps, prior_ids):
    if rounds < 2 or reps < 1:
        raise ValueError("at least two independent rounds and one sample per process required")
    if len({(int(r["steps"]), int(r["batch"])) for r in rows}) != 1:
        raise ValueError("mixed shapes")
    processes = {}
    repetitions = defaultdict(set)
    for r in rows:
        method = r["method"]
        if method not in (*REQUIRED, ROLL, FUSED):
            raise ValueError(f"unexpected method {method}")
        k, rep = int(r["round"]), int(r["rep"])
        if r["stage"] != stage or not 1 <= k <= rounds or not 1 <= rep <= reps:
            raise ValueError("sample outside planned stage, round or repetition")
        process = str(r["run_id"])
        if not process or process in prior_ids:
            raise ValueError("missing process ID or process reused from earlier evidence")
        key = (method, k)
        if processes.setdefault(process, key) != key:
            raise ValueError("a process contributed to multiple methods or rounds")
        if rep in repetitions[key]:
            raise ValueError("repeated sample in one process round")
        repetitions[key].add(rep)
        t, err = float(r["e2e_ms"]), float(r["max_abs_error"])
        if not math.isfinite(t) or t <= 0 or not 0 <= err <= 1e-8:
            raise ValueError(f"invalid timing or price error in {process}")
        if method in (AUTO, REUSE):
            reason = "calibrated-cpu" if expected == CPU else "calibrated"
            if r["actual_method"] != expected or r["selection_reason"] != reason:
                raise ValueError(f"unexpected auto route {r['actual_method']}/{r['selection_reason']}")
        elif r["actual_method"] != method or r["selection_reason"] != "explicit":
            raise ValueError(f"unexpected explicit route for {method}")
        if int(r["fallback"]) != 0:
            raise ValueError(f"unexpected resource fallback in {process}")
    methods = {m for m, _ in repetitions}
    if not set(REQUIRED) <= methods:
        raise ValueError("missing cpu-rolling, auto or auto-reuse control")
    if len(processes) != len(methods) * rounds:
        raise ValueError("need exactly one independent process per method per round")
    if any(len(repetitions[m, k]) != reps for m in methods for k in range(1, rounds + 1)):
        raise ValueError("incomplete process round")


def assess(rows, expected, *, stage, rounds, reps, prior_run_ids=()):
    """Evaluate a single exact shape. The final stage always keeps the frozen method."""
    if stage not in ("selection", "final") or expected not in (CPU, ROLL, FUSED):
        raise ValueError("invalid planned stage or expected route")
    rows = list(rows)
    outcome = dict(functional_status="unmeasured", performance_status="unmeasured",
                   decision=CPU if stage == "selection" else expected,
                   reason="no samples", one_shot_speedup="", reuse_speedup="", min_round_speedup="")
    if not rows:
        return outcome
    try:
        _check(rows, expected, stage, int(rounds), int(reps), set(prior_run_ids))
    except (KeyError, TypeError, ValueError) as exc:
        outcome.update(functional_status="failed", performance_status="invalid", reason=str(exc))
        return outcome

    samples = defaultdict(list)
    for row in rows:
        samples[row["method"], 0].append(row)
        samples[row["method"], int(row["round"])].append(row)
    def ratio(method, k):
        return latency(samples[CPU, k])[0] / latency(samples[method, k])[0]

    one_shot, reuse = ratio(AUTO, 0), ratio(REUSE, 0)
    worst = min(ratio(m, k) for m in (AUTO, REUSE) for k in range(1, int(rounds) + 1))
    outcome.update(functional_status="passed", one_shot_speedup=one_shot,
                   reuse_speedup=reuse, min_round_speedup=worst)
    if expected == CPU:
        slower = ", ".join(name for name, speed in ((AUTO, one_shot), (REUSE, reuse)) if speed < 1)
        detail = f"{slower} slower than explicit CPU" if slower else "both medians at or below CPU time"
        outcome.update(performance_status="cpu-control", reason=detail)
    elif min(one_shot, reuse) <= 1:
        outcome.update(performance_status="slower", reason="an auto median did not beat explicit CPU")
    elif min(one_shot, reuse) < MARGIN or worst <= 1:
        outcome.update(performance_status="uncertain", reason="margin or round consistency insufficient")
    else:
        outcome.update(performance_status="accepted", reason="both auto paths met margin and won every round",
                       decision=expected)
    return outcome


def _read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _write(path, keys, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _prior(folder):
    manifest = folder / "prior-samples.txt"
    sources = manifest.read_text(encoding="utf-8").splitlines() if manifest.exists() else []
    ids, admitted = set(), {}
    for source in sources:
        if source.strip():
            path = folder / source.strip()
            rows = _read(path)
            cells = defaultdict(list)
            for r in rows:
                cells[r["stage"], int(r["steps"]), int(r["batch"])].append(r)
            plan = _read(path.parent / "plan.csv")
            for stage in ("selection", "final"):
                stage_ids = set()
                for p in plan:
                    if p["stage"] != stage:
                        continue
                    shape = (int(p["steps"]), int(p["batch"]))
                    block = cells[(stage,) + shape]
                    result = assess(block, p["expected"], stage=stage, rounds=int(p["rounds"]),
                                    reps=int(p["reps"]), prior_run_ids=ids)
                    if stage == "selection":
                        admitted[shape] = result["decision"]
                    elif result["performance_status"] != "accepted":
                        admitted[shape] = CPU
                    stage_ids.update(r["run_id"] for r in block)
                ids.update(stage_ids)
            ids.update(r["run_id"] for r in rows)
    return ids, admitted, [name.strip() for name in sources if name.strip()]


def _startup(block):
    # The CLI emits first_call_ms and init_ms once per process, on rep 1.
    first = [r for r in block if r.get("first_call_ms") not in (None, "")]
    init = [float(r["init_ms"]) for r in first if r.get("init_ms") not in (None, "")]
    calls = [float(r["first_call_ms"]) for r in first]
    total = [float(r.get("init_ms") or 0) + float(r["first_call_ms"]) for r in first]
    def center(values):
        return statistics.median(values) if values else ""
    return dict(first_processes=len(first), init_median_ms=center(init), first_median_ms=center(calls),
                init_plus_first_median_ms=center(total), init_plus_first_p95_ms=p95(total) if total else "")


def render(folder):
    """Rebuild summary CSVs and Markdown without executing a benchmark or changing a table."""
    folder = Path(folder)
    plans = _read(folder / "plan.csv")
    raw = _read(folder / "samples.csv") if (folder / "samples.csv").exists() else []
    previous, calibrated, sources = _prior(folder)
    cell_rows = defaultdict(list)
    process_keys = defaultdict(set)
    for r in raw:
        key = (r["stage"], int(r["steps"]), int(r["batch"]))
        cell_rows[key].append(r)
        process_keys[r["run_id"]].add((*key, r["round"], r["method"]))
    conflicts = {proc for proc, keys in process_keys.items() if len(keys) != 1}
    selection_ids = {r["run_id"] for r in raw if r["stage"] == "selection"}
    plan_keys = [(p["stage"], int(p["steps"]), int(p["batch"])) for p in plans]
    issues = []
    if not plans or len(set(plan_keys)) != len(plans):
        issues.append("empty plan or duplicate planned stage/shape")
    if set(cell_rows) - set(plan_keys):
        issues.append("samples outside the experiment plan")
    commands = folder / "commands.csv"
    if commands.exists():
        for command in _read(commands):
            if str(command["exit_code"]) != "0":
                issues.append(f"failed command {command['run_id']}, exit {command['exit_code']}")
    outcomes = []
    summary, by_round = [], []
    for plan, key in zip(plans, plan_keys):
        stage, n, b = key
        rows = cell_rows[key]
        prior = previous | conflicts
        if stage == "final":
            prior |= selection_ids
        result = assess(rows, plan["expected"], stage=stage, rounds=int(plan["rounds"]),
                        reps=int(plan["reps"]), prior_run_ids=prior)
        outcomes.append(dict(stage=stage, steps=n, batch=b, expected=plan["expected"],
                             planned_rounds=plan["rounds"], planned_reps=plan["reps"], **result))
        buckets = defaultdict(list)
        for r in rows:
            buckets[r["method"], 0].append(r)
            buckets[r["method"], int(r["round"])].append(r)
        for (method, k), block in sorted(buckets.items()):
            try:
                median, tail = latency(block)
                cpu = latency(buckets[CPU, k])[0] if buckets.get((CPU, k)) else None
                speed = cpu / median if median > 0 and cpu else ""
            except (ValueError, OverflowError):
                median, tail, speed = "", "", ""
            actual = sorted({r["actual_method"] for r in block})
            entry = dict(stage=stage, steps=n, batch=b, method=method, actual_method="|".join(actual),
                         processes=len({r["run_id"] for r in block}), samples=len(block),
                         median_ms=median, p95_ms=tail, cpu_speedup=speed, **_startup(block))
            if k:
                by_round.append(dict(**entry, round=k))
            else:
                summary.append(entry)

    # If selection and final share a study, a revoked GPU candidate cannot be
    # restored by relabelling the final table. An explicitly safer CPU is valid.
    calibrated.update({(r["steps"], r["batch"]):r["decision"] for r in outcomes if r["stage"]=="selection"})
    for r in outcomes:
        shape = (r["steps"], r["batch"])
        if r["stage"]=="final" and r["expected"]!=CPU and r["expected"]!=calibrated.get(shape):
            r.update(functional_status="failed", performance_status="invalid",
                     reason="frozen GPU route was not admitted by selection")

    decision_keys = ("stage", "steps", "batch", "expected", "planned_rounds", "planned_reps",
                     "functional_status", "performance_status", "decision", "reason",
                     "one_shot_speedup", "reuse_speedup", "min_round_speedup")
    stats_keys = ("stage", "steps", "batch", "method", "actual_method", "processes",
                  "samples", "median_ms", "p95_ms", "cpu_speedup", "first_processes",
                  "init_median_ms", "first_median_ms", "init_plus_first_median_ms", "init_plus_first_p95_ms")
    _write(folder / "decisions.csv", decision_keys, outcomes)
    _write(folder / "summary.csv", stats_keys, summary)
    _write(folder / "rounds.csv", (*stats_keys, "round"), by_round)
    success = not issues and all(r["functional_status"] == "passed" and
        (r["stage"] != "final" or r["expected"] == CPU or r["performance_status"] == "accepted")
        for r in outcomes)
    _report(folder, success, issues, sources, outcomes, summary, by_round)
    return success


def _fmt(x):
    return f"{x:.3f}" if isinstance(x, (int, float)) and math.isfinite(x) else "—"


def _report(folder, success, issues, sources, decisions, summary, by_round):
    lines = ["# Auto 选路复核", "",
             "执行状态为 **" + ("完成" if success else "存在未完成或未通过项") + "**。",
             "功能列检查同 N 价格误差、预期实现、选路原因、回退标志和进程样本完整性。",
             "GPU 准入要求一次性调用和复用调用的总体 CPU 加速比分别至少为 1.05，且每个进程轮次均领先 CPU。"
             "CPU 控制格单列实测成本。CPU/auto 小于 1 表示对应路径比直接 CPU 慢，cpu-control 仅表示路由功能通过。"
             "校准阶段可撤销 GPU 推荐；最终阶段固定方法，性能反例留在验收记录中。",
             "", "## 选路决策", "",
             "| 阶段 | N | batch | 预期实现 | 选定/冻结方法 | 功能 | 性能 | CPU/完整 auto | CPU/复用 | 最低逐轮倍数 |",
             "|---|---:|---:|---|---|---|---|---:|---:|---:|"]
    for r in decisions:
        lines.append(f"| {r['stage']} | {r['steps']} | {r['batch']} | {r['expected']} | {r['decision']} | "
                     f"{r['functional_status']} | {r['performance_status']} | {_fmt(r['one_shot_speedup'])} | "
                     f"{_fmt(r['reuse_speedup'])} | {_fmt(r['min_round_speedup'])} |")
    if not any(r["stage"]=="final" for r in decisions):
        lines.extend(["", "本目录只含准入阶段，独立最终验收待执行。"])
    lines.extend(["", "## 最终验证的端到端时间", "",
                  "每行报告该方法实测进程数和样本数。同一进程内重复调用共享运行条件。"
                  "P95 取最近秩，各轮速度比用同轮 CPU 中位数作分母。", "",
                  "| N | batch | 方法 | 实际 | 进程 | 样本 | 中位 ms | P95 ms | CPU 加速 |",
                  "|---:|---:|---|---|---:|---:|---:|---:|---:|"])
    for r in summary:
        if r["stage"] == "final":
            lines.append(f"| {r['steps']} | {r['batch']} | {r['method']} | {r['actual_method']} | "
                         f"{r['processes']} | {r['samples']} | {_fmt(r['median_ms'])} | {_fmt(r['p95_ms'])} | "
                         f"{_fmt(r['cpu_speedup'])} |")
    highlights = [r for r in summary if r["stage"]=="final" and
                  (r["steps"],r["batch"]) in ((1024,1024),(256,64)) and r["first_processes"]]
    if highlights:
        lines.extend(["", "## 首次定价与上下文初始化", "",
                      "逐进程保留首次预热调用。复用路径在初始化完成后进行首次定价，合计按同一进程的两段时间求和，"
                      "再汇总跨进程中位数和 P95。原始输入生成、CPU 参考计算及进程启动在计时范围外。其余格点见汇总 CSV。", "",
                      "| N | batch | 方法 | 进程 | 初始化中位 ms | 首次调用中位 ms | 合计中位 ms | 合计 P95 ms |",
                      "|---:|---:|---|---:|---:|---:|---:|---:|"])
        for r in highlights:
            lines.append(f"| {r['steps']} | {r['batch']} | {r['method']} | {r['first_processes']} | "
                         f"{_fmt(r['init_median_ms'])} | {_fmt(r['first_median_ms'])} | "
                         f"{_fmt(r['init_plus_first_median_ms'])} | {_fmt(r['init_plus_first_p95_ms'])} |")
    for method in (AUTO, REUSE):
        target = [r for r in by_round if (r["stage"],r["steps"],r["batch"],r["method"]) ==
                  ("final",1024,1024,method) and isinstance(r["cpu_speedup"],float)]
        if target:
            hits = sum(r["cpu_speedup"] >= 5 for r in target)
            lines.extend(["", f"目标格 {method} 共 {len(target)} 轮，其中 {hits} 轮达到 5 倍。"])
    if issues:
        lines.extend(["", "## 执行异常", ""] + ["- " + issue for issue in issues])
    if sources:
        lines.extend(["", "此前数据单独保留，复验禁止沿用其进程样本。", ""] +
                     [f"- [原始样本]({s})" for s in sources])
    lines.extend(["", "[运行计划](plan.csv) · [全部原始样本](samples.csv) · "
                  "[功能与性能判据](decisions.csv) · [各轮中位数与 P95](rounds.csv) · "
                  "[各格总体统计](summary.csv)"])
    (folder / "REPORT.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    raise SystemExit(0 if render(parser.parse_args().folder) else 1)
