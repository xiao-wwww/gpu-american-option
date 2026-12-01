"""CPU-only calibration policy and offline report regressions."""
import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1] / "bench"
sys.path.insert(0, str(BENCH))
from auto_policy import AUTO, CPU, FUSED, REUSE, assess, latency, render


def samples(stage, expected=FUSED, one_shot=(8, 8), reuse=(7, 7), tag=""):
    rows = []
    for number, (t, u) in enumerate(zip(one_shot, reuse), 1):
        for method, ms in ((CPU, 10), (FUSED, 9.4), (AUTO, t), (REUSE, u)):
            automatic = method in (AUTO, REUSE)
            which = expected if automatic else method
            reason = ("calibrated-cpu" if expected == CPU else "calibrated") if automatic else "explicit"
            for rep in (1, 2, 3):
                rows.append(dict(stage=stage, round=number, run_id=f"{tag}{stage}-{method}-{number}",
                                 method=method, steps=256, batch=64, rep=rep, e2e_ms=ms,
                                 actual_method=which, selection_reason=reason, fallback=0, max_abs_error=0))
    return rows


def judge(rows, expected=FUSED, stage="selection", prior=()):
    return assess(rows, expected, stage=stage, rounds=2, reps=3, prior_run_ids=prior)


def table(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def plan(stage, expected=FUSED):
    return dict(stage=stage, steps=256, batch=64, expected=expected, rounds=2, reps=3)


class Admission(unittest.TestCase):
    def test_pooled_median_and_nearest_rank_tail(self):
        # n=20 distinguishes nearest rank (19) from interpolation (19.05).
        rows = [{"e2e_ms": v} for v in range(20, 0, -1)]
        self.assertEqual(latency(rows), (10.5, 19))

    def test_explicit_gpu_wins_but_published_auto_loses(self):
        rows = samples("selection", one_shot=(11, 11))
        explicit_gpu = [r for r in rows if r["method"] == FUSED]
        self.assertLess(latency(explicit_gpu)[0], 10)
        result = judge(rows)
        self.assertEqual(result["functional_status"], "passed")
        self.assertEqual(result["performance_status"], "slower")
        self.assertEqual(result["decision"], CPU)

    def test_both_published_paths_must_win(self):
        self.assertEqual(judge(samples("selection", reuse=(11, 11)))["performance_status"], "slower")
        self.assertEqual(judge(samples("selection", one_shot=(1, 11)))["performance_status"], "uncertain")
        self.assertEqual(judge(samples("selection", one_shot=(9.9, 9.9)))["performance_status"], "uncertain")
        ok = judge(samples("selection", one_shot=(8, 9)))
        self.assertEqual((ok["performance_status"], ok["decision"]), ("accepted", FUSED))
        self.assertAlmostEqual(ok["min_round_speedup"], 10/9)

    def test_final_is_evaluated_without_editing_the_frozen_decision(self):
        selected = samples("selection")
        prior_ids = {r["run_id"] for r in selected}
        final = samples("final", one_shot=(10.1, 10.1))
        result = judge(final, stage="final", prior=prior_ids)
        self.assertEqual((result["functional_status"], result["performance_status"]), ("passed", "slower"))
        self.assertEqual(result["decision"], FUSED)
        relabelled = [dict(r, stage="final") for r in selected]
        rejected = judge(relabelled, stage="final", prior=prior_ids)
        self.assertEqual(rejected["functional_status"], "failed")

    def test_rejected_gpu_is_remeasured_as_cpu_control(self):
        failed = judge(samples("selection", one_shot=(11, 11)))
        frozen = failed["decision"]
        final = judge(samples("final", expected=frozen, one_shot=(11, 11), reuse=(10.1, 10.1)),
                      expected=frozen, stage="final")
        self.assertEqual(final["functional_status"], "passed")
        self.assertEqual(final["performance_status"], "cpu-control")
        self.assertLess(final["one_shot_speedup"], 1)
        self.assertLess(final["reuse_speedup"], 1)
        self.assertIn("slower", final["reason"])

    def test_no_data_is_unmeasured(self):
        result = judge([])
        self.assertEqual(result["performance_status"], "unmeasured")
        self.assertEqual(result["decision"], CPU)

    def test_invalid_raw_sample_blocks_acceptance(self):
        for change in (dict(e2e_ms="nan"), dict(e2e_ms=-1), dict(max_abs_error="nan"),
                       dict(max_abs_error=1.0001e-8), dict(actual_method=CPU), dict(fallback=1),
                       dict(selection_reason="stale-calibration"), dict(round=3), dict(batch=65),
                       dict(run_id="selection-cpu-rolling-2"), dict(rep=2)):
            with self.subTest(change=change):
                rows = samples("selection")
                next(r for r in rows if r["method"] == AUTO).update(change)
                result = judge(rows)
                self.assertEqual(result["functional_status"], "failed")
                self.assertEqual(result["performance_status"], "invalid")

    def test_incomplete_processes_block_acceptance(self):
        raw = samples("selection")
        for rows in (raw[1:], [r for r in raw if r["method"] != REUSE],
                     [r for r in raw if r["round"] == 1]):
            self.assertEqual(judge(rows)["functional_status"], "failed")


class Report(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)

    def test_offline_report_and_exact_process_sample_counts(self):
        table(self.out/"plan.csv", [plan("selection"), plan("final")])
        table(self.out/"samples.csv", samples("selection")+samples("final"))
        self.assertTrue(render(self.out))
        products = ("decisions.csv", "rounds.csv", "summary.csv", "REPORT.md")
        first = [(self.out/name).read_bytes() for name in products]
        self.assertTrue(render(self.out))
        self.assertEqual(first, [(self.out/name).read_bytes() for name in products])
        with (self.out/"summary.csv").open(newline="") as f:
            row = next(r for r in csv.DictReader(f) if r["method"] == AUTO and r["stage"] == "final")
        self.assertEqual((row["processes"], row["samples"]), ("2", "6"))
        self.assertEqual(float(row["cpu_speedup"]), 1.25)
        with (self.out/"rounds.csv").open(newline="") as f:
            self.assertTrue(all(r["processes"] == "1" and r["samples"] == "3" for r in csv.DictReader(f)))

    def test_failed_command_propagates_through_offline_cli(self):
        table(self.out/"plan.csv", [plan("selection"), plan("final")])
        table(self.out/"samples.csv", samples("selection")+samples("final"))
        table(self.out/"commands.csv", [dict(run_id="failed-run", exit_code=17)])
        result = subprocess.run([sys.executable, str(BENCH/"auto_policy.py"), str(self.out)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("failed-run", (self.out/"REPORT.md").read_text(encoding="utf-8"))

    def test_missing_or_slower_final_does_not_pass(self):
        table(self.out/"plan.csv", [plan("selection"), plan("final")])
        table(self.out/"samples.csv", samples("selection"))
        self.assertFalse(render(self.out))
        self.assertIn("unmeasured", (self.out/"REPORT.md").read_text(encoding="utf-8"))
        table(self.out/"samples.csv", samples("selection")+samples("final", one_shot=(11,11)))
        self.assertFalse(render(self.out))
        self.assertIn("slower", (self.out/"REPORT.md").read_text(encoding="utf-8"))

    def test_gpu_cannot_reappear_after_revocation(self):
        table(self.out/"plan.csv", [plan("selection"), plan("final")])
        table(self.out/"samples.csv", samples("selection", one_shot=(11,11))+samples("final"))
        self.assertFalse(render(self.out))
        self.assertIn("not admitted", (self.out/"decisions.csv").read_text())

    def test_init_and_cold_call_are_paired_before_aggregation(self):
        rows = samples("final")
        for r in rows:
            r["init_ms"], r["first_call_ms"] = "", ""
            if r["rep"] == 1 and r["method"] == REUSE:
                r["init_ms"], r["first_call_ms"] = (2, 15) if r["round"] == 1 else (8, 9)
        table(self.out/"plan.csv", [plan("selection"), plan("final")])
        selection = [dict(r, init_ms="", first_call_ms="") for r in samples("selection")]
        table(self.out/"samples.csv", selection+rows)
        self.assertTrue(render(self.out))
        with (self.out/"summary.csv").open(newline="") as f:
            v = next(r for r in csv.DictReader(f) if r["method"] == REUSE and r["stage"] == "final")
        self.assertEqual(v["first_processes"], "2")
        self.assertEqual(float(v["init_plus_first_p95_ms"]), 17.0)

    def test_fresh_revision_keeps_history_and_excludes_prior_gpu_failure(self):
        table(self.out/"plan.csv", [plan("selection"), plan("final")])
        table(self.out/"samples.csv", samples("selection")+samples("final", one_shot=(11,11)))
        revision = self.out/"revision"
        revision.mkdir()
        (revision/"prior-samples.txt").write_text("../samples.csv\n")
        table(revision/"plan.csv", [plan("final")])
        table(revision/"samples.csv", samples("final", tag="new-"))
        self.assertFalse(render(revision))
        table(revision/"plan.csv", [plan("final", CPU)])
        table(revision/"samples.csv", samples("final", expected=CPU, tag="new-"))
        self.assertTrue(render(revision))
        self.assertIn("../samples.csv", (revision/"REPORT.md").read_text(encoding="utf-8"))

    def test_process_reuse_between_stages_or_revisions(self):
        initial = samples("selection")
        duplicate = [dict(r, stage="final") for r in initial]
        table(self.out/"plan.csv", [plan("selection"), plan("final")])
        table(self.out/"samples.csv", initial+duplicate)
        self.assertFalse(render(self.out))
        revision = self.out/"revision"
        revision.mkdir()
        table(revision/"plan.csv", [plan("final")])
        table(revision/"samples.csv", duplicate)
        (revision/"prior-samples.txt").write_text("../samples.csv\n", encoding="utf-8")
        self.assertFalse(render(revision))


if __name__ == "__main__":
    unittest.main()
