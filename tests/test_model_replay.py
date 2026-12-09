"""Tests for Batch Workflow Replay (Workflow 6) across OLS Regression, Factorial DOE, and One-Way ANOVA."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

from PySide6.QtWidgets import QApplication

from statcraft.app import Presenter, format_entry
from statcraft.model import Column, Worksheet
from statcraft.model_replay import ApproveModelReplayDialog, ModelReplayDialog
from statcraft.modern_app import ModernWindow

_APP = QApplication.instance() or QApplication([])


class ModelReplayTests(unittest.TestCase):
    def test_regression_replay_with_categorical_and_column_remapping_pass_and_review(self):
        p = Presenter()
        p.worksheet = Worksheet(
            "Batch1",
            [
                Column("Temp", "number", [10, 20, 30, 40, 50, 60, 15, 25, 35, 45]),
                Column("Line", "text", ["L1", "L2"] * 5),
                Column("Yield", "number", [50 + 1.5 * (10 + 10 * i if i < 6 else 15 + 10 * (i - 6)) + (4 if i % 2 else 0)
                                          for i in range(10)]),
            ],
        )
        # Recompute exact clean Yield aligned with Temp + Line + non-collinear residual
        noise1 = [0.2, -0.4, 0.3, -0.1, 0.1, 0.25, -0.35, 0.15, -0.2, 0.05]
        p.worksheet.columns[2].values = [
            50.0 + 1.5 * t + (4.0 if ln == "L2" else 0.0) + noise1[i]
            for i, (t, ln) in enumerate(zip(p.worksheet.columns[0].values, p.worksheet.columns[1].values))
        ]
        baseline = p.multiple_regression(2, [0], categorical_indices=[1], model_terms=[[0], [1]])
        p.approve_model_replay(baseline, min_r_sq=90.0, max_s=2.0, max_p_value=0.05)

        # Stale check rejects approval
        orig_y0 = p.worksheet.columns[2].values[0]
        p.worksheet.columns[2].values[0] = 999.0
        p.dirty = True
        with self.assertRaisesRegex(ValueError, "Rerun"):
            p.approve_model_replay(baseline)
        # Restore baseline worksheet and mark clean for save/reopen test
        p.worksheet.columns[2].values[0] = orig_y0
        p.dirty = False

        # Batch 2 has different column order & renamed columns (YieldB -> Resp, TempB -> X, LineB -> Shift)
        noise2 = [0.15, -0.3, 0.25, -0.15, 0.1, 0.2, -0.25, 0.1, -0.1, 0.05]
        p.add_worksheet("Batch2")
        p.worksheet.columns = [
            Column("Notes", "text", ["ok"] * 10),
            Column("Shift", "text", ["L1", "L2"] * 5),
            Column("TempB", "number", [12, 22, 32, 42, 52, 62, 18, 28, 38, 48]),
            Column("YieldB", "number", [
                51.0 + 1.5 * t + (4.0 if ln == "L2" else 0.0) + noise2[i]
                for i, (t, ln) in enumerate(([12, 22, 32, 42, 52, 62, 18, 28, 38, 48][k], ["L1", "L2"][k % 2]) for k in range(10))
            ]),
        ]
        replayed_pass = p.replay_model_batch(baseline, {"response": 3, "pred_0": 2, "cat_0": 1})
        wc = replayed_pass["result"]["workflow_comparison"]
        self.assertEqual(wc["kind"], "model_replay")
        self.assertEqual(wc["status"], "PASS")
        self.assertTrue(wc["accepted"])
        self.assertIn("Workflow Replay Comparison", format_entry(replayed_pass))
        self.assertIn("Acceptance: PASS", format_entry(replayed_pass))

        # Noisy Batch 3 fails R-sq >= 90% and S <= 2.0 -> REVIEW
        p.add_worksheet("Batch3Noisy")
        p.worksheet.columns = [
            Column("TempC", "number", [10, 20, 30, 40, 50, 60, 70, 80]),
            Column("LineC", "text", ["L1", "L2"] * 4),
            Column("YieldC", "number", [100.0, 20.0, 140.0, 10.0, 130.0, 30.0, 110.0, 40.0]),
        ]
        replayed_review = p.replay_model_batch(baseline, {"response": 2, "pred_0": 0, "cat_0": 1})
        self.assertEqual(replayed_review["result"]["workflow_comparison"]["status"], "REVIEW")
        self.assertFalse(replayed_review["result"]["workflow_comparison"]["accepted"])

        # .mpx save/reopen preserves template and comparison
        with tempfile.TemporaryDirectory() as tmp:
            mpx = Path(tmp) / "replay.mpx"
            p.save(mpx)
            loaded = Presenter()
            loaded.load(mpx)
            saved_rep = next(e for e in loaded.history if e["entry_id"] == replayed_pass["entry_id"])
            self.assertEqual(saved_rep["result"]["workflow_comparison"]["status"], "PASS")
            self.assertIn("workflow_replay", saved_rep["result"])

    def test_factorial_doe_and_oneway_anova_stacked_and_unstacked_replay(self):
        # Factorial DOE replay across batches
        p = Presenter()
        p.create_factorial(
            [{"name": "Temp", "low": -1, "high": 1}, {"name": "Press", "low": -1, "high": 1}],
            replicates=2,
            randomize=False,
        )
        ws1 = p.worksheet
        y1 = [30.0 + 4.0 * r[4] + 2.0 * r[5] + (0.1 if i % 2 == 0 else -0.1)
              for i, r in enumerate(ws1.row(k) for k in range(ws1.row_count))]
        ws1.columns.append(Column("Output", "number", y1))
        doe_base = p.analyze_factorial(6, [4, 5], max_order=2)
        p.approve_model_replay(doe_base, min_r_sq=95.0, max_p_value=0.05)

        p.add_worksheet("DOEBatch2")
        p.worksheet.columns = [
            Column("Temp", "number", [-1, 1, -1, 1, -1, 1, -1, 1]),
            Column("Press", "number", [-1, -1, 1, 1, -1, -1, 1, 1]),
            Column("Output", "number", [24.2, 32.0, 28.1, 36.2, 23.9, 31.8, 27.9, 35.9]),
        ]
        doe_rep = p.replay_model_batch(doe_base, {"response": 2, "factor_0": 0, "factor_1": 1})
        self.assertEqual(doe_rep["result"]["workflow_comparison"]["status"], "PASS")

        # One-Way ANOVA stacked + unstacked replay
        p_a = Presenter()
        p_a.worksheet = Worksheet(
            "AnovaB1",
            [
                Column("Val", "number", [10.0, 11.0, 10.5, 20.0, 21.0, 20.5]),
                Column("Grp", "text", ["A", "A", "A", "B", "B", "B"]),
                Column("G1", "number", [10.0, 11.0, 10.5]),
                Column("G2", "number", [20.0, 21.0, 20.5]),
            ],
        )
        aov_s = p_a.oneway_anova(0, 1)
        p_a.approve_model_replay(aov_s, min_r_sq=90.0, max_p_value=0.01)
        p_a.add_worksheet("AnovaB2")
        p_a.worksheet.columns = [
            Column("Grp", "text", ["A", "A", "A", "B", "B", "B"]),
            Column("Val", "number", [12.0, 12.5, 11.8, 24.0, 24.5, 23.8]),
        ]
        aov_s_rep = p_a.replay_model_batch(aov_s)  # auto-mapped by column names
        self.assertEqual(aov_s_rep["result"]["workflow_comparison"]["status"], "PASS")

        # Unstacked ANOVA
        p_a.select_worksheet(0)
        aov_u = p_a.oneway_anova_unstacked([2, 3])
        p_a.approve_model_replay(aov_u, min_r_sq=90.0, max_p_value=0.01)
        p_a.add_worksheet("AnovaUnstackedB2")
        p_a.worksheet.columns = [
            Column("G1", "number", [9.8, 10.2, 10.1]),
            Column("G2", "number", [22.1, 21.9, 22.3]),
        ]
        aov_u_rep = p_a.replay_model_batch(aov_u)
        self.assertEqual(aov_u_rep["result"]["workflow_comparison"]["status"], "PASS")

    def test_offscreen_context_menu_and_replay_dialogs(self):
        p = Presenter()
        p.worksheet = Worksheet(
            "BatchUI1",
            [
                Column("X", "number", [1, 2, 3, 4, 5, 6, 7, 8]),
                Column("Y", "number", [3.1, 5.0, 6.9, 9.1, 11.0, 13.1, 14.9, 17.0]),
            ],
        )
        base = p.multiple_regression(1, [0])

        win = ModernWindow(p)
        try:
            menu_before = [a.text() for a in win.build_output_context_menu(base).actions()]
            self.assertIn("Approve as Model Replay Baseline…", menu_before)
            self.assertNotIn("Replay Model on Current Worksheet…", menu_before)

            dlg_app = ApproveModelReplayDialog(win, base)
            dlg_app.use_r_sq.setChecked(True)
            dlg_app.min_r_sq.setValue(95.0)
            p.approve_model_replay(base, **dlg_app.thresholds())

            menu_after = [a.text() for a in win.build_output_context_menu(base).actions()]
            self.assertIn("Replay Model on Current Worksheet…", menu_after)

            p.add_worksheet("BatchUI2")
            p.worksheet.columns = [
                Column("X", "number", [1, 2, 3, 4, 5, 6]),
                Column("Y", "number", [3.0, 5.1, 7.0, 8.9, 11.1, 13.0]),
            ]
            win.refresh()
            dlg_rep = ModelReplayDialog(win, base)
            dlg_rep.show()
            _APP.processEvents()
            self.assertTrue(dlg_rep.buttons.button(dlg_rep.buttons.StandardButton.Ok).isEnabled())
            dlg_rep.accept_replay()
            self.assertIsNotNone(dlg_rep.saved_entry)
            self.assertEqual(dlg_rep.saved_entry["result"]["workflow_comparison"]["status"], "PASS")
            dlg_rep.close()
        finally:
            p.dirty = False
            p._results_dirty = False
            win.close()
            win.deleteLater()
            _APP.processEvents()


if __name__ == "__main__":
    unittest.main()
