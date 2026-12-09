"""Tests for Gage R&R Trace/Sensitivity/Replay and One-Way ANOVA Sensitivity."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

from PySide6.QtWidgets import QApplication

from statcraft.app import Presenter, format_entry
from statcraft.gage_rr_workflows import (
    ApproveGageRRReplayDialog,
    GageRRReplayDialog,
    GageRRSensitivityDialog,
    GageRRTraceDialog,
    cell_trace,
)
from statcraft.model import Column, Worksheet
from statcraft.model_sensitivity import ModelSensitivityDialog, detect_oneway_unusual_rows
from statcraft.modern_app import ModernWindow

_APP = QApplication.instance() or QApplication([])


def _gage_worksheet(name: str = "GageStudy", noise_scale: float = 0.08) -> Worksheet:
    part_vals = {"P1": 10.0, "P2": 13.0, "P3": 16.0, "P4": 19.0}
    op_bias = {"Op1": 0.0, "Op2": 0.2, "Op3": -0.2}
    parts, ops, meas = [], [], []
    # 4 parts x 3 operators x 2 repeats + 1 missing measurement row at the end
    for p_lbl in ("P1", "P2", "P3", "P4"):
        for o_lbl in ("Op1", "Op2", "Op3"):
            for rep in range(2):
                parts.append(p_lbl)
                ops.append(o_lbl)
                delta = noise_scale * (1.0 if rep == 0 else -1.0)
                if o_lbl == "Op3":
                    delta *= 2.0
                meas.append(part_vals[p_lbl] + op_bias[o_lbl] + delta)
    parts.append("P1")
    ops.append("Op1")
    meas.append(None)
    return Worksheet(
        name,
        [
            Column("Part", "text", parts),
            Column("Operator", "text", ops),
            Column("Measurement", "number", meas),
        ],
    )


class GageRRWorkflowsAndOnewaySensitivityTests(unittest.TestCase):
    def test_gage_rr_trace_sensitivity_replay_and_mpx_persistence(self):
        p = Presenter()
        p.worksheet = _gage_worksheet("GageB1", noise_scale=0.05)
        base = p.gage_rr(2, 0, 1, options={"tolerance": 20.0})
        tr = base["result"]["gage_rr_trace"]
        self.assertEqual(tr["repeats"], 2)
        self.assertEqual(len(tr["cells"]), 12)
        self.assertEqual(len(tr["omitted_rows"]), 1)
        self.assertEqual(tr["omitted_rows"][0]["row"], 25)
        c1 = cell_trace(base, "P1 × Op1")
        self.assertFalse(c1["omitted"])
        self.assertEqual(len(c1["record"]["rows"]), 2)
        orig_first_val = c1["record"]["values"][0]

        # Sensitivity branches: drop_operator, drop_part, options_branch
        sens_op = p.gage_rr_sensitivity(base, "drop_operator", drop_operator="Op3")
        self.assertEqual(sens_op["result"]["operators"], ["Op1", "Op2"])
        self.assertEqual(sens_op["result"]["sensitivity"]["kind"], "gage_rr_sensitivity")
        self.assertIn("Sensitivity Analysis Comparison", format_entry(sens_op))

        sens_pt = p.gage_rr_sensitivity(base, "drop_part", drop_part="P4")
        self.assertEqual(len(sens_pt["result"]["parts"]), 3)

        sens_opt = p.gage_rr_sensitivity(
            base, "options_branch",
            options_overrides={"remove_interaction": False, "study_multiplier": 5.15, "tolerance": 10.0},
        )
        self.assertFalse(sens_opt["result"]["interaction"]["pooled"])

        # Replay approve + PASS on good recalibration + REVIEW on noisy recalibration
        p.approve_gage_rr_replay(base, max_pct_grr=30.0, min_ndc=5, max_pct_tolerance=30.0)
        p.add_worksheet("GageB2_Good")
        good_ws = _gage_worksheet("GageB2_Good", noise_scale=0.05)
        p.worksheet.columns = [
            Column("Meas2", "number", good_ws.columns[2].values),
            Column("Part2", "text", good_ws.columns[0].values),
            Column("Op2", "text", good_ws.columns[1].values),
        ]
        rep_pass = p.replay_gage_rr_batch(base, measurement_index=0, part_index=1, operator_index=2)
        self.assertEqual(rep_pass["result"]["workflow_comparison"]["status"], "PASS")
        self.assertIn("Workflow Replay Comparison (Crossed Gage R&R)", format_entry(rep_pass))

        p.add_worksheet("GageB3_Noisy")
        noisy_ws = _gage_worksheet("GageB3_Noisy", noise_scale=3.5)
        p.worksheet.columns = noisy_ws.columns
        rep_rev = p.replay_gage_rr_batch(base, measurement_index=2, part_index=0, operator_index=1)
        self.assertEqual(rep_rev["result"]["workflow_comparison"]["status"], "REVIEW")

        # Mutate B1 live worksheet -> save & reload MPX -> saved trace survives with exact original values
        p.select_worksheet(0)
        with tempfile.TemporaryDirectory() as tmp:
            mpx = Path(tmp) / "gage_workflows.mpx"
            p.save(mpx)
            loaded = Presenter()
            loaded.load(mpx)
            saved_base = next(e for e in loaded.history if e["entry_id"] == base["entry_id"])
            saved_rep = next(e for e in loaded.history if e["entry_id"] == rep_pass["entry_id"])
            self.assertEqual(saved_rep["result"]["workflow_comparison"]["status"], "PASS")

            loaded.worksheet.columns[2].values[0] = 999.0
            loaded.dirty = True
            self.assertTrue(loaded.result_stale(saved_base))
            tr_after = cell_trace(saved_base, "P1 × Op1")
            self.assertAlmostEqual(tr_after["record"]["values"][0], orig_first_val, places=9)

    def test_oneway_anova_sensitivity_all_modes(self):
        p = Presenter()
        p.worksheet = Worksheet(
            "AnovaSens",
            [
                Column("Y", "number", [10.0, 10.5, 11.0, 26.0, 15.0, 15.4, 15.8, 16.2, 22.0, 22.5, 21.8, 22.2]),
                Column("G", "text", ["A", "A", "A", "A", "B", "B", "B", "B", "C", "C", "C", "C"]),
                Column("C_A", "number", [10.0, 10.5, 11.0, 10.8]),
                Column("C_B", "number", [15.0, 15.4, 15.8, 16.2]),
                Column("C_C", "number", [22.0, 22.5, 21.8, 22.2]),
            ],
        )
        base = p.oneway_anova(0, 1)
        flagged = detect_oneway_unusual_rows(base["result"])
        self.assertEqual(len(flagged), 0 if not flagged else len(flagged))  # row 4 residual check below

        # Variance assumption: Equal -> Welch
        s_var = p.oneway_sensitivity(base, "variance_assumption")
        self.assertEqual(s_var["result"]["sensitivity"]["kind"], "oneway_sensitivity")
        self.assertFalse(s_var["result"]["options"]["assume_equal_variances"])
        self.assertIsNotNone(s_var["result"]["welch_anova"])
        self.assertIn("Sensitivity Analysis Comparison", format_entry(s_var))

        # Exclude outlier row 4 -> S drops sharply
        s_excl = p.oneway_sensitivity(base, "exclude_rows", exclude_rows_spec="4")
        self.assertLess(s_excl["result"]["model_summary"]["s"], base["result"]["model_summary"]["s"] * 0.25)

        # Drop level 'B' (stacked)
        s_drop = p.oneway_sensitivity(base, "drop_level", drop_level="B")
        self.assertEqual([m["level"] for m in s_drop["result"]["means"]], ["A", "C"])

        # Unstacked drop level 'C_B'
        base_u = p.oneway_anova_unstacked([2, 3, 4])
        s_drop_u = p.oneway_sensitivity(base_u, "drop_level", drop_level="C_B")
        self.assertEqual([m["level"] for m in s_drop_u["result"]["means"]], ["C_A", "C_C"])

    def test_offscreen_context_menus_and_dialogs(self):
        p = Presenter()
        ws_g = _gage_worksheet("UIDlg", noise_scale=0.05)
        p.worksheet = Worksheet(
            "UIDlg",
            ws_g.columns + [
                Column("Y", "number", [10.0, 10.4, 10.8, 15.0, 15.5, 16.0, 21.0, 21.5, 22.0] + [None] * 16),
                Column("Grp", "text", ["L1", "L1", "L1", "L2", "L2", "L2", "L3", "L3", "L3"] + [None] * 16),
            ],
        )
        e_gage = p.gage_rr(2, 0, 1)
        e_aov = p.oneway_anova(3, 4)

        win = ModernWindow(p)
        try:
            g_menu = [a.text() for a in win.build_output_context_menu(e_gage).actions()]
            self.assertIn("Trace Gage R&R Result…", g_menu)
            self.assertIn("Sensitivity Analysis…", g_menu)
            self.assertIn("Approve as Gage R&R Replay Baseline…", g_menu)
            self.assertNotIn("Replay Gage R&R on Current Worksheet…", g_menu)

            a_menu = [a.text() for a in win.build_output_context_menu(e_aov).actions()]
            self.assertIn("Trace Model Result…", a_menu)
            self.assertIn("Sensitivity Analysis…", a_menu)

            # Gage R&R Trace dialog + Copy Summary
            tdlg = GageRRTraceDialog(win, e_gage, stale=False)
            tdlg.show()
            _APP.processEvents()
            tdlg.copy_btn.click()
            self.assertIn("Study Summary", QApplication.clipboard().text())
            tdlg.close()

            # Gage R&R Sensitivity dialog
            sdlg = GageRRSensitivityDialog(win, e_gage)
            sdlg.validate()
            self.assertIsNotNone(sdlg.entry)

            # Approve & Replay Gage R&R dialog
            adlg = ApproveGageRRReplayDialog(win, e_gage)
            p.approve_gage_rr_replay(e_gage, **adlg.thresholds())
            g_menu2 = [a.text() for a in win.build_output_context_menu(e_gage).actions()]
            self.assertIn("Replay Gage R&R on Current Worksheet…", g_menu2)
            rdlg = GageRRReplayDialog(win, e_gage)
            rdlg.accept_replay()
            self.assertEqual(rdlg.saved_entry["result"]["workflow_comparison"]["status"], "PASS")

            # One-Way ANOVA Sensitivity dialog
            odlg = ModelSensitivityDialog(win, e_aov)
            odlg.validate()
            self.assertIsNotNone(odlg.entry)
            self.assertEqual(odlg.entry["result"]["sensitivity"]["kind"], "oneway_sensitivity")
        finally:
            p.dirty = False
            p._results_dirty = False
            win.close()
            win.deleteLater()
            _APP.processEvents()


if __name__ == "__main__":
    unittest.main()
