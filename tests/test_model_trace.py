"""Tests for Traceable Modeling Results (Workflow 4) across Regression, Factorial DOE, and One-Way ANOVA."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

from PySide6.QtWidgets import QApplication

from statcraft.app import Presenter
from statcraft.model import Column, Worksheet
from statcraft.model_trace import (
    ModelTraceDialog,
    format_model_trace_summary,
    observation_trace,
)
from statcraft.modern_app import ModernWindow

_APP = QApplication.instance() or QApplication([])


class ModelTraceTests(unittest.TestCase):
    def _regression_worksheet(self) -> Worksheet:
        x1 = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
        mat = ["A", "B", "A", "B", "A", "B", "A", "B", "A", "B"]
        y = [10.0 + 2.0 * a + (3.0 if m == "B" else 0.0) + (0.05 if i % 2 == 0 else -0.05)
             for i, (a, m) in enumerate(zip(x1, mat))]
        # Inject missing value at row 4 (index 3) and strong Y outlier at row 8 (index 7)
        y[3] = None
        y[7] = y[7] + 24.0
        return Worksheet(
            "RegTrace",
            [
                Column("Temp", "number", x1),
                Column("Material", "text", mat),
                Column("Strength", "number", y),
            ],
        )

    def test_regression_trace_continuous_and_categorical_and_excluded(self):
        p = Presenter()
        p.worksheet = self._regression_worksheet()

        # Numeric-only regression with sensitivity exclusion of row 8
        entry_num = p.multiple_regression(2, [0], exclude_rows=[8])
        trace_num = entry_num["result"]["model_trace"]
        self.assertEqual(trace_num["model_family"], "regression")
        self.assertEqual(trace_num["summary"]["n_analyzed"], 8)
        self.assertEqual(trace_num["summary"]["n_omitted"], 2)
        omitted_map = {om["row"]: om["reason"] for om in trace_num["omitted_rows"]}
        self.assertEqual(omitted_map[4], "Missing response or predictor")
        self.assertEqual(omitted_map[8], "Excluded by sensitivity")

        r1 = observation_trace(entry_num, 1)
        self.assertFalse(r1["omitted"])
        rec1 = r1["record"]
        self.assertAlmostEqual(rec1["fit"] + rec1["residual"], rec1["y"], places=9)
        self.assertEqual(rec1["inputs"]["Temp"], 1.0)
        self.assertIn("Model Fit Summary", format_model_trace_summary(trace_num, r1))

        r8 = observation_trace(entry_num, 8)
        self.assertTrue(r8["omitted"])
        self.assertEqual(r8["record"]["reason"], "Excluded by sensitivity")

        # Categorical + continuous regression capturing outlier flag on row 8
        entry_cat = p.multiple_regression(2, [0], categorical_indices=[1])
        r8_cat = observation_trace(entry_cat, "Row 8")
        self.assertFalse(r8_cat["omitted"])
        self.assertEqual(r8_cat["record"]["inputs"]["Material"], "B")
        self.assertIn("R", r8_cat["record"]["flags"])
        self.assertIsNotNone(r8_cat["record"]["cooks_d"])
        self.assertIsNotNone(r8_cat["record"]["leverage"])

    def test_factorial_doe_2level_and_general_full_factorial_trace(self):
        # 2-level factorial with missing response row
        p = Presenter()
        p.create_factorial(
            [{"name": "Temp", "low": 100, "high": 200}, {"name": "Time", "low": 10, "high": 30}],
            replicates=2,
            randomize=False,
        )
        ws = p.worksheet
        y = [
            50.0 + 0.1 * r[4] + 0.5 * r[5] + (0.2 if i % 2 == 0 else -0.2)
            for i, r in enumerate(ws.row(k) for k in range(ws.row_count))
        ]
        y[2] = None  # Omit row 3
        ws.columns.append(Column("Yield", "number", y))
        doe2 = p.analyze_factorial(6, [4, 5], max_order=2)
        trace2 = doe2["result"]["model_trace"]
        self.assertEqual(trace2["model_family"], "factorial")
        self.assertEqual(trace2["summary"]["n_analyzed"], 7)
        self.assertEqual(trace2["summary"]["n_omitted"], 1)
        obs1 = observation_trace(doe2, 1)["record"]
        self.assertAlmostEqual(obs1["fit"] + obs1["residual"], obs1["y"], places=9)
        self.assertIn("Temp", obs1["coded"])
        self.assertIn(obs1["coded"]["Temp"], (-1.0, 1.0))

        # General full factorial (3x2 mixed levels)
        from itertools import product
        runs = list(product(("Low", "Med", "High"), ("T1", "T2"))) * 2
        speed_eff = {"Low": 0.0, "Med": 4.0, "High": 8.0}
        p_gen = Presenter()
        p_gen.worksheet = Worksheet(
            "GenFactorialTrace",
            [
                Column("Speed", "text", [s for s, _ in runs]),
                Column("Tool", "text", [t for _, t in runs]),
                Column(
                    "Finish",
                    "number",
                    [
                        20.0 + speed_eff[s] + (2.0 if t == "T2" else 0.0) + (0.1 if i % 2 == 0 else -0.1)
                        for i, (s, t) in enumerate(runs)
                    ],
                ),
            ],
        )
        p_gen.define_custom_factorial([0, 1], "general_full")
        doeg = p_gen.analyze_factorial(2, [0, 1], max_order=2)
        obs_g = observation_trace(doeg, 1)["record"]
        self.assertAlmostEqual(obs_g["fit"] + obs_g["residual"], obs_g["y"], places=9)
        self.assertIn("Speed", obs_g["inputs"])

    def test_oneway_anova_stacked_and_unstacked_trace(self):
        p = Presenter()
        p.worksheet = Worksheet(
            "AnovaTrace",
            [
                Column("Resp", "number", [10.0, 12.0, None, 20.0, 22.0, 24.0]),
                Column("Grp", "text", ["A", "A", "A", "B", "B", "B"]),
                Column("G1", "number", [10.0, 12.0, 14.0]),
                Column("G2", "number", [20.0, 22.0, 24.0]),
            ],
        )
        stacked = p.oneway_anova(0, 1)
        tr_s = stacked["result"]["model_trace"]
        self.assertEqual(tr_s["model_family"], "oneway_anova")
        self.assertEqual(tr_s["summary"]["n_analyzed"], 5)
        self.assertEqual(tr_s["summary"]["n_omitted"], 1)
        self.assertEqual(tr_s["omitted_rows"][0]["row"], 3)
        obs2 = observation_trace(stacked, 2)["record"]
        self.assertEqual(obs2["group"], "A")
        self.assertAlmostEqual(obs2["fit"], 11.0, places=9)
        self.assertAlmostEqual(obs2["residual"], 1.0, places=9)
        self.assertEqual(obs2["group_n"], 2)

        unstacked = p.oneway_anova_unstacked([2, 3])
        tr_u = unstacked["result"]["model_trace"]
        self.assertEqual(tr_u["summary"]["n_analyzed"], 6)
        obs_u = observation_trace(unstacked, "Row 1 (G2)")["record"]
        self.assertEqual(obs_u["group"], "G2")
        self.assertAlmostEqual(obs_u["fit"], 22.0, places=9)
        self.assertAlmostEqual(obs_u["residual"], -2.0, places=9)

    def test_mpx_roundtrip_persists_trace_and_context_menu_dialog_after_mutation(self):
        p = Presenter()
        p.worksheet = self._regression_worksheet()
        reg_entry = p.multiple_regression(2, [0])
        anova_entry = p.oneway_anova(2, 1)
        orig_row1_y = reg_entry["result"]["model_trace"]["observations"][0]["y"]

        with tempfile.TemporaryDirectory() as tmp:
            mpx_path = Path(tmp) / "trace_persist.mpx"
            p.save(mpx_path)

            loaded = Presenter()
            loaded.load(mpx_path)
            saved_reg = next(e for e in loaded.history if e["entry_id"] == reg_entry["entry_id"])
            saved_anova = next(e for e in loaded.history if e["entry_id"] == anova_entry["entry_id"])

            # Mutate live worksheet after reopening .mpx -> result is now stale
            loaded.worksheet.columns[2].values[0] = 999.0
            loaded.dirty = True
            self.assertTrue(loaded.result_stale(saved_reg))

            win = ModernWindow(loaded)
            try:
                menu_reg = win.build_output_context_menu(saved_reg)
                self.assertIn("Trace Model Result…", [a.text() for a in menu_reg.actions()])
                menu_anova = win.build_output_context_menu(saved_anova)
                self.assertIn("Trace Model Result…", [a.text() for a in menu_anova.actions()])

                dlg = ModelTraceDialog(win, saved_reg, stale=True, worksheet=loaded.worksheet)
                dlg.show()
                _APP.processEvents()
                # Verify original saved Y survived live worksheet edit + stale notice is shown
                self.assertIn(f"Y = {orig_row1_y:.6g}", dlg.metrics_label.text())
                self.assertIn("Temp", dlg.inputs_table.item(0, 0).text())

                # Switch to last item (omitted row 4)
                dlg.obs_combo.setCurrentIndex(dlg.obs_combo.count() - 1)
                _APP.processEvents()
                self.assertIn("Omitted", dlg.metrics_label.text())

                # Copy Summary copies plain-text report to clipboard
                dlg.obs_combo.setCurrentIndex(0)
                _APP.processEvents()
                dlg.copy_btn.click()
                _APP.processEvents()
                cb_text = QApplication.clipboard().text()
                self.assertIn("Saved inputs from RegTrace", cb_text)
                self.assertIn("Model Fit Summary", cb_text)
                dlg.close()
            finally:
                loaded.dirty = False
                loaded._results_dirty = False
                win.close()
                win.deleteLater()
                _APP.processEvents()


if __name__ == "__main__":
    unittest.main()
