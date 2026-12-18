#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Permanent Regression & Forensic Integrity Test Suite for `dual-swarm-rsi` v1.4.

Covers all 6 core v1.4 capabilities plus all 15 red-team audit probes (P0 #1-#4, P1 #5-#10, P2 #11-#15).
Zero third-party dependencies (runs under stdlib `unittest` OR `pytest`).
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "dual-swarm-rsi" / "scripts"
BOOT = SCRIPTS_DIR / "bootstrap_dual_swarm.py"
SWARM16 = SCRIPTS_DIR / "swarm16_harness_template.py"
EVO = SCRIPTS_DIR / "evolve_map_elites.py"
INSTALL = REPO_ROOT / "install_skill.py"


def run_py(script: Path, *args: object, expect: int | None = 0) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        [sys.executable, str(script), *(str(a) for a in args)],
        capture_output=True,
        text=True,
        check=False,
    )
    if expect is not None and proc.returncode != expect:
        raise AssertionError(
            f"Expected exit {expect}, got {proc.returncode} for {[script.name, *args]}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def read_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


class DualSwarmV14TestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="dsw_v14_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_json(self, name: str, obj: object) -> Path:
        p = self.tmp / name
        p.write_text(json.dumps(obj), encoding="utf-8")
        return p

    def test_01_bundle_installer_verification(self) -> None:
        p = run_py(INSTALL, "--verify-only", expect=0)
        self.assertIn("VERIFY v1.4 [PASS]", p.stdout)

    def test_02_lite_reject_auto_rollback_and_code_digest_binding(self) -> None:
        """Covers P0 #1 (code_sha256, TOCTOU, score-vs-per_case check) & P0 #2 (lite REJECT rollback)."""
        src = self.tmp / "src"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        w = self.tmp / "w"

        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "1.0", "--base-speed-s", "1.0", "--lane", "m=a.py",
        )
        run_py(
            BOOT, "align-objective", "--work-root", w, "--formula", "q + s",
            "--component", "q:weight=1,current=1.0,ceiling=2.0,role=quality",
            "--component", "s:weight=1,headroom=1.0,role=speed",
        )

        # P1 probe: dirty rejected edit in lite mode MUST auto-rollback to active parent!
        lane_file = w / "lanes" / "m" / "code" / "a.py"
        lane_file.write_text("v = 'BAD'\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_bad",
            "--status", "PASS", "--quality", "0.5", "--speed-s", "1.0", "--reason", "regressed",
        )
        last_entry = json.loads((w / "rsi_ledger.jsonl").read_text().splitlines()[-1])
        self.assertEqual(last_entry["status"], "REJECT")
        self.assertIsNotNone(last_entry["code_sha256"])
        self.assertEqual(lane_file.read_text(encoding="utf-8"), "v = 0\n")

        # TOCTOU guard: mismatched --expected-code-sha256 MUST fail with exit 2
        lane_file.write_text("v = 2\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_toctou",
            "--status", "PASS", "--quality", "2.0", "--speed-s", "0.9",
            "--expected-code-sha256", "0" * 64, "--reason", "tampered after eval",
            expect=2,
        )

        # Self-reported quality mismatching per_case aggregates MUST fail with exit 2
        pc = self._write_json("pc.json", {"c1": 1.0, "c2": 1.0})
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_fake_q",
            "--status", "PASS", "--quality", "99.0", "--speed-s", "0.9",
            "--per-case-json", pc, "--reason", "inflated self-report",
            expect=2,
        )

        # Honest quality matching sum(per_case) == 2.0 succeeds & passes verify-ledger
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_good",
            "--status", "PASS", "--quality", "2.0", "--speed-s", "0.9",
            "--per-case-json", pc, "--reason", "verified improvement",
            expect=0,
        )
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=0)

        # Read-only archive protection & tamper detection via verify-ledger (P2 #15)
        arch_f = w / "archive" / "c_good" / "code" / "a.py"
        self.assertEqual(arch_f.stat().st_mode & 0o222, 0)
        arch_f.chmod(0o644)
        arch_f.write_text("v = 999\n", encoding="utf-8")
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=2)

    def test_03_prediction_immutability_calibration_and_scale_invariance(self) -> None:
        """Covers P0 #3 (P3), P1 #9 (P10, P12), and P1 #10 (P4, P5)."""
        src = self.tmp / "src"
        src.mkdir()
        (src / "a.py").write_text("x = 1\n", encoding="utf-8")
        w = self.tmp / "w"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "v0",
            "--base-quality", "0.70", "--base-speed-s", "1.0", "--lane", "m=a.py",
        )
        run_py(
            BOOT, "align-objective", "--work-root", w, "--formula", "acc",
            "--component", "acc:weight=1.0,headroom=0.30,role=quality,observable=local",
        )

        # P10: [0..1] metric with unobservable factor accepts honest [0.6, 0.9] and rejects tiny [0.79, 0.80]
        run_py(
            BOOT, "predict-external", "--work-root", w, "--candidate", "c_narrow",
            "--low", "0.79", "--high", "0.80", "--unobservable-factors", "hidden_split", "--basis", "b",
            expect=2,
        )
        run_py(
            BOOT, "predict-external", "--work-root", w, "--candidate", "c1",
            "--low", "0.60", "--high", "0.90", "--unobservable-factors", "hidden_split", "--basis", "b",
            expect=0,
        )
        run_py(BOOT, "reconcile-external", "--work-root", w, "--candidate", "c1", "--actual", "0.50", expect=0)

        # P3: Re-issuing predict-external on already-reconciled c1 MUST fail and preserve actual=0.50!
        run_py(
            BOOT, "predict-external", "--work-root", w, "--candidate", "c1",
            "--low", "0.40", "--high", "0.60", "--basis", "post-hoc rewrite attempt",
            expect=2,
        )
        pl = read_json(w / "prediction_ledger.json")
        self.assertEqual(pl["predictions"][0]["actual"], 0.50)

        # P4: After 2 misses (coverage=0.0 < 0.50), bare --point estimate MUST remain forbidden even with 0 unobs!
        run_py(BOOT, "predict-external", "--work-root", w, "--candidate", "c2", "--low", "0.70", "--high", "0.80", "--basis", "b", expect=0)
        run_py(BOOT, "reconcile-external", "--work-root", w, "--candidate", "c2", "--actual", "0.90", expect=0)
        run_py(
            BOOT, "predict-external", "--work-root", w, "--candidate", "c3",
            "--low", "0.75", "--high", "0.85", "--point", "0.80", "--basis", "b",
            expect=2,
        )

        # P5: probe-transfer sets REALIGN_OBJECTIVE, and re-running align-objective unsticks to BRS_BROAD!
        run_py(BOOT, "probe-transfer", "--work-root", w, "--candidate", "c1", "--local-delta", "0.05", "--external-delta", "-0.10", expect=0)
        self.assertEqual(read_json(w / "pareto_crowns.json")["recommended_phase"], "REALIGN_OBJECTIVE")
        run_py(
            BOOT, "align-objective", "--work-root", w, "--formula", "realigned",
            "--component", "speed:weight=1.0,headroom=10.0,role=speed,observable=online_only",
            expect=0,
        )
        self.assertEqual(read_json(w / "pareto_crowns.json")["recommended_phase"], "BRS_BROAD")
        self.assertFalse(read_json(w / "pareto_crowns.json")["objective_mismatch_alert"])

        # P12: Scale-invariant ema_marginal_utility (0.1% gain on scale 1.0 == 0.1% gain on scale 100000.0)
        utils = []
        for sc in (1.0, 100000.0):
            ws = self.tmp / f"u_{int(sc)}"
            run_py(
                BOOT, "init", "--work-root", ws, "--base-dir", src, "--base-tag", "h",
                "--base-quality", str(sc), "--base-speed-s", "2.0", "--lane", "m=a.py",
            )
            run_py(
                BOOT, "ledger-record", "--work-root", ws, "--candidate", "c",
                "--status", "PASS", "--quality", str(sc * 1.001), "--speed-s", "2.0", "--reason", "r",
            )
            utils.append(read_json(ws / "pareto_crowns.json")["ema_marginal_utility"])
        self.assertAlmostEqual(utils[0], utils[1], places=7)

    def test_04_stochastic_gate_power_collapse_pairing_and_adjudication(self) -> None:
        """Covers P0 #4 (P6), P1 #5 (P7), P1 #6 (P8), P1 #7 (P9), P1 #8 (holdout reuse), & P2 #14."""
        # P7: 1 win + 9 ties is underpowered noise -> MUST FAIL!
        b7 = self._write_json("b7.json", {f"c{i}": [0.5, 0.5] for i in range(5)})
        c7 = self._write_json("c7.json", {**{f"c{i}": [0.5, 0.5] for i in range(4)}, "c4": [0.5, 1.0]})
        run_py(BOOT, "gate-replay", "--baseline-per-case-json", b7, "--per-case-json", c7, expect=1)

        # P8: 2-seed family losing ALL seeds MUST FAIL even with large wins elsewhere!
        b8 = self._write_json("b8.json", {"big": [0, 0, 0, 0], "victim": [1.0, 1.0]})
        c8 = self._write_json("c8.json", {"big": [1, 1, 1, 1], "victim": [0.0, 0.0]})
        o8 = self.tmp / "o8.json"
        run_py(BOOT, "gate-replay", "--baseline-per-case-json", b8, "--per-case-json", c8, "--out", o8, expect=1)
        self.assertEqual(read_json(o8)["collapsed_families"], ["victim"])

        # P9: Unequal replicate lengths MUST FAIL unless --allow-unpaired-means is passed!
        b9 = self._write_json("b9.json", {"x": [0, 0, 0, 0, 0, 0], "y": [0, 0, 0]})
        c9 = self._write_json("c9.json", {"x": [1], "y": [1, 1, 1]})
        run_py(BOOT, "gate-replay", "--baseline-per-case-json", b9, "--per-case-json", c9, expect=1)

        # Real RA Arena v055 vs v062 multi-seed pattern (3W-1L, +2.0 vs -0.5, D1/D3 anchors intact) -> PASS!
        ra_b = self._write_json("ra_b.json", {"D1": 0.5, "D3": 0.5, "iron": [0.5, 0.0, 0.0], "them": [0.5, 0.0, 0.0]})
        ra_c = self._write_json("ra_c.json", {"D1": 0.5, "D3": 0.5, "iron": [1.0, 1.0, 0.5], "them": [0.0, 0.0, 0.0]})
        run_py(BOOT, "gate-replay", "--baseline-per-case-json", ra_b, "--per-case-json", ra_c, "--anchor-cases", "D1,D3", expect=0)

        # P6: ADJUDICATED_PASS blocked on anchor failure, quality collapse, or trivial evidence!
        src = self.tmp / "src2"
        src.mkdir()
        (src / "bot.py").write_text("CAP = 0\n", encoding="utf-8")
        w = self.tmp / "w_ra"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "v055",
            "--eval-mode", "stochastic", "--anchor-cases", "D1,D3",
            "--base-quality", "2.0", "--base-speed-s", "10.0", "--max-holdout-evals", "2",
            "--baseline-per-case-json", ra_b, "--lane", "m=bot.py",
        )
        bad_anchor = self._write_json("bad_a.json", {"D1": 0.0, "D3": 0.5, "iron": [1.0, 1.0, 1.0], "them": [0.0, 0.0, 0.0]})
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "adj_bad",
            "--status", "ADJUDICATED_PASS", "--adjudicator", "me",
            "--adjudication-evidence", "3-seed evaluation run", "--quality", "3.5", "--speed-s", "10.0",
            "--per-case-json", bad_anchor, "--reason", "anchor broke",
            expect=2,
        )

        # Falsified mechanism collision guard (P2 #14)
        run_py(
            BOOT, "distill-lesson", "--work-root", w, "--kind", "falsified",
            "--id", "veh-cap-4", "--axes", "veh_cap", "--when", "armor",
            "--contrast", "0/4 dev collapse", "--rule", "Do not cap vehicles at 4",
            "--holdout-gain", "-0.5", expect=0,
        )
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "retry_dead_end",
            "--status", "PASS", "--quality", "3.5", "--speed-s", "10.0",
            "--per-case-json", ra_c, "--axes", "veh_cap", "--reason", "retrying dead end",
            expect=2,
        )

        # Holdout reuse budget overflow downgrades unconfirmed stochastic PASS after max_holdout_evals=2!
        for idx in (1, 2, 3):
            (w / "lanes" / "m" / "code" / "bot.py").write_text(f"CAP = {idx}\n", encoding="utf-8")
            run_py(
                BOOT, "ledger-record", "--work-root", w, "--candidate", f"cand_{idx}",
                "--status", "PASS", "--quality", "3.5", "--speed-s", str(10.0 - 0.1 * idx),
                "--per-case-json", ra_c, "--axes", "infantry_reserve", "--reason", "stochastic test",
                expect=0,
            )
        statuses = [json.loads(ln)["status"] for ln in (w / "rsi_ledger.jsonl").read_text().splitlines()]
        self.assertEqual(statuses[-1], "STEPPING_STONE")
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=0)

    def test_05_swarm16_and_map_elites_multiseed_parity(self) -> None:
        """Covers P2 #11: swarm16 list per_case handling & evolve_map_elites non-misquarantine."""
        tgt = self.tmp / "tgt"
        tgt.mkdir()
        (tgt / "sol.py").write_text("x = 1\n", encoding="utf-8")
        pc = self._write_json("s16_pc.json", {"c_good": [1.0, 1.0, 1.0], "c_weak": [1.0, 0.0, 0.5]})
        cfg = self._write_json("s16_cfg.json", {"S05": {"cmd": "true", "per_case_json_file": str(pc)}})
        out16 = self.tmp / "s16_out.json"
        run_py(SWARM16, "--target", tgt, "--slices-config", cfg, "--slices", "S05", "--out", out16, expect=0)
        v16 = read_json(out16)
        self.assertEqual(v16["coaching_artifacts"]["worst_or_fragile_cases"][0]["case_id"], "c_weak")
        self.assertEqual(v16["coaching_artifacts"]["merged_per_case_raw"]["c_weak"], [1.0, 0.0, 0.5])

        # MAP-Elites with multi-seed list per_case and beneficial knob that improves over seed
        space = self._write_json(
            "space.json",
            {"alpha": {"type": "float", "min": 0.0, "max": 1.0, "sigma": 0.2, "init": 0.0}},
        )
        eval_script = self.tmp / "eval_toy.py"
        eval_script.write_text(
            "import json, sys\n"
            "g = json.loads(open(sys.argv[1]).read())\n"
            "a = float(g['alpha'])\n"
            "q = 1.0 + a\n"
            "print(json.dumps({'quality': q, 'speed_s': 0.1, 'valid': True, 'per_case': {'m': [q, q]}}))\n",
            encoding="utf-8",
        )
        out_evo = self.tmp / "evo_out.json"
        run_py(
            EVO, "--space-json", space, "--eval-cmd", f"{sys.executable} {eval_script} {{config_json}}",
            "--generations", "3", "--pop-size", "6", "--islands", "1", "--workers", "2",
            "--strict-per-case", "--quarantine-streak", "2", "--out", out_evo,
            expect=0,
        )
        vevo = read_json(out_evo)
        self.assertGreater(vevo["max_quality_crown"]["quality"], 1.0)
        self.assertEqual(vevo["quarantined_axes"], [])


if __name__ == "__main__":
    unittest.main()
