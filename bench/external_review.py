"""Prepare same-host calibration evidence or measure a separate process VRAM high-water mark."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class DeviceUnavailable(ValueError):
    pass


def device(binary):
    identity = subprocess.check_output([binary, "--fingerprint"], text=True).strip()
    match = re.search(r"\|uuid=([0-9a-fA-F]{32})\|", identity)
    if not match:
        raise DeviceUnavailable("pricing executable could not report a CUDA UUID: " + identity)
    try:
        smi = subprocess.check_output(["nvidia-smi", "-i", "0", "--query-gpu=uuid",
                                       "--format=csv,noheader"], stderr=subprocess.STDOUT,text=True,
                                      timeout=15).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise DeviceUnavailable("GPU inventory unavailable: " + str(exc)) from exc
    if smi.removeprefix("GPU-").replace("-", "").lower() != match[1].lower():
        raise ValueError("the CUDA pricing device and nvidia-smi physical GPU 0 must match for this runner")
    return identity, smi


def architecture_evidence(output):
    match = re.search(r"^[ \t]*Product Architecture[ \t]*:[ \t]*([^\r\n]*)", output, re.MULTILINE)
    family = match[1].strip() if match else ""
    name = family.casefold().removeprefix("nvidia ").strip()
    if name == "blackwell":
        comparison = "same family"
    elif name in {"kepler", "maxwell", "pascal", "volta", "turing", "ampere", "ada lovelace", "ada", "hopper"}:
        comparison = "different reported family"
    else:
        comparison = "awaiting product evidence"
    return {"reference":"Blackwell", "reported":family, "comparison":comparison}


def commands(profile, build, out):
    return [
        ["ctest", "--test-dir", str(build), "--output-on-failure"],
        [sys.executable, "bench/study.py", profile, str(build), str(out/"explicit"), "--phase", "measure"],
        [sys.executable, "bench/auto_study.py", profile, str(build),
         str(out/"explicit/samples.csv"), str(out/"admission")],
    ]


def sys_value(path):
    try:
        return path.read_text(encoding="utf-8").strip() or "unknown"
    except (OSError, UnicodeError):
        return "unknown"


def linux_power(root=Path("/sys")):
    supply = {}
    for kind in sorted((root/"class/power_supply").glob("*/type")):
        source = sys_value(kind)
        if source in ("Mains","Wireless","USB") or source.startswith("USB_"):
            supply[kind.parent.name] = {"type":source, "online":sys_value(kind.parent/"online")}
    cpu = root/"devices/system/cpu"
    governors = sorted(cpu.glob("cpufreq/policy*/scaling_governor")) or sorted(cpu.glob("cpu*/cpufreq/scaling_governor"))
    return {"external_supply":supply or "unknown",
            "platform_profile":sys_value(root/"firmware/acpi/platform_profile"),
            "cpu_governors":{str(p.relative_to(cpu)):sys_value(p) for p in governors} or "unknown"}


def power_snapshot(out, label):
    command = ["nvidia-smi","-q","-i","0"]
    result = dict(utc=now(),linux=linux_power(),gpu_command=command)
    try:
        run = subprocess.run(command,capture_output=True,text=True,errors="replace",timeout=15)
        contents = run.stdout + run.stderr
        result.update(exit=run.returncode, status="recorded" if run.returncode==0 else "unknown")
    except (OSError,subprocess.SubprocessError) as exc:
        contents = str(exc) + "\n"
        result.update(exit=None,status="unknown")
    name = f"gpu-power-{label}.txt"
    (out/name).write_text(contents,encoding="utf-8")
    result["gpu_log"] = name
    return result


def verify_release(out, binary, record):
    admission = out/"admission"
    manifest = json.loads((admission/"manifest.json").read_text())
    revision = manifest["release"]
    if not isinstance(revision,str) or not re.fullmatch(r"revision-[1-9]\d*",revision):
        raise ValueError("invalid released revision name")
    revisions = manifest["revisions"]
    if (not revisions or revisions[-1]["folder"]!=revision or
            sum(r["folder"]==revision for r in revisions)!=1 or not revisions[-1].get("completed_utc") or
            revisions[-1]["performance_failures"]!=[]):
        raise ValueError("release does not identify a unique completed final revision with passing performance")
    published = admission/"calibration.csv"
    evidence = dict(revision=revision, recorded_frozen=revisions[-1]["sha256"],
                    actual_frozen=sha(admission/revision/"frozen.csv"), published=sha(published),
                    recorded_source=manifest["source_sha256"], actual_source=sha(out/"explicit/samples.csv"),
                    final_binary=sha(binary))
    record["release_check"] = evidence
    if not evidence["recorded_frozen"] == evidence["actual_frozen"] == evidence["published"]:
        raise ValueError("revision SHA256, frozen table and published table differ")
    if not record["explicit_sha256"] == evidence["actual_source"] == evidence["recorded_source"]:
        raise ValueError("fresh explicit samples changed or admission used a different dataset")
    if (record["binary_sha256"] != evidence["final_binary"] or manifest["fingerprint"] != record["fingerprint"] or
            published.read_text().splitlines()[1:2] != [record["fingerprint"]]):
        raise ValueError("measurement binary or device fingerprint mismatch")
    record.update(status="completed",release=revision,table_sha256=evidence["published"])


def calibrate(args):
    steps = commands(args.profile, args.build, args.output)
    if args.plan:
        for cmd in steps:
            print(shlex.join(cmd))
        return
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    binary = args.build/"crr_bench"
    record = dict(profile=args.profile, start=now(), commands=steps, status="running")
    journal = out/"review.json"
    save(journal,record)
    try:
        record["before"] = power_snapshot(out,"before")
        inventory = (out/record["before"]["gpu_log"]).read_text(encoding="utf-8")
        record["architecture"] = architecture_evidence(inventory if record["before"]["exit"]==0 else "")
        identity, gpu = device(binary)
        record.update(fingerprint=identity,binary_sha256=sha(binary),gpu_uuid=gpu)
        save(journal,record)
        for i,cmd in enumerate(steps):
            with (out/f"stage-{i+1}.log").open("w",encoding="utf-8") as log:
                subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True)
            if i==1:
                session = json.loads((out/"explicit/session.json").read_text())
                if session["fingerprint"] != identity or session["binary_sha256"] != record["binary_sha256"]:
                    raise ValueError("explicit measurement provenance differs from preflight")
                record["explicit_sha256"] = sha(out/"explicit/samples.csv")
                save(journal,record)
        verify_release(out,binary,record)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        record.update(status="failed", error=str(exc))
        raise
    finally:
        record["after"] = power_snapshot(out,"after")
        record["end"] = now()
        save(journal,record)


def query(gpu, kind, fields):
    try:
        run = subprocess.run(["nvidia-smi","-i",gpu,"--query-"+kind+"="+fields,
                              "--format=csv,noheader,nounits"],capture_output=True,text=True,
                             errors="replace",timeout=15)
    except (OSError,subprocess.SubprocessError) as exc:
        return {"utc":now(),"exit":None,"stdout":"","stderr":str(exc)}
    return {"utc":now(),"exit":run.returncode,"stdout":run.stdout,"stderr":run.stderr}


def pid_rows(record, gpu, pid, width):
    """Unknown driver output remains unknown, including code-zero error messages."""
    if record["exit"] != 0:
        return None
    selected = []
    for fields in csv.reader(io.StringIO(record["stdout"]),skipinitialspace=True):
        if not fields:
            continue
        if len(fields)!=width or fields[0]!=gpu or not fields[1].isdigit():
            return None
        if fields[1] == str(pid):
            selected.append(fields)
    return selected


def high_water(gpu,pid,before,after,host_pids):
    if not host_pids:
        return None, "host and driver PID namespaces unconfirmed"
    if pid_rows(before,gpu,pid,4) != []:
        return None, "unavailable accounting baseline or pre-existing PID"
    rows = pid_rows(after,gpu,pid,4)
    if not rows or len(rows)!=1:
        return None, "missing or ambiguous accounting entry"
    maximum, active_ms = rows[0][2:]
    if not maximum.isdigit() or not active_ms.isdigit() or min(int(maximum),int(active_ms))<=0:
        return None, "lifetime maximum or completed context time unavailable"
    return int(maximum), "new PID on matching GPU; completed driver accounting entry (MiB resolution)"


def peak(args):
    out = args.output
    out.mkdir(parents=True,exist_ok=False)
    binary = args.build.resolve()/"crr_bench"
    command = [str(binary),args.method,"1024","1024","1","3"]
    record = dict(start=now(),status="running",command=command,peak_mib=None,
                  sampled_lower_bound_mib=None,host_pid_namespace_confirmed=args.host_pids,
                  snapshot_period="30 ms sleep plus query execution time")
    save(out/"peak.json",record)
    try:
        identity,gpu = device(binary)
        record.update(fingerprint=identity,gpu_uuid=gpu,binary_sha256=sha(binary))
        measure_peak(out,record)
    except DeviceUnavailable as exc:
        record.update(status="limited",reason=str(exc))
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        record.update(status="failed",reason=str(exc))
        raise
    finally:
        record["end"] = now()
        save(out/"peak.json",record)
    print(record["status"],record["reason"])
    if record.get("exit"):
        raise SystemExit(record["exit"])


def measure_peak(out,record):
    gpu = record["gpu_uuid"]
    fields = "gpu_uuid,pid,max_memory_usage,time"
    before = query(gpu,"accounted-apps",fields)
    record["accounting_before"] = before
    observed = []
    snapshots = out/"snapshots.jsonl"
    with (out/"pricing.csv").open("w") as stdout, (out/"pricing.err").open("w") as stderr, \
         snapshots.open("w",encoding="utf-8") as log:
        with subprocess.Popen(record["command"],stdout=stdout,stderr=stderr) as run:
            while run.poll() is None:
                sample = query(gpu,"compute-apps","gpu_uuid,pid,used_gpu_memory")
                log.write(json.dumps(sample)+"\n")
                rows = pid_rows(sample,gpu,run.pid,3)
                if record["host_pid_namespace_confirmed"] and rows and len(rows)==1 and rows[0][2].isdigit():
                    observed.append(int(rows[0][2]))
                time.sleep(0.03)
    after = query(gpu,"accounted-apps",fields)
    maximum,reason = high_water(gpu,run.pid,before,after,record["host_pid_namespace_confirmed"])
    lower = max(observed,default=None)
    if maximum is not None and lower is not None and lower>maximum:
        maximum,reason = None,"driver maximum conflicts with matching PID samples"
    if run.returncode:
        reason = f"pricing process exited with status {run.returncode}; {reason}"
    record.update(exit=run.returncode,pid=run.pid,accounting_after=after,peak_mib=maximum,
                  sampled_lower_bound_mib=lower,reason=reason,
                  status="failed" if run.returncode else "limited" if maximum is None else "completed")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode",required=True)
    calibration = modes.add_parser("calibrate",help="fresh local explicit CPU/GPU samples, then V2 admission")
    calibration.add_argument("--profile",choices=("quick","full"),default="full")
    calibration.add_argument("--plan",action="store_true",help="print the stages without accessing a GPU or writing files")
    memory = modes.add_parser("peak",help="separate diagnostic on the same physical GPU")
    memory.add_argument("method",choices=("gpu-rolling","gpu-values256"))
    memory.add_argument("--host-pids",action="store_true",help="operator confirms driver and launcher use host PID namespace")
    for mode in (calibration,memory):
        mode.add_argument("build",type=Path)
        mode.add_argument("output",type=Path,help="new output directory")
    args = parser.parse_args()
    if args.mode=="calibrate":
        calibrate(args)
    else:
        peak(args)
