"""Tests for OLS Regression and Factorial DOE Sensitivity Analysis."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTableWidget

from statcraft.app import Presenter, format_entry
from statcraft.model import Column, Worksheet
from statcraft.model_sensitivity import ModelSensitivityDialog, detect_unusual_rows
from statcraft.modern_app import ModernWindow

_APP = QApplication.instance() or QApplication([])


class ModelSensitivityTests(unittest.TestCase):
    def _regression_outlier_worksheet(self) -> Worksheet:
        x1 = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
        x2 = [2.0, 1.0, 3.0, 5.0, 4.0, 6.0, 8.0, 7.0, 9.0, 10.0]
        y = [3.0 + 2.0 * a - 0.5 * b + (0.05 if i % 2 == 0 else -0.05) for i, (a, b) in enumerate(zip(x1, x2))]
        # Inject strong Y outlier at row 7 (0-based index 6)
        y[6] = y[6] + 25.0
        return Worksheet(
            "RegOutlier",
            [
                Column("X1", "number", x1),
                Column("X2", "number", x2),
                Column("Y", "number", y),
            ],
        )

    def test_regression_exclude_outlier_and_model_structure_and_mpx_roundtrip(self):
        p = Presenter()
        p.worksheet = self._regression_outlier_worksheet()
        baseline = p.multiple_regression(2, [0, 1], model_terms=[[0], [1], [0, 1]])
        flagged = detect_unusual_rows(baseline["result"])
        self.assertTrue(any(item["row"] == 7 and "R" in item["flags"] for item in flagged))

        # Exclude row 7 -> S drops dramatically, R-sq rises, conclusions populated
        scen_excl = p.regression_sensitivity(baseline, "exclude_rows", exclude_rows_spec="7")
        sens = scen_excl["result"]["sensitivity"]
        self.assertEqual(sens["kind"], "regression_sensitivity")
        self.assertEqual(scen_excl["result"]["excluded_rows"], [7])
        self.assertEqual(scen_excl["recipe"]["parameters"]["exclude_rows"], [7])
        self.assertLess(
            scen_excl["result"]["residual_stdev"],
            baseline["result"]["residual_stdev"] * 0.25,
        )
        self.assertGreater(scen_excl["result"]["r_squared"], baseline["result"]["r_squared"])
        crit_map = {c["criterion"]: c for c in sens["conclusions"]}
        self.assertEqual(crit_map["Observations (N)"]["status"], "Changed")
        self.assertEqual(crit_map["Residual Std Error (S)"]["status"], "Changed")
        self.assertIn("Sensitivity Analysis Comparison", format_entry(scen_excl))

        # Model structure branch: drop interaction X1*X2
        scen_struct = p.regression_sensitivity(baseline, "model_structure", drop_terms=[[0, 1]])
        self.assertEqual(scen_struct["result"]["sensitivity"]["mode"], "model_structure")
        self.assertEqual(scen_struct["recipe"]["parameters"]["model_terms"], [[0], [1]])

        # Drop-last-predictor validation guard
        with self.assertRaisesRegex(ValueError, "At least one"):
            p.regression_sensitivity(baseline, "model_structure", drop_predictors=[0, 1])

        # Save to .mpx -> reopen -> rerun preserves excluded rows & sensitivity conclusions
        with tempfile.TemporaryDirectory() as tmp:
            mpx_path = Path(tmp) / "reg_sensitivity.mpx"
            p.save(mpx_path)
            loaded = Presenter()
            loaded.load(mpx_path)
            saved_excl = next(e for e in loaded.history if e["entry_id"] == scen_excl["entry_id"])
            self.assertEqual(saved_excl["result"]["sensitivity"]["conclusions"], sens["conclusions"])
            self.assertEqual(saved_excl["recipe"]["parameters"]["exclude_rows"], [7])
            rerun = loaded.rerun_result(saved_excl)
            self.assertEqual(rerun["result"]["excluded_rows"], [7])
            self.assertEqual(rerun["result"]["count"], 9)

    def test_factorial_sensitivity_exclude_rows_drop_interaction_and_toggle_blocks(self):
        p = Presenter()
        p.create_factorial(
            [{"name": "Temp", "low": -1, "high": 1}, {"name": "Time", "low": -1, "high": 1}],
            replicates=2,
            blocks=2,
            seed=11,
            randomize=False,
        )
        ws = p.worksheet
        y = [
            20.0 + 3.0 * r[4] + 2.0 * r[5] + (4.0 if r[3] == 1 else -4.0) + (0.05 if i % 2 == 0 else -0.05)
            for i, r in enumerate(ws.row(k) for k in range(ws.row_count))
        ]
        # Inject one bad run at row 1
        y[0] += 18.0
        ws.columns.append(Column("Yield", "number", y))

        baseline = p.analyze_factorial(6, [4, 5], max_order=2, include_blocks=True)
        scen_excl = p.factorial_sensitivity(baseline, "exclude_rows", exclude_rows_spec=[1])
        self.assertEqual(scen_excl["result"]["sensitivity"]["kind"], "factorial_sensitivity")
        self.assertEqual(scen_excl["result"]["excluded_rows"], [1])
        self.assertLess(
            scen_excl["result"]["residual_stdev"],
            baseline["result"]["residual_stdev"] * 0.5,
        )

        # Drop interaction Temp*Time + toggle Blocks off
        scen_struct = p.factorial_sensitivity(
            baseline,
            "model_structure",
            drop_terms=[[0, 1]],
            toggle_blocks=True,
        )
        self.assertFalse(scen_struct["result"]["include_blocks"])
        self.assertEqual(scen_struct["result"]["selected_terms"], [[0], [1]])
        self.assertEqual(scen_struct["result"]["sensitivity"]["mode"], "model_structure")

    def test_model_sensitivity_dialog_offscreen_context_menu_and_report_rendering(self):
        p = Presenter()
        p.worksheet = self._regression_outlier_worksheet()
        baseline = p.multiple_regression(2, [0, 1])

        win = ModernWindow(p)
        try:
            menu = win.build_output_context_menu(baseline)
            act_texts = [a.text() for a in menu.actions()]
            self.assertIn("Sensitivity Analysis…", act_texts)

            dlg = ModelSensitivityDialog(win, baseline)
            dlg.show()
            _APP.processEvents()
            self.assertFalse(dlg.error.isVisible())

            # Empty exclusion -> inline AutoErrorLabel & preserves history
            hist_before = len(p.history)
            dlg.validate()
            self.assertTrue(dlg.error.isVisible())
            self.assertEqual(len(p.history), hist_before)

            # Check unusual row 7 in list and run
            for i in range(dlg.unusual_list.count()):
                it = dlg.unusual_list.item(i)
                if it.data(Qt.ItemDataRole.UserRole) == 7:
                    it.setCheckState(Qt.CheckState.Checked)
            dlg.validate()
            self.assertIsNotNone(dlg.entry)
            self.assertEqual(dlg.entry["result"]["excluded_rows"], [7])

            content = win.result_tabs.currentWidget().content
            tables = content.findChildren(QTableWidget)
            self.assertTrue(
                any(
                    tbl.horizontalHeaderItem(0) is not None and tbl.horizontalHeaderItem(0).text() == "Criterion"
                    for tbl in tables
                )
            )
        finally:
            p.dirty = False
            p._results_dirty = False
            win.close()
            win.deleteLater()
            _APP.processEvents()


if __name__ == "__main__":
    unittest.main()
