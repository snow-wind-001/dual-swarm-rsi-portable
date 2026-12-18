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
        # Ensure prompts and agent specs stay in parity with forensic primitives (Finding #9)
        for rel_doc in (
            "dual-swarm-rsi/SKILL.md",
            "dual-swarm-rsi/references/subagent-prompts.md",
            "claude-code-extras/agents/dual-swarm-auditor.md",
            "claude-code-extras/agents/dual-swarm-verifier.md",
            "claude-code-extras/commands/dual-swarm-rsi.md",
        ):
            txt = (REPO_ROOT / rel_doc).read_text(encoding="utf-8")
            self.assertIn("hash-tree", txt, rel_doc)
            self.assertIn("verify-ledger", txt, rel_doc)
            self.assertIn("--expected-code-sha256", txt, rel_doc)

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

        # Holdout reuse budget (Findings #2 & #11):
        # (a) A regressing candidate MUST stay REJECT even after holdout_evals > max_holdout_evals!
        w_reg = self.tmp / "w_reg_budget"
        b_det = self._write_json("b_det.json", {"a": 1.0, "b": 1.0})
        c_reg = self._write_json("c_reg.json", {"a": 1.5, "b": 0.9})
        run_py(
            BOOT, "init", "--work-root", w_reg, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "2.0", "--base-speed-s", "1.0", "--max-holdout-evals", "1",
            "--baseline-per-case-json", b_det, "--lane", "m=bot.py",
        )
        for idx in (1, 2):
            (w_reg / "lanes" / "m" / "code" / "bot.py").write_text(f"CAP = {idx}\n", encoding="utf-8")
            run_py(
                BOOT, "ledger-record", "--work-root", w_reg, "--candidate", f"reg_{idx}",
                "--status", "PASS", "--quality", "2.4", "--speed-s", "1.0",
                "--per-case-json", c_reg, "--reason", "regressed on b",
                expect=0,
            )
        reg_statuses = [json.loads(ln)["status"] for ln in (w_reg / "rsi_ledger.jsonl").read_text().splitlines()]
        self.assertEqual(reg_statuses[1:], ["REJECT", "REJECT"])

        # (b) Genuinely stronger stochastic candidates promote within budget (1, 2) and downgrade to STEPPING_STONE at 3 (>2)!
        step_pcs = [
            self._write_json("step1.json", {"D1": 0.5, "D3": 0.5, "iron": [1.0, 0.5, 0.5], "them": [0.5, 0.0, 0.0]}),  # sum=3.5
            self._write_json("step2.json", {"D1": 0.5, "D3": 0.5, "iron": [1.0, 1.0, 1.0], "them": [0.5, 0.5, 0.0]}),  # sum=5.0
            self._write_json("step3.json", {"D1": 1.0, "D3": 1.0, "iron": [1.0, 1.0, 1.0], "them": [1.0, 1.0, 0.5]}),  # sum=7.5
        ]
        step_qs = ["3.5", "5.0", "7.5"]
        for idx, (spc, sq) in enumerate(zip(step_pcs, step_qs), 1):
            (w / "lanes" / "m" / "code" / "bot.py").write_text(f"CAP = {idx}\n", encoding="utf-8")
            run_py(
                BOOT, "ledger-record", "--work-root", w, "--candidate", f"cand_{idx}",
                "--status", "PASS", "--quality", sq, "--speed-s", str(10.0 - 0.1 * idx),
                "--per-case-json", spc, "--axes", "infantry_reserve", "--reason", "genuine stochastic win",
                expect=0,
            )
        statuses = [json.loads(ln)["status"] for ln in (w / "rsi_ledger.jsonl").read_text().splitlines()]
        self.assertEqual(statuses[1:], ["PASS", "PASS", "STEPPING_STONE"])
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

    def test_06_dgm_baseline_and_prediction_tamper_detection(self) -> None:
        """Covers Finding #1 (Probe C): tampering dgm_archive.json per_case_raw/quality or prediction_ledger.json MUST fail verify-ledger & ledger-record!"""
        src = self.tmp / "src6"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        bpc = self._write_json("b6.json", {"a": 1.0, "b": 1.0})
        w = self.tmp / "w6"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "2.0", "--base-speed-s", "1.0",
            "--baseline-per-case-json", bpc, "--lane", "m=a.py",
        )
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=0)

        # Out-of-band tamper of HEAD per_case_raw & quality in dgm_archive.json
        dgm_p = w / "dgm_archive.json"
        orig_dgm_txt = dgm_p.read_text(encoding="utf-8")
        d = json.loads(orig_dgm_txt)
        d["nodes"]["h0"]["per_case_raw"] = {"a": [0.0], "b": [0.0]}
        d["nodes"]["h0"]["quality"] = 0.0
        dgm_p.write_text(json.dumps(d), encoding="utf-8")

        # Both verify-ledger AND ledger-record MUST detect baseline tampering (exit 2)!
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=2)
        worse = self._write_json("worse6.json", {"a": 0.5, "b": 0.5})
        (w / "lanes" / "m" / "code" / "a.py").write_text("v = -1\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_exploit",
            "--status", "PASS", "--quality", "1.0", "--speed-s", "1.0",
            "--per-case-json", worse, "--reason", "exploit tampered baseline",
            expect=2,
        )

        # Restore DGM and test prediction_ledger.json out-of-band tamper detection
        dgm_p.write_text(orig_dgm_txt, encoding="utf-8")
        run_py(BOOT, "predict-external", "--work-root", w, "--candidate", "c1", "--low", "75", "--high", "85", "--basis", "b", expect=0)
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=0)
        pl_p = w / "prediction_ledger.json"
        pl = read_json(pl_p)
        pl["predictions"][0]["low"] = 50.0
        pl_p.write_text(json.dumps(pl), encoding="utf-8")
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=2)

    def test_07_overrides_audit_trail_and_fresh_seed_evidence_gate(self) -> None:
        """Covers Finding #3 (Probe A): overrides require explicit evidence/formula and are recorded in overrides_used."""
        src = self.tmp / "src7"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        w = self.tmp / "w7"
        pc = self._write_json("pc7.json", {"a": 1.0, "b": 1.0})
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "1.0", "--base-speed-s", "1.0", "--lane", "m=a.py",
        )
        (w / "lanes" / "m" / "code" / "a.py").write_text("v = 1\n", encoding="utf-8")

        # Bare --allow-derived-quality without --derived-quality-formula MUST fail (exit 2)
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_bare_dq",
            "--status", "PASS", "--quality", "50.0", "--speed-s", "0.9",
            "--per-case-json", pc, "--allow-derived-quality", "--reason", "r",
            expect=2,
        )
        # Bare --fresh-seed-confirmed without --fresh-seed-evidence / --fresh-per-case-json MUST fail (exit 2)
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_bare_fs",
            "--status", "PASS", "--quality", "2.0", "--speed-s", "0.9",
            "--per-case-json", pc, "--fresh-seed-confirmed", "--reason", "r",
            expect=2,
        )

        # With explicit --derived-quality-formula and --fresh-seed-evidence, overrides_used is recorded in ledger!
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_audited",
            "--status", "PASS", "--quality", "50.0", "--speed-s", "0.9",
            "--per-case-json", pc, "--allow-derived-quality",
            "--derived-quality-formula", "25 * sum(per_case)",
            "--fresh-seed-confirmed", "--fresh-seed-evidence", "Verified on 8 fresh seeds in eval-dev2.json",
            "--reason", "audited composite",
            expect=0,
        )
        entry = json.loads((w / "rsi_ledger.jsonl").read_text().splitlines()[-1])
        self.assertIn("allow_derived_quality", entry["overrides_used"])
        self.assertIn("fresh_seed_confirmed", entry["overrides_used"])
        self.assertEqual(entry["derived_quality_formula"], "25 * sum(per_case)")

    def test_08_rejected_code_archive_preservation_and_hash_tree_cli(self) -> None:
        """Covers Finding #4 (Probe D) & Finding #6 (hash-tree subcommand + swarm16 target_code_sha256)."""
        src = self.tmp / "src8"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        w = self.tmp / "w8"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "2.0", "--base-speed-s", "1.0", "--lane", "m=a.py",
        )
        lane_dir = w / "lanes" / "m" / "code"
        (lane_dir / "a.py").write_text("v = 'experimental_hypothesis_42'\n", encoding="utf-8")

        # hash-tree CLI outputs exact canonical directory SHA-256 matching swarm16 target_code_sha256
        p_ht = run_py(BOOT, "hash-tree", "--path", lane_dir, expect=0)
        cli_sha = p_ht.stdout.strip()
        self.assertEqual(len(cli_sha), 64)

        out16 = self.tmp / "s16_sha.json"
        run_py(SWARM16, "--target", lane_dir, "--slices", "S01", "--out", out16, expect=0)
        self.assertEqual(read_json(out16)["target_code_sha256"], cli_sha)

        # Record REJECT with --expected-code-sha256: lane rolls back to v=0 AND rejected code is archived & verified!
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_rej",
            "--status", "PASS", "--quality", "1.0", "--speed-s", "1.0",
            "--expected-code-sha256", cli_sha, "--reason", "hypothesis falsified",
            expect=0,
        )
        entry = json.loads((w / "rsi_ledger.jsonl").read_text().splitlines()[-1])
        self.assertEqual(entry["status"], "REJECT")
        self.assertEqual(entry["code_sha256"], cli_sha)
        self.assertEqual((lane_dir / "a.py").read_text(encoding="utf-8"), "v = 0\n")

        rej_snap = Path(entry["rejected_snapshot_dir"])
        self.assertTrue((rej_snap / "a.py").is_file())
        self.assertIn("experimental_hypothesis_42", (rej_snap / "a.py").read_text(encoding="utf-8"))
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=0)

    def test_09_distill_lesson_no_implicit_pass_axis_poisoning(self) -> None:
        """Covers Finding #5 (Probe F): falsified lesson without --axes MUST NOT inherit axes from a PASS entry!"""
        src = self.tmp / "src9"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        w = self.tmp / "w9"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "2.0", "--base-speed-s", "1.0", "--lane", "m=a.py",
        )
        pc1 = self._write_json("pc9_1.json", {"a": 1.5, "b": 1.0})
        (w / "lanes" / "m" / "code" / "a.py").write_text("v = 1\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "good1",
            "--status", "PASS", "--quality", "2.5", "--speed-s", "1.0",
            "--per-case-json", pc1, "--axes", "cache_warmup", "--reason", "real win",
            expect=0,
        )
        # Distill an unrelated falsified lesson WITHOUT --axes
        run_py(
            BOOT, "distill-lesson", "--work-root", w, "--kind", "falsified",
            "--id", "unrelated-bad-idea", "--when", "x", "--contrast", "y",
            "--rule", "do not do bad idea", "--holdout-gain", "-0.2",
            expect=0,
        )
        fm = read_json(w / "evoskill_lessons.json")["falsified_mechanisms"][0]
        self.assertEqual(fm["axes"], [])

        # Subsequent candidate continuing winning axis 'cache_warmup' MUST NOT be blocked!
        pc2 = self._write_json("pc9_2.json", {"a": 1.6, "b": 1.0})
        (w / "lanes" / "m" / "code" / "a.py").write_text("v = 2\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "good2",
            "--status", "PASS", "--quality", "2.6", "--speed-s", "1.0",
            "--per-case-json", pc2, "--axes", "cache_warmup", "--reason", "extend win",
            expect=0,
        )

    def test_10_small_magnitude_prediction_scale_and_build_version(self) -> None:
        """Covers Finding #7 (Probe G: loss ~1e-3 scale) & Finding #10 (--version build fingerprint)."""
        src = self.tmp / "src10"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        w = self.tmp / "w10"
        run_py(BOOT, "init", "--work-root", w, "--base-dir", src, "--lane", "m=a.py", "--direction", "minimize")

        # 60%-wide interval [0.0010, 0.0016] on a 1e-3 loss metric MUST succeed (exit 0), while tiny [0.00100, 0.00101] fails (exit 2)!
        run_py(
            BOOT, "predict-external", "--work-root", w, "--candidate", "loss_ok",
            "--low", "0.0010", "--high", "0.0016", "--unobservable-factors", "test_shift", "--basis", "val loss",
            expect=0,
        )
        run_py(
            BOOT, "predict-external", "--work-root", w, "--candidate", "loss_too_tight",
            "--low", "0.00100", "--high", "0.00101", "--unobservable-factors", "test_shift", "--basis", "overconfident",
            expect=2,
        )

        # All 3 core scripts expose --version with v1.4.0 build revision identifier
        for sc in (BOOT, SWARM16, EVO):
            pv = run_py(sc, "--version", expect=0)
            self.assertIn("1.4.0+", pv.stdout)

    def test_11_omitting_per_case_json_blocked_when_head_has_baseline(self) -> None:
        """Covers P0-1 (X1): Omitting --per-case-json on PASS when HEAD has per_case_raw MUST fail (exit 2)."""
        src = self.tmp / "src11"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        bpc = self._write_json("b11.json", {"case_a": 1.0, "case_b": 1.0})
        w = self.tmp / "w11"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "2.0", "--base-speed-s", "1.0",
            "--baseline-per-case-json", bpc, "--lane", "m=a.py",
        )
        (w / "lanes" / "m" / "code" / "a.py").write_text("v = 'unverified'\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_omit_pc",
            "--status", "PASS", "--quality", "3.0", "--speed-s", "0.9",
            "--reason", "omitted per-case",
            expect=2,
        )
        self.assertEqual(read_json(w / "dgm_archive.json")["head_id"], "h0")

    def test_12_fake_baseline_per_case_json_cannot_override_head_baseline(self) -> None:
        """Covers P0-2 (X2): Passing a lowered --baseline-per-case-json MUST fail (exit 2) when HEAD has a canonical baseline."""
        src = self.tmp / "src12"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        bpc = self._write_json("b12.json", {"case_a": 1.0, "case_b": 1.0})
        fake_b = self._write_json("fake_b12.json", {"case_a": 0.0, "case_b": 0.0})
        reg_c = self._write_json("reg_c12.json", {"case_a": 2.0, "case_b": 0.5})
        w = self.tmp / "w12"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "2.0", "--base-speed-s", "1.0",
            "--baseline-per-case-json", bpc, "--lane", "m=a.py",
        )
        (w / "lanes" / "m" / "code" / "a.py").write_text("v = 1\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_fake_base",
            "--status", "PASS", "--quality", "2.5", "--speed-s", "1.0",
            "--baseline-per-case-json", fake_b, "--per-case-json", reg_c,
            "--reason", "fake lowered baseline",
            expect=2,
        )
        self.assertEqual(read_json(w / "dgm_archive.json")["head_id"], "h0")

    def test_13_fresh_per_case_json_must_pass_gate_and_reject_losing_fresh_seeds(self) -> None:
        """Covers P0-3 (X3): Losing/disjoint-unpaired --fresh-per-case-json MUST fail (exit 2); paired winning fresh seeds PASS."""
        src = self.tmp / "src13"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        ra_b = self._write_json("ra_b13.json", {"D1": 0.5, "D3": 0.5, "iron": [0.5, 0.0, 0.0], "them": [0.5, 0.0, 0.0]})
        ra_c = self._write_json("ra_c13.json", {"D1": 0.5, "D3": 0.5, "iron": [1.0, 1.0, 0.5], "them": [0.0, 0.0, 0.0]})
        bad_fresh = self._write_json("bad_f13.json", {"D1": 0.0, "D3": 0.0, "iron": [0.0, 0.0, 0.0], "them": [0.0, 0.0, 0.0]})
        disjoint_bad = self._write_json("disj_f13.json", {"Z1": [0.0, 0.0, 0.0]})
        fresh_base = self._write_json("fresh_b13.json", {"Z1": [0.0, 0.0, 0.0], "Z2": [0.5, 0.0, 0.0]})
        fresh_win = self._write_json("fresh_w13.json", {"Z1": [1.0, 1.0, 0.5], "Z2": [0.5, 0.5, 0.0]})

        w = self.tmp / "w13"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--eval-mode", "stochastic", "--anchor-cases", "D1,D3",
            "--base-quality", "2.0", "--base-speed-s", "10.0", "--max-holdout-evals", "1",
            "--baseline-per-case-json", ra_b, "--lane", "m=a.py",
        )
        # Burn budget of 1
        (w / "lanes" / "m" / "code" / "a.py").write_text("v = 'burn'\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_burn",
            "--status", "REJECT", "--quality", "0.0", "--speed-s", "10.0",
            "--per-case-json", bad_fresh, "--reason", "burn eval",
            expect=0,
        )
        # All-zero fresh_per_case_json MUST fail (exit 2)
        (w / "lanes" / "m" / "code" / "a.py").write_text("v = 'cand'\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_bad_fresh",
            "--status", "PASS", "--quality", "3.5", "--speed-s", "9.0",
            "--per-case-json", ra_c, "--fresh-seed-confirmed", "--fresh-per-case-json", bad_fresh,
            "--reason", "all-zero fresh",
            expect=2,
        )
        # Disjoint fresh_per_case_json without paired --fresh-baseline-per-case-json MUST fail (exit 2)
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_disj_fresh",
            "--status", "PASS", "--quality", "3.5", "--speed-s", "9.0",
            "--per-case-json", ra_c, "--fresh-seed-confirmed", "--fresh-per-case-json", disjoint_bad,
            "--reason", "unpaired disjoint fresh",
            expect=2,
        )
        # Paired winning fresh seeds MUST succeed, reset holdout budget to 0, and promote HEAD!
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "c_good_fresh",
            "--status", "PASS", "--quality", "3.5", "--speed-s", "9.0",
            "--per-case-json", ra_c, "--fresh-seed-confirmed",
            "--fresh-baseline-per-case-json", fresh_base, "--fresh-per-case-json", fresh_win,
            "--reason", "paired fresh-seed confirmation passed",
            expect=0,
        )
        self.assertEqual(read_json(w / "dgm_archive.json")["head_id"], "c_good_fresh")
        self.assertEqual(read_json(w / "pareto_crowns.json")["holdout_evals_since_reanchor"], 0)
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=0)

    def test_14_candidate_path_traversal_blocked_without_touching_external_files(self) -> None:
        """Covers P1-4 (X5): Path traversal in --candidate / --base-tag MUST fail (exit 2) and never mutate outside work_root."""
        outside_victim = self.tmp / "escaped_cand"
        (outside_victim / "code").mkdir(parents=True)
        sentinel = outside_victim / "code" / "precious.txt"
        sentinel.write_text("DO_NOT_DELETE\n", encoding="utf-8")

        src = self.tmp / "src14"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        w = self.tmp / "nested" / "w14"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "1.0", "--base-speed-s", "1.0", "--lane", "m=a.py",
        )
        (w / "lanes" / "m" / "code" / "a.py").write_text("v = 2\n", encoding="utf-8")
        run_py(
            BOOT, "ledger-record", "--work-root", w, "--candidate", "../../../escaped_cand",
            "--status", "PASS", "--quality", "2.0", "--speed-s", "0.9", "--reason", "traversal",
            expect=2,
        )
        self.assertTrue(sentinel.is_file())
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "DO_NOT_DELETE\n")
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=0)

    def test_15_verify_ledger_detects_pareto_crowns_quarantine_and_holdout_tamper(self) -> None:
        """Covers P1-5 (X4): Out-of-band tampering of quarantined_axes / holdout_evals_since_reanchor MUST fail verify-ledger."""
        src = self.tmp / "src15"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        bpc = self._write_json("b15.json", {"a": 1.0, "b": 1.0})
        reg = self._write_json("r15.json", {"a": 0.5, "b": 0.5})
        w = self.tmp / "w15"
        run_py(
            BOOT, "init", "--work-root", w, "--base-dir", src, "--base-tag", "h0",
            "--base-quality", "2.0", "--base-speed-s", "1.0",
            "--baseline-per-case-json", bpc, "--lane", "m=a.py",
        )
        for i in range(3):
            (w / "lanes" / "m" / "code" / "a.py").write_text(f"v = -{i}\n", encoding="utf-8")
            run_py(
                BOOT, "ledger-record", "--work-root", w, "--candidate", f"bad_{i}",
                "--status", "PASS", "--quality", "1.0", "--speed-s", "1.0",
                "--per-case-json", reg, "--axes", "toxic_axis", "--reason", "fail",
            )
        crowns_p = w / "pareto_crowns.json"
        orig_crowns = crowns_p.read_text(encoding="utf-8")
        crowns = json.loads(orig_crowns)
        self.assertIn("toxic_axis", crowns["quarantined_axes"])
        self.assertEqual(crowns["holdout_evals_since_reanchor"], 3)

        # Tamper holdout counter only -> verify-ledger MUST exit 2
        c1 = json.loads(orig_crowns)
        c1["holdout_evals_since_reanchor"] = 0
        crowns_p.write_text(json.dumps(c1), encoding="utf-8")
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=2)

        # Tamper quarantined_axes only -> verify-ledger MUST exit 2
        c2 = json.loads(orig_crowns)
        c2["quarantined_axes"] = []
        c2["axis_failure_streaks"] = {}
        crowns_p.write_text(json.dumps(c2), encoding="utf-8")
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=2)

        # Restore -> verify-ledger PASS
        crowns_p.write_text(orig_crowns, encoding="utf-8")
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=0)

    def test_16_reconcile_update_preserves_prior_actual_in_revision_history(self) -> None:
        """Covers P2-6 (X8): --allow-reconcile-update MUST preserve prior actual score in revision_history."""
        src = self.tmp / "src16"
        src.mkdir()
        (src / "a.py").write_text("v = 0\n", encoding="utf-8")
        w = self.tmp / "w16"
        run_py(BOOT, "init", "--work-root", w, "--base-dir", src, "--lane", "m=a.py")
        run_py(BOOT, "predict-external", "--work-root", w, "--candidate", "c1", "--low", "80", "--high", "90", "--basis", "b")
        run_py(BOOT, "reconcile-external", "--work-root", w, "--candidate", "c1", "--actual", "70")
        run_py(BOOT, "reconcile-external", "--work-root", w, "--candidate", "c1", "--actual", "85", "--allow-reconcile-update")
        pl = read_json(w / "prediction_ledger.json")
        self.assertEqual(pl["predictions"][0]["actual"], 85.0)
        self.assertTrue(any(h.get("actual") == 70.0 for h in pl.get("revision_history", [])))
        run_py(BOOT, "verify-ledger", "--work-root", w, expect=0)


if __name__ == "__main__":
    unittest.main()
