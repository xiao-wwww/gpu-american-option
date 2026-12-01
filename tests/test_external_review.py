"""External review orchestration and read-only process accounting evidence."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"bench"))
from external_review import (DeviceUnavailable, architecture_evidence, commands, high_water,
                             linux_power, peak, power_snapshot, save, sha, verify_release)


class ExternalReview(unittest.TestCase):
    def release_fixture(self, root):
        source = root/"explicit/samples.csv"
        source.parent.mkdir()
        source.write_text("fresh,explicit\n")
        admission = root/"admission"
        revision = admission/"revision-1"
        revision.mkdir(parents=True)
        table = "v2\nfingerprint\n"
        (revision/"frozen.csv").write_text(table)
        (admission/"calibration.csv").write_text(table)
        info = dict(folder=revision.name,completed_utc="finished",performance_failures=[],
                    sha256=sha(revision/"frozen.csv"))
        save(admission/"manifest.json",dict(release=revision.name,revisions=[info],
                                           source_sha256=sha(source),fingerprint="fingerprint"))
        binary = root/"crr_bench"
        binary.write_bytes(b"release")
        record = dict(explicit_sha256=sha(source),fingerprint="fingerprint",binary_sha256=sha(binary))
        return binary,record

    def test_release_matches_recorded_freeze_and_fresh_input(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            binary,record = self.release_fixture(root)
            verify_release(root,binary,record)
            self.assertEqual(record["status"],"completed")
            check = record["release_check"]
            self.assertEqual(check["recorded_frozen"],check["actual_frozen"])
            self.assertEqual(check["actual_frozen"],check["published"])
            self.assertEqual(check["recorded_source"],check["actual_source"])

    def test_release_rejects_two_identically_modified_tables(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            binary,record = self.release_fixture(root)
            for path in ("calibration.csv","revision-1/frozen.csv"):
                (root/"admission"/path).write_text("v2\nfingerprint\ndifferent\n")
            with self.assertRaisesRegex(ValueError,"frozen table"):
                verify_release(root,binary,record)
            check = record["release_check"]
            self.assertNotEqual(check["recorded_frozen"],check["published"])

    def test_release_rehashes_explicit_samples_after_admission(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            binary,record = self.release_fixture(root)
            (root/"explicit/samples.csv").write_text("modified\n")
            with self.assertRaisesRegex(ValueError,"samples changed"):
                verify_release(root,binary,record)
            check = record["release_check"]
            self.assertNotEqual(check["actual_source"],check["recorded_source"])

    def test_linux_power_records_policy_and_unknown_fields(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            self.assertEqual(set(linux_power(root).values()),{"unknown"})
            for filename,value in (("class/power_supply/AC/type","Mains"),
                                   ("class/power_supply/AC/online","1"),
                                   ("class/power_supply/BAT0/type","Battery"),
                                   ("firmware/acpi/platform_profile","balanced"),
                                   ("devices/system/cpu/cpufreq/policy0/scaling_governor","schedutil")):
                path = root/filename
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text(value+"\n")
            fields = linux_power(root)
            self.assertEqual(fields["external_supply"],{"AC":{"type":"Mains","online":"1"}})
            self.assertEqual(fields["platform_profile"],"balanced")
            self.assertEqual(fields["cpu_governors"]["cpufreq/policy0/scaling_governor"],"schedutil")
            with patch("external_review.subprocess.run",side_effect=FileNotFoundError("nvidia-smi")), \
                    patch("external_review.linux_power",return_value=fields):
                captured = power_snapshot(root,"after")
            self.assertEqual(captured["status"],"unknown")
            self.assertEqual(captured["linux"],fields)
            self.assertIn("nvidia-smi",(root/captured["gpu_log"]).read_text())

    def test_peak_persists_preflight_failure_and_limit(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for status,error in (("limited",DeviceUnavailable("inventory unavailable")),
                                 ("failed",ValueError("identity mismatch"))):
                args = SimpleNamespace(build=root,output=root/status,method="gpu-rolling",host_pids=False)
                with self.subTest(status=status), patch("external_review.device",side_effect=error):
                    if status=="failed":
                        with self.assertRaises(ValueError):
                            peak(args)
                    else:
                        peak(args)
                    result = json.loads((args.output/"peak.json").read_text())
                    self.assertEqual(result["status"],status)
                    self.assertEqual(result["reason"],str(error))
                    self.assertIsNone(result["peak_mib"])
                    self.assertFalse((args.output/"pricing.csv").exists())

    def test_family_requires_device_architecture_evidence(self):
        for value, expected in (("Blackwell","same family"),("NVIDIA Blackwell","same family"),
                                ("Hopper","different reported family"),("New family","awaiting product evidence"),
                                ("\n    GPU UUID : GPU-123","awaiting product evidence"),
                                ("N/A","awaiting product evidence")):
            evidence = architecture_evidence(f"    Product Architecture   : {value}\n")
            self.assertEqual(evidence["comparison"],expected)
        self.assertEqual(architecture_evidence("Compute Capability : 8.6")["comparison"],
                         "awaiting product evidence")

    def test_plan_and_empty_sandbox(self):
        with tempfile.TemporaryDirectory() as name:
            out = Path(name)/"new-run"
            run = subprocess.run([sys.executable,str(ROOT/"bench/external_review.py"),
                                  "calibrate","--plan",str(Path(name)/"absent-build"),str(out)],
                                 capture_output=True,text=True,check=True)
            self.assertFalse(out.exists())
            self.assertIn("ctest",run.stdout)
            self.assertNotIn("results/repro-",run.stdout)
            explicit, admission = commands("full",Path("build"),out)[1:]
            self.assertIn("--phase",explicit)
            self.assertEqual(Path(admission[-2]),Path(explicit[4])/"samples.csv")

    def test_peak_joins_fresh_completed_pid_on_one_gpu(self):
        before = {"exit":0,"stdout":"GPU-a, 31, 40, 8\n"}
        after = {"exit":0,"stdout":"GPU-a, 91, 249, 60\n"}
        self.assertEqual(high_water("GPU-a",91,before,after,True)[0],249)
        for prior, final, host in (
                (after,after,True), (before,after,False), ({"exit":1,"stdout":""},after,True),
                (before,{"exit":0,"stdout":"GPU-b, 91, 249, 60\n"},True),
                (before,{"exit":0,"stdout":"GPU-a, 91, N/A, 60\n"},True),
                (before,{"exit":0,"stdout":"GPU-a, 91, 249, 0\n"},True),
                (before,{"exit":0,"stdout":after["stdout"]*2},True),
                (before,{"exit":0,"stdout":"Not Supported\n"},True)):
            with self.subTest(before=prior,after=final,host=host):
                self.assertIsNone(high_water("GPU-a",91,prior,final,host)[0])


if __name__=="__main__":
    unittest.main()
