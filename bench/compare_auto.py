"""Interleaved, uninstrumented V1/V2 comparison with the same-round CPU control."""
import argparse
import csv
import io
from pathlib import Path
import shlex
import statistics
import subprocess

from auto_study import sha
from study import append_row, clean, fingerprint, groups, now, p95, snapshot, write_table


def compare(old, new, old_table, new_table, out):
    if out.exists() and any(out.iterdir()): raise ValueError("choose a new comparison directory")
    out.mkdir(parents=True,exist_ok=True)
    context = []
    for binary,table in ((old,old_table),(new,new_table)):
        identity = fingerprint(binary)
        if table.read_text().splitlines()[1]!=identity: raise ValueError("comparison table/build mismatch")
        context.extend([f"{binary} {sha(binary)}",f"{table} {sha(table)}",identity])
    (out/"inputs.txt").write_text("\n".join(context)+"\n")
    samples = []
    for n,b in ((256,64),(1024,1024),(256,32)):
        runs = (("cpu",new,"cpu-rolling",None),("v1",old,"auto",old_table),
                ("v2",new,"auto",new_table),("context",new,"auto-reuse",new_table))
        for k in range(4):
            order = runs[k:]+runs[:k]
            snapshot(out,f"{n}-{b}-{k+1}","before-round")
            for label,exe,method,table in order:
                run_id = f"compare-{n}-{b}-{k+1}-{label}"
                cmd = [str(exe.resolve()),method,str(n),str(b),"2","7"]
                if table: cmd.append(str(table))
                p = subprocess.run(cmd,capture_output=True,text=True)
                append_row(out/"commands.csv",dict(utc=now(),run_id=run_id,command=clean(shlex.join(cmd)),
                                                   exit_code=p.returncode))
                block = list(csv.DictReader(io.StringIO(p.stdout)))
                if p.returncode or len(block)!=7:
                    (out/"failure.txt").write_text(clean(p.stdout+p.stderr))
                    raise RuntimeError(run_id)
                for i,r in enumerate(block,1):
                    if (int(r["rep"])!=i or int(r["steps"])!=n or int(r["batch"])!=b or
                            not 0<=float(r["max_abs_error"])<=1e-8):
                        raise ValueError(f"bad sample {run_id}/{i}")
                    row = dict(version=label,round=k+1,run_id=run_id,**r)
                    row.setdefault("init_ms","")
                    row.setdefault("first_call_ms","")
                    append_row(out/"samples.csv",row)
                    samples.append(row)
            snapshot(out,f"{n}-{b}-{k+1}","after-round")
    for file,keys in (("summary.csv",("steps","batch","version")),
                      ("rounds.csv",("steps","batch","version","round"))):
        rows = []
        for key,block in groups(samples,keys).items():
            ms = [float(r["e2e_ms"]) for r in block]
            rows.append(dict(zip(keys,key),actual=block[0]["actual_method"],reason=block[0]["selection_reason"],
                             samples=len(ms),median_ms=statistics.median(ms),p95_ms=p95(ms)))
        write_table(out/file,rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("old","new","old_table","new_table","out"): p.add_argument(name,type=Path)
    compare(**vars(p.parse_args()))
