"""Small offline fixtures for the cross-version experiment report."""
import csv
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
from auto_report import CPU, AUTO, REUSE, TARGET, comparison, render


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def fixture(folder):
    base = folder/"admission"
    rev = base/"revision-1"
    rev.mkdir(parents=True)
    frozen = b"test calibration\n"
    (rev/"frozen.csv").write_bytes(frozen)
    (base/"calibration.csv").write_bytes(frozen)
    manifest = dict(release=rev.name, profile="quick", source_sha256="fixture",
                    revisions=[dict(folder=rev.name, sha256=hashlib.sha256(frozen).hexdigest())])
    (base/"manifest.json").write_text(json.dumps(manifest))
    (base/"ctest.txt").write_text("100% tests passed, 0 tests failed out of 4")
    write(base/"convergence.csv", [dict(passed=1,abs_gpu_rolling_minus_cpu_same_n=0,
          abs_gpu_values256_minus_cpu_same_n=1e-14,abs_diff_to_archived_16384=.001,
          regression_envelope=.005)])
    rows, per_round, final, totals, final_rounds = [], [], [], [], []
    for n,b in ((256,32),(256,64),TARGET):
        route = CPU if n==256 else "gpu-values256"
        for v,price in (("v1",20),("v2",11),("context",9),("cpu",10)):
            r = dict(steps=n,batch=b,version=v,samples=6,actual=CPU if v=="cpu" else route,
                     reason="fixture",median_ms=price,p95_ms=price+1)
            rows.append(r)
            per_round += [dict(r,round=k) for k in (1,2)]
        final.append(dict(steps=n,batch=b,stage="final",expected=route,decision=route,
                          functional_status="passed",performance_status="accepted" if n==1024 else "cpu-control",
                          one_shot_speedup=5.1 if n==1024 else .99,reuse_speedup=6 if n==1024 else 1))
        for m in (CPU,AUTO,REUSE):
            r = dict(steps=n,batch=b,stage="final",method=m,processes=2,samples=6,median_ms=8,
                     p95_ms=10,cpu_speedup=1 if m==CPU else 5.1,first_processes=2,
                     init_median_ms=1 if m==REUSE else "",first_median_ms=8,init_plus_first_median_ms=9,
                     init_plus_first_p95_ms=11)
            totals.append(r)
            final_rounds += [dict(r,round=k,cpu_speedup=(4 if k==1 else 6) if m!=CPU else 1)
                             for k in (1,2)]
    write(folder/"comparison/summary.csv", rows)
    write(folder/"comparison/rounds.csv", per_round)
    write(rev/"decisions.csv", final)
    write(rev/"summary.csv", totals)
    write(rev/"rounds.csv", final_rounds)
    for ver in ("v1","v2"):
        path = folder/f"{ver}-probe"
        common = dict(scenario="cpu",method=AUTO,actual_method=CPU,reason="calibrated-cpu")
        write(path/"components.csv", [dict(common,component=c,samples=15,median_ms=v,p95_ms=v*2)
              for c,v in (("identity_ms",.004),("e2e_ms",10))])
        write(path/"samples.csv", [dict(common,steps=256,batch=32)])


class OverallReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        fixture(self.root)

    def test_offline_reports_counterexamples_and_real_sample_counts(self):
        render(self.root)
        initial = (self.root/"REPORT.md").read_bytes()
        text = initial.decode()
        self.assertIn("2 / 6", text)
        self.assertIn("2/6", text)
        self.assertIn("1/2", text)
        self.assertIn("一次性调用仍慢于同轮显式 CPU", text)
        self.assertIn("额外交错对照在 (1024,1024) 的 v2 路径未满足准入门槛", text)
        render(self.root)
        self.assertEqual(initial, (self.root/"REPORT.md").read_bytes())

    def test_release_must_match_frozen_table(self):
        render(self.root)
        initial = (self.root/"REPORT.md").read_bytes()
        (self.root/"admission/calibration.csv").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "frozen digest"):
            render(self.root)
        self.assertEqual(initial, (self.root/"REPORT.md").read_bytes())

    def test_comparison_requires_actual_paired_rounds(self):
        path = self.root/"comparison/rounds.csv"
        with path.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        write(path,rows[1:])
        with self.assertRaisesRegex(ValueError, "paired rounds"):
            comparison(self.root)


if __name__ == "__main__":
    unittest.main()
