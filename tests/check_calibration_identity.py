"""Build a small isolated CPU checkout and exercise CMake's automatic invalidation."""
import csv
import io
from pathlib import Path
import shutil
import subprocess
import tempfile


def command(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True).stdout


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="crr-identity-") as name:
        work = Path(name)
        src, build = work/"src", work/"build"
        src.mkdir()
        for folder in ("include","src","bench","tests"):
            shutil.copytree(root/folder,src/folder,ignore=shutil.ignore_patterns("__pycache__"))
        for filename in ("CMakeLists.txt","README.md"):
            shutil.copyfile(root/filename,src/filename)
        command("cmake","-S",src,"-B",build,"-DCRR_ENABLE_CUDA=OFF","-DCMAKE_BUILD_TYPE=Release")
        exe = build/"crr_bench"
        table = work/"calibration.csv"
        def rebuild():
            command("cmake","--build",build,"--target","crr_bench","--parallel","2")
            return command(exe,"--fingerprint").strip()
        identity = rebuild()
        for filename in ("README.md","bench/auto_policy.py","include/crr_workload.hpp",
                         "bench/benchmark.cpp","src/auto.cpp"):
            table.write_text(f"CRR_CALIBRATION_V2\n{identity}\nsteps,batch,method\n16,1,cpu-rolling\n")
            source = src/filename
            with source.open("a") as f:
                f.write("\n" + ("//" if source.suffix in (".hpp",".cpp") else "#") + " identity test\n")
            changed = rebuild()
            same = filename=="README.md"
            if (identity==changed)!=same:
                raise RuntimeError(f"unexpected fingerprint for {filename}")
            row, = csv.DictReader(io.StringIO(command(exe,"auto","16","1","1","1",table)))
            expected = "calibrated-cpu" if same else "stale-calibration"
            if row["selection_reason"]!=expected or row["actual_method"]!="cpu-rolling":
                raise RuntimeError(f"{filename}: {row['selection_reason']}")
            print(f"{filename}: {expected}",flush=True)
            identity = changed


if __name__ == "__main__":
    main()
