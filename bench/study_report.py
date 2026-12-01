"""Offline figures and Markdown from the raw CRR study samples."""
import json
import platform
from pathlib import Path
import statistics
from collections import defaultdict
from importlib import metadata

from study import BATCHES, CPU, FUSED, METHODS, ROLL, TARGET, groups, p95, read_table


def median(rows, field="e2e_ms"):
    return statistics.median(float(r[field]) for r in rows)


def measured_cells(raw):
    shape = defaultdict(dict)
    for (n,b,m),rows in groups(raw,["steps","batch","method"]).items():
        if m in METHODS:
            shape[int(n),int(b)][m] = rows
    return shape


def best(cell):
    # If the fused request used its fallback, quote the explicitly measured original.
    return min((m for m in (ROLL,FUSED) if not (m==FUSED and any(int(r["fallback"]) for r in cell[m]))),
               key=lambda m:median(cell[m]))


def crossing(shape, n):
    cells = sorted((b,d) for (steps,b),d in shape.items() if n==steps)
    points = []
    for b,d in cells:
        m = best(d)
        speed = median(d[CPU])/median(d[m])
        cpu = groups(d[CPU],["round"])
        gpu = groups(d[m],["round"])
        ratios = [median(cpu[k])/median(gpu[k]) for k in cpu]
        points.append((b,speed, len(ratios)>1 and (all(x>1 for x in ratios) or all(x<=1 for x in ratios))))
    changes = [(a[0],b[0],"CPU→GPU" if a[1]<=1 else "GPU→CPU")
               for a,b in zip(points,points[1:]) if (a[1]<=1)!=(b[1]<=1)]
    if changes:
        result = "、".join(f"{a}–{b} ({typ})" for a,b,typ in changes)
        if len(changes)>1 or changes[0][2]=="GPU→CPU":
            result += "，存在反向交界"
    else:
        result = "实测范围均为 " + ("GPU 较快" if points[0][1]>1 else "CPU 较快") + "，未观测交界"
    unclear = [str(b) for b,s,agree in points if not agree or .95<s<1.05]
    return result, ", ".join(str(x[0]) for x in points), ", ".join(unclear) if unclear else "—"


def figures(folder, shape, target, rounds):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import TwoSlopeNorm
    import numpy as np
    versions=["Python " + platform.python_version(), "backend " + matplotlib.get_backend()]
    for name in ("numpy","matplotlib","contourpy","cycler","fonttools","kiwisolver",
                 "packaging","pillow","pyparsing","python-dateutil","six"):
        try:
            versions.append(name+" "+metadata.version(name))
        except metadata.PackageNotFoundError:
            versions.append(name+" version unavailable")
    (folder/"plot-environment.txt").write_text("\n".join(versions)+"\n")

    plt.rcParams.update({"font.size":10,"figure.dpi":130, "savefig.dpi":140,
                         "axes.spines.top":False,"axes.spines.right":False})
    ns=sorted({n for n,_ in shape})
    bs=sorted(set(BATCHES) | {b for _,b in shape})
    speed=np.full((len(ns),len(bs)),np.nan)
    for (n,b),cell in shape.items():
        speed[ns.index(n),bs.index(b)] = median(cell[CPU])/median(cell[best(cell)])
    fig,ax=plt.subplots(figsize=(10,max(3.4,.53*len(ns)+1.7)),layout="constrained")
    cmap=plt.get_cmap("RdBu").copy()
    cmap.set_bad("#e6e6e6")
    norm=TwoSlopeNorm(vmin=min(float(np.nanmin(speed)),.9),vcenter=1,
                      vmax=max(float(np.nanmax(speed)),1.1))
    heat=ax.imshow(speed,cmap=cmap,norm=norm,aspect="auto")
    for i in range(len(ns)):
        for j in range(len(bs)):
            val=speed[i,j]
            if np.isfinite(val):
                color="white" if norm(val)<.15 or norm(val)>.85 else "black"
                ax.text(j,i,f"{val:.2f}",ha="center",va="center",color=color)
    ax.set(xticks=range(len(bs)),xticklabels=bs,yticks=range(len(ns)),yticklabels=ns,
           xlabel="Contracts per batch",ylabel="CRR steps",title="CPU rolling / fastest measured GPU median (gray = unmeasured)")
    fig.colorbar(heat,ax=ax,label="Speedup (×)")
    fig.savefig(folder/"speedup.png"); plt.close(fig)

    fig,ax=plt.subplots(figsize=(9,4.8),layout="constrained")
    # For each N, display the largest observed batch. Both methods use exactly that shape.
    selections=[(n,max(b for steps,b in shape if steps==n)) for n in ns]
    x=np.arange(len(selections)); bar=.24
    for i,(method,label) in enumerate(((CPU,"CPU work arrays"),(ROLL,"GPU rolling cudaMalloc"),(FUSED,"GPU values256 cudaMalloc"))):
        key="workspace_bytes" if method==CPU else "device_allocated_bytes"
        y=[int(shape[key_shape][method][0][key])/1024 for key_shape in selections]
        ax.bar(x+(i-1)*bar,y,bar,label=label)
    ax.set(yscale="log",ylabel="Explicit size (KiB, log scale)",xticks=x,
           xticklabels=[f"{n}\n{b}" for n,b in selections],xlabel="Steps / contracts per batch",
           title="CPU working arrays and explicit device allocations")
    ax.legend(ncols=3,fontsize=9)
    fig.savefig(folder/"memory.png"); plt.close(fig)

    fig,ax=plt.subplots(figsize=(9,4.7),layout="constrained")
    for method,color in zip(METHODS,("#5a6675","#b95624","#167769")):
        r=[v for v in rounds if v["stage"]=="target" and v["method"]==method]
        x=np.array([int(v["round"]) for v in r])
        mid=np.array([float(v["median_ms"]) for v in r])
        low=np.array([float(v["min_ms"]) for v in r])
        high=np.array([float(v["p95_ms"]) for v in r])
        ax.plot(x,mid,marker="o",label=method,color=color)
        ax.fill_between(x,low,high,color=color,alpha=.15)
    ax.set(xlabel="Independent process round",ylabel="End-to-end latency (ms)",
           title="N=1024, batch=1024 · median and min–P95 by round")
    ax.set_xticks(sorted({int(r["round"]) for r in target})); ax.legend(ncols=3)
    fig.savefig(folder/"target-latency.png"); plt.close(fig)


def render(folder):
    folder = Path(folder)
    raw=read_table(folder/"samples.csv")
    shape=measured_cells(raw); target=shape[TARGET]; all_target=sum(target.values(),[])
    admission = folder/"admission"/"manifest.json"
    rounds=read_table(folder/"rounds.csv")
    session=json.loads((folder/"session.json").read_text())
    figures(folder,shape,all_target,rounds)
    environment=(folder/"environment.txt").read_text().splitlines()
    commit=next((line.removeprefix("Source commit ") for line in environment
                 if line.startswith("Source commit ")),"unknown")
    gpu=next((line.removeprefix("GPU ") for line in environment if line.startswith("GPU ")),"unknown")
    lines=["# GPU 美式期权复现实验", "",
           f"配置 `{session['profile']}`，显式测量提交 `{commit}`。设备、驱动与显存为 {gpu}。"
           f"可执行文件 SHA256 为 `{session['binary_sha256']}`。[测量环境和编译参数](environment.txt) · [绘图环境](plot-environment.txt)",
           "", "目标负载每次定价含分配、参数准备、传输、同步和临时工作区释放。"
           "表中加速比取同轮单线程 CPU rolling 与相同输入 GPU 的主机端到端耗时中位数之比。",
           "", "## 目标负载", "", "N=1024，batch=1024，各轮采用独立进程、交错顺序。各组样本均经同 N 双精度 CPU 参考复核。",
           "", "| 方法 | 样本 | 中位 ms | P95 ms | 最小–最大 ms | 份/s | CPU 加速 | 最大绝对差 |",
           "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    cpu=median(target[CPU])
    for m in METHODS:
        t=[float(r["e2e_ms"]) for r in target[m]]; med=statistics.median(t)
        err=max(float(r["max_abs_error"]) for r in target[m])
        lines.append(f"| {m} | {len(t)} | {med:.3f} | {p95(t):.3f} | {min(t):.3f}–{max(t):.3f} | "
                     f"{1024000/med:,.0f} | {cpu/med:.3f}× | {err:.3g} |")
    lines += ["","![独立进程目标负载时延](target-latency.png)","",
              "P95 采用最近秩法，曲线阴影为每轮实测最小值至 P95。"
              "[各轮中位数、P95、样本数](rounds.csv) · [全部汇总](summary.csv) · [未经剔除的逐次测量](samples.csv)",
              "", "## CPU/GPU 交界与覆盖范围","",
              "热力图各格取 CPU 与该格较快的实测 GPU 路径之比。融合请求触发回退时，该格采用显式 GPU rolling 耗时。颜色分界为 1，灰格未测。"
              "交界区间仅由相邻的已测 batch 框定。接近 1（比值 0.95–1.05）或各轮胜负不稳定的格点另列。"
              "独立校准采用更保守的规则：GPU 在所有轮中均快于 CPU 且总体至少快 5%，"
              "才在该精确格点启用最快的合格 GPU 方法。运行时回退的候选不参加择优。",
              "", "![CPU/GPU 实测加速矩阵](speedup.png)", "",
              "| N | 实测 batch | CPU/GPU 中位数交界 | 样本不足、近似平手或跨轮不一致 |","| ---: | --- | --- | --- |"]
    for n in sorted({n for n,_ in shape}):
        interval,observed,unsure=crossing(shape,n)
        lines.append(f"| {n} | {observed} | {interval} | {unsure} |")
        print(f"N={n} · {interval} · 近似平手、样本不足或跨轮不一致的 batch: {unsure}")
    lines += ["","## 共享内存边界和分配","", "![显式数组与分配](memory.png)","",
              "CPU 工作数组一次覆盖一份合约。GPU cudaMalloc 总量包括合约参数和全局数组，"
              "每块动态共享内存另记。上下文、驱动和分配器还会占用显存，进程显存峰值单列为未测量。",
              "", "| N | batch | 请求 | 实际 | 中位 ms | fallback | 共享 B/block | 工作数组 B | cudaMalloc B |",
              "| ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    found=False
    for r in read_table(folder/"summary.csv"):
        if r["stage"]=="boundary":
            found=True
            lines.append(f"| {r['steps']} | {r['batch']} | {r['method']} | {r['actual_method']} | "
                         f"{float(r['median_ms']):.3f} | {r['fallback']} | {r['shared_bytes']} | "
                         f"{r['workspace_bytes']} | {r['device_allocated_bytes']} |")
    if not found: lines.append("| — | — | quick 未测边界 | — | — | — | — | — | — |")
    if found:
        last=session["last_fused_step"]
        lines += ["",f"在本机，共享内存容量允许 `gpu-values256` 融合到 N={last}。"
                      f"下表在同一 batch 对比 N={last} 和 N={last+1} 的中位数（后者除以前者）。","",
                  "| batch | cpu-rolling 比值 | gpu-rolling 比值 | gpu-values256 请求比值 |",
                  "| ---: | ---: | ---: | ---: |"]
        for b in sorted(b for n,b in shape if n==last and (last+1,b) in shape):
            ratio=[median(shape[last+1,b][m])/median(shape[last,b][m]) for m in METHODS]
            lines.append(f"| {b} | {ratio[0]:.3f}× | {ratio[1]:.3f}× | {ratio[2]:.3f}× |")
        lines += ["","跨界时只增加一步，融合请求由单块内全部反推切换到逐层发射和全局行缓冲。"
                  "CPU 与显式 GPU rolling 的两侧比值可用来观察同时段波动。"
                  "如需扩大共享路径覆盖，可另外评测分段反推，使每段所需共享行落在设备容量内。本轮只测现有路径。"]
    lines += ["","完整树的三角节点、股价表及合约参数在运行前估算。只运行 (256,1) 对照，"
              "其他规模的内存预算与跳过原因逐格存档。[完整树计划](full-tree-plan.csv)",
              "", "## 计时边界与供电","","主机使用 steady_clock 包住完整定价调用。CUDA 事件覆盖设备阶段，"
              "定价调用返回前等待结束事件并取回输出。按同一原始行比较两种计时，不以两个中位数之差代替单次异常。",
              "", "| 数据集 | GPU 行 | event > e2e | 最大超出 ms |", "| --- | ---: | ---: | ---: |"]
    for stage,rows in (("本轮显式矩阵",raw),("本轮自动验证", read_table(folder/"auto-samples.csv") if (folder/"auto-samples.csv").exists() else []),
                       ("上轮筛选",read_table(Path("results/fusion/screen/samples.csv")))):
        gpu=[r for r in rows if r["device_ms"]]
        delta=[float(r["device_ms"])-float(r["e2e_ms"]) for r in gpu]
        lines.append(f"| {stage} | {len(gpu)} | {sum(x>0 for x in delta)} | {max([0,*delta]):.3f} |")
    lines += ["","全部原始行保留。事件与主机计时差值本身无法识别成因。", ""]
    if (folder/"diagnostics/timing.md").exists(): lines.append("[计时源与独立复核](diagnostics/timing.md)")
    telemetry=read_table(folder/"telemetry.csv")
    lines += ["","采集窗口位于独立进程之前和结束后。快照覆盖空闲及过渡状态；计算进程统计仅代表驱动可见进程。",""]
    for key,unit in (("temperature.gpu","°C"),("clocks.current.sm","MHz"),("clocks.current.memory","MHz"),
                     ("power.draw","W"),("utilization.gpu","%"),("visible_compute_processes","个可见计算进程")):
        vals=[]
        for r in telemetry:
            try: vals.append(float(r[key]))
            except (ValueError,KeyError): pass
        lines.append(f"- {key}：{min(vals):g}–{max(vals):g} {unit}" if vals else f"- {key}：未提供")
    lines += ["", f"阶段开始供电及计划 `{session['power_start'].replace(chr(10),' / ')}`，"
                     f"阶段结束 `{session.get('power_end','未记录').replace(chr(10),' / ')}`。"
                     "[逐次遥测](telemetry.csv) · [环境与编译参数](environment.txt) · [实际命令](commands.csv)"]
    convergence=folder/"convergence.csv"
    if convergence.exists():
        conv=read_table(convergence)
        if conv:
            lines += ["","## 美式离散收敛与实现一致性","",
                      f"{len(set(r['case'] for r in conv))} 组参数，共 {len(conv)} 行。高步数价格是数值参考。"
                      "同 N CPU/GPU 比较用于验证不同实现，改变 N 后与数值参考的差异用于观察树离散误差。",
                      "", "| 指标 | 最大绝对值 |", "| --- | ---: |"]
            for k in ("abs_gpu_rolling_minus_cpu_same_n","abs_gpu_values256_minus_cpu_same_n",
                      "reference_double_abs_change","reference_parity_abs_change"):
                values=[abs(float(r[k])) for r in conv if r.get(k)]
                if values: lines.append(f"| {k} | {max(values):.7g} |")
            sizes=sorted({int(row["steps"]) for row in conv})
            for n in (sizes[0],sizes[-1]):
                val=max(float(r["abs_diff_to_numerical_reference"]) for r in conv if int(r["steps"])==n)
                lines.append(f"| N={n} 与高步数参考的差 | {val:.7g} |")
            lines += ["","[逐合约参数、参考稳定性与价格](convergence.csv)"]
    lines += ["","## 自动选择复核",""]
    if (folder/"auto-samples.csv").exists():
        auto_raw=read_table(folder/"auto-samples.csv")
        auto=groups(auto_raw,["stage","steps","batch","method"])
        lines += ["| 场景 | N | batch | 请求 | 实际 | 选择原因 | 样本 | 中位 ms | P95 ms |",
                  "| --- | ---: | ---: | --- | --- | --- | ---: | ---: | ---: |"]
        for (stage,n,b,m),rows in auto.items():
            lines.append(f"| {stage} | {n} | {b} | {m} | {rows[0]['actual_method']} | "
                         f"{rows[0]['selection_reason']} | {len(rows)} | {median(rows):.4f} | "
                         f"{p95([float(r['e2e_ms']) for r in rows]):.4f} |")
        lines += ["","计入每次选择的端到端开销。各方法在独立进程测量，"
                  "总体中位数的差同时包含进程之间波动。[auto 与同轮对照](auto-samples.csv)",""]
        for (stage,n,b),block in groups(auto_raw,["stage","steps","batch"]).items():
            if stage != "auto-validation":
                continue
            by=groups(block,["method"])
            used=by[("auto",)][0]["actual_method"]
            automatic=median(by[("auto",)])
            delta=automatic-median(by[(used,)])
            lines.append(f"- N={n}、batch={b} 选用 {used}，同轮 CPU/auto 为 "
                         f"{median(by[(CPU,)])/automatic:.3f}×。auto 中位数减显式 {used} 中位数为 {delta:+.4f} ms。")
    else:
        lines.append("auto 验证阶段待运行。")
    lines += ["","## 执行清单","", "| 项目 | 状态 | 记录 |","| --- | --- | --- |"]
    for r in read_table(folder/"status.csv"): lines.append(f"| {r['item']} | {r['status']} | {r['detail']} |")
    lines += ["| 非小规模完整树 | 跳过 | [内存估算和各配置决策](full-tree-plan.csv) |",
              "| 进程显存峰值 | 未测量 | 驱动快照按设备汇总，无法可靠重建单进程峰值 |"]
    if (folder/"diagnostics/limits.md").exists():
        lines.append("| Sanitizer、第二 GPU 环境与其他限制 | 见实测状态 | [诊断说明](diagnostics/limits.md) |")
    if (folder/"diagnostics/profile-archive.csv").exists():
        lines.append("| 大型报告位置、字节数、校验值与备份状态 | 已登记 | [原始文件清单](diagnostics/profile-archive.csv) |")
    if admission.exists():
        release=json.loads(admission.read_text())["release"]
        lines = [line.replace("独立校准采用更保守的规则", "显式提名采用以下规则")
                 .replace("才在该精确格点启用最快的合格 GPU 方法", "才将该格点较快的 GPU 方法送入准入实验")
                 for line in lines]
        lines += ["",f"V2 校准表已通过完整 auto 与复用 auto 的独立复核。[逐格准入和冻结后的验收](admission/{release}/REPORT.md)"]
    lines += ["","[校准表](calibration.csv) · [测量会话标识](session.json)"]
    (folder/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
