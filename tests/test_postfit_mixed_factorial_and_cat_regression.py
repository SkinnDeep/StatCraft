"""Regression tests for post-fit tools on mixed-level factorial and categorical regression models."""
from __future__ import annotations

from itertools import product
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QComboBox

from statcraft import settings_scope
from statcraft.app import Presenter
from statcraft.doe import create_factorial
from statcraft.model import Column, Worksheet
from statcraft.model_plots import (
    discover_models as plot_discover_models,
    factorial_plots,
    model_contour_plot,
    model_surface_plot,
)
from statcraft.modern_app import ModernWindow
from statcraft.optimizer import discover_models as opt_discover_models, optimize
from statcraft.prediction import model_spec, predict
from statcraft.prediction_dialogs import PredictDialog
from statcraft.r_verification import build_script as build_r_script, supports as r_supports
from statcraft.xlsx_verification import build_workbook as build_xlsx_workbook, supports as xlsx_supports


_APP = QApplication.instance() or QApplication([])


def _find_rscript() -> str | None:
    env = os.environ.get("STATCRAFT_QA_RSCRIPT")
    if env and Path(env).exists():
        return env
    found = shutil.which("Rscript")
    if found:
        return found
    default_win = Path(r"C:\Program Files\R\R-4.6.1\bin\x64\Rscript.exe")
    return str(default_win) if default_win.exists() else None


def _custom_general_factorial_worksheet(text_blocks: bool = True) -> Worksheet:
    blk_vals = ("B1", "B2") if text_blocks else (1, 2)
    runs = list(product(blk_vals, (0, 15, 30), ("No", "Yes")))
    runs += [(blk_vals[1], 30, "Yes")]  # Unequal replication so block adjustment matters
    angle_effect = {0: 0.0, 15: 13.0, 30: 4.0}
    clip_effect = {0: 3.0, 15: 8.0, 30: -2.0}
    return Worksheet(
        "CustomGeneralDOE",
        [
            Column("Block", "text" if text_blocks else "number", [b for b, _, _ in runs]),
            Column("Angle", "number", [a for _, a, _ in runs]),
            Column("Clip", "text", [c for _, _, c in runs]),
            Column(
                "Distance",
                "number",
                [
                    100.0
                    + angle_effect[a]
                    + (20.0 if b == blk_vals[1] else -20.0)
                    + (clip_effect[a] if c == "Yes" else 0.0)
                    + (0.3 if idx == 11 else (-0.3 if idx == 12 else 0.0))
                    for idx, (b, a, c) in enumerate(runs)
                ],
            ),
        ],
    )


class PostFitMixedFactorialAndCatRegressionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._sandbox_patch = patch.object(
            settings_scope, "_sandbox_workspace", Path(self._tmp.name)
        )
        self._recent_patch = patch.object(
            ModernWindow, "_add_recent_file", lambda *a, **k: None
        )
        self._sandbox_patch.start()
        self._recent_patch.start()

    def tearDown(self):
        self._recent_patch.stop()
        self._sandbox_patch.stop()
        self._tmp.cleanup()

    def _close_window(self, win: ModernWindow):
        win.presenter.dirty = False
        win.presenter._results_dirty = False
        win.close()
        win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        _APP.processEvents()

    def _run_r(self, script: str) -> str:
        exe = _find_rscript()
        if not exe:
            self.skipTest("Rscript not available")
        with tempfile.TemporaryDirectory() as directory:
            script_file = Path(directory) / "verify.R"
            script_file.write_text(script, encoding="utf-8")
            proc = subprocess.run(
                [exe, "--vanilla", str(script_file)],
                cwd=directory,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            self.assertIn("Verification: PASS", proc.stdout)
            self.assertTrue((Path(directory) / "Rplots.pdf").is_file())
            return proc.stdout

    def test_01_custom_general_factorial_predict_dialog_recall_and_mpx(self):
        ws = _custom_general_factorial_worksheet(text_blocks=True)
        win = ModernWindow()
        try:
            win.presenter.worksheet = ws
            win.presenter.define_custom_factorial([1, 2], "general_full", blocks_index=0)
            doe_entry = win.presenter.analyze_factorial(
                3, [1, 2], selected_terms=[[0], [1], [0, 1]], include_blocks=True
            )
            win.refresh()

            # 1. model_spec returns factor roles with expected levels
            spec = model_spec(ws, doe_entry["recipe"])
            self.assertEqual(spec["predictors"][0]["role"], "factor")
            self.assertEqual(spec["predictors"][0]["levels"], [0, 15, 30])
            self.assertEqual(spec["predictors"][1]["role"], "factor")
            self.assertEqual(spec["predictors"][1]["levels"], ["No", "Yes"])

            # 2. predict returns exact block-averaged fitted values with finite uncertainty
            pts = [[0, "No"], [15, "No"], [30, "No"], [0, "Yes"], [15, "Yes"], [30, "Yes"]]
            pred_res = predict(ws, doe_entry["recipe"], values=pts)
            self.assertEqual(pred_res["df_error"], doe_entry["result"]["df_error"])
            self.assertAlmostEqual(
                pred_res["residual_stdev"], doe_entry["result"]["residual_stdev"], places=10
            )
            expected_fits = [100.0, 113.0, 104.0, 103.0, 121.0, 102.0]
            for row, exp_val in zip(pred_res["rows"], expected_fits):
                self.assertAlmostEqual(row["fit"], exp_val, places=6)
                self.assertIsNotNone(row["se_fit"])
                self.assertTrue(np.isfinite(row["se_fit"]))
                self.assertLess(row["ci_low"], row["fit"])
                self.assertGreater(row["ci_high"], row["fit"])
                self.assertLess(row["pi_low"], row["ci_low"])
                self.assertGreater(row["pi_high"], row["ci_high"])

            # 3. PredictDialog populates factor dropdowns, lists selected terms in View Model, and validates
            dlg = PredictDialog(win, family="factorial")
            self.assertTrue(dlg.models)
            self.assertIsNotNone(dlg.spec)
            desc = dlg.model_description()
            self.assertIn("Angle", desc)
            self.assertIn("Clip", desc)
            self.assertIn("Angle × Clip", desc)

            w0 = dlg.values_grid.cellWidget(0, 0)
            w1 = dlg.values_grid.cellWidget(0, 1)
            self.assertIsInstance(w0, QComboBox)
            self.assertIsInstance(w1, QComboBox)
            idx_15 = w0.findData(15)
            idx_yes = w1.findData("Yes")
            self.assertGreater(idx_15, 0)
            self.assertGreater(idx_yes, 0)
            w0.setCurrentIndex(idx_15)
            w1.setCurrentIndex(idx_yes)
            dlg.validate()
            self.assertIsNotNone(dlg.entry)
            self.assertAlmostEqual(dlg.entry["result"]["rows"][0]["fit"], 121.0, places=6)

            # 4. Recall restores numeric (15) and text ("Yes") factor levels before and after MPX save/reopen
            dlg_recall = PredictDialog(win, family="factorial")
            self.assertEqual(dlg_recall.values_grid.cellWidget(0, 0).currentData(), 15)
            self.assertEqual(dlg_recall.values_grid.cellWidget(0, 1).currentData(), "Yes")
            dlg_recall.reject()

            mpx_path = Path(self._tmp.name) / "custom_gen_factorial.mpx"
            win.save_path(mpx_path)
            reopened = ModernWindow()
            try:
                reopened.load_path(mpx_path)
                dlg_reopen = PredictDialog(reopened, family="factorial")
                self.assertEqual(dlg_reopen.values_grid.cellWidget(0, 0).currentData(), 15)
                self.assertEqual(dlg_reopen.values_grid.cellWidget(0, 1).currentData(), "Yes")
                dlg_reopen.reject()
            finally:
                self._close_window(reopened)
        finally:
            self._close_window(win)

    def test_02_two_level_factorial_with_text_factor_and_blocks_postfit(self):
        sheet = create_factorial(
            [
                {"name": "Temp", "kind": "number", "low": 100, "high": 200},
                {"name": "Catalyst", "kind": "text", "low": "LowCat", "high": "HighCat"},
            ],
            replicates=2,
            blocks=2,
            randomize=False,
        )
        temps = sheet.columns[4].values
        cats = sheet.columns[5].values
        blks = sheet.columns[3].values
        y_vals = [
            50.0
            + 0.1 * t
            + (6.0 if c == "HighCat" else -6.0)
            + (4.0 if b == 2 else -4.0)
            + (0.04 * (t - 150.0) if c == "HighCat" else -0.04 * (t - 150.0))
            for t, c, b in zip(temps, cats, blks)
        ]
        sheet.columns.append(Column("Yield", "number", y_vals))
        p = Presenter()
        p.worksheet = sheet
        entry = p.analyze_factorial(6, [4, 5], selected_terms=[[0], [1], [0, 1]], include_blocks=True)

        pred = predict(sheet, entry["recipe"], values=[[150.0, "HighCat"], [200.0, "LowCat"]])
        self.assertAlmostEqual(pred["rows"][0]["fit"], 50.0 + 15.0 + 6.0, places=6)
        self.assertAlmostEqual(pred["rows"][1]["fit"], 50.0 + 20.0 - 6.0 - 2.0, places=6)

        fp = factorial_plots(sheet, entry["recipe"])
        self.assertEqual(len(fp["main_effects"]), 2)
        self.assertEqual(len(fp["interactions"]), 1)

        opt = optimize(
            sheet,
            [
                dict(
                    model_recipe=entry["recipe"],
                    goal="maximize",
                    lower=40.0,
                    target=80.0,
                    upper=None,
                    weight=1.0,
                    importance=1.0,
                )
            ],
        )
        self.assertEqual(opt["optimal_settings"][1], "HighCat")
        self.assertAlmostEqual(opt["optimal_settings"][0], 200.0, places=4)

    def test_03_fit_regression_model_categorical_and_coding_postfit(self):
        # 2 continuous + 1 text categorical + 1 numeric categorical
        rng = np.random.default_rng(17)
        rows = []
        for shift in (1, 2):
            for line in ("A", "B", "C"):
                for x1, x2 in ((1.0, 10.0), (2.0, 20.0), (3.0, 15.0), (4.0, 25.0), (5.0, 12.0)):
                    y = (
                        10.0
                        + 2.0 * x1
                        + 0.3 * (x1 ** 2)
                        - 0.5 * x2
                        + {"A": 0.0, "B": 4.0, "C": -3.0}[line]
                        + (5.0 if shift == 2 else 0.0)
                        + (0.8 * x1 if line == "B" else 0.0)
                        + float(rng.normal(0.0, 0.05))
                    )
                    rows.append((y, x1, x2, line, shift))
        ws = Worksheet(
            "CatReg",
            [
                Column("Y", "number", [r[0] for r in rows]),
                Column("X1", "number", [r[1] for r in rows]),
                Column("X2", "number", [r[2] for r in rows]),
                Column("Line", "text", [r[3] for r in rows]),
                Column("Shift", "number", [r[4] for r in rows]),
            ],
        )
        p = Presenter()
        p.worksheet = ws

        # Test effects coding (-1, 0, +1) with custom reference level 'B', quadratic X1*X1, interaction X1*Line, and numeric categorical Shift
        entry = p.multiple_regression(
            0,
            [1, 2],
            categorical_indices=[3, 4],
            model_terms=[[0], [1], [2], [3], [0, 0], [0, 2]],
            categorical_coding={"scheme": "minus_one_plus_one", "references": {"Line": "B", "Shift": "2"}},
        )

        # Discovery works in both model_plots and optimizer
        self.assertEqual(len(plot_discover_models(ws, p.history, family="regression")), 1)
        self.assertEqual(len(opt_discover_models(ws, p.history, family="regression")), 1)

        # Prediction preserves categorical_coding and works with both text and numeric categorical levels
        in_sample_inputs = [[r[1], r[2], r[3], r[4]] for r in rows]
        pred = predict(ws, entry["recipe"], values=in_sample_inputs)
        self.assertEqual(
            [c["estimate"] for c in pred["coefficients"]],
            [c["estimate"] for c in entry["result"]["coefficients"]],
        )
        np.testing.assert_allclose(
            [r["fit"] for r in pred["rows"]],
            entry["result"]["fitted"],
            rtol=0.0,
            atol=1e-9,
        )

        # Predict with explicit float/int Shift and reference level also matches (1, 0) coding
        entry_ref = p.multiple_regression(
            0,
            [1],
            categorical_indices=[4],
            categorical_coding={"scheme": "1_0", "references": {"Shift": "2"}},
        )
        pred_ref = predict(ws, entry_ref["recipe"], values=[[ws.columns[1].values[i], ws.columns[4].values[i]] for i in range(len(rows))])
        np.testing.assert_allclose(
            [r["fit"] for r in pred_ref["rows"]],
            entry_ref["result"]["fitted"],
            rtol=0.0,
            atol=1e-9,
        )

        # Factorial plots (curvature uses 25 points for X1), Contour/Surface plots, and Response Optimizer
        fp = factorial_plots(ws, entry["recipe"])
        x1_me = next(me for me in fp["main_effects"] if me["name"] == "X1")
        self.assertEqual(len(x1_me["x_values"]), 25)
        self.assertTrue(fp["interactions"])

        contour = model_contour_plot(ws, entry["recipe"], x_index=1, y_index=2)
        self.assertEqual(len(contour["panels"]), 1)
        surface = model_surface_plot(ws, entry["recipe"], x_index=1, y_index=2)
        self.assertEqual(len(surface["panels"]), 1)

        opt = optimize(
            ws,
            [
                dict(
                    model_recipe=entry["recipe"],
                    goal="maximize",
                    lower=float(min(ws.columns[0].values)),
                    target=float(max(ws.columns[0].values)),
                    upper=None,
                    weight=1.0,
                    importance=1.0,
                )
            ],
        )
        self.assertGreater(opt["optimal_composite_desirability"], 0.9)
        self.assertEqual(opt["optimal_settings"][3], 2)

    def test_04_r_and_excel_verification_and_menu_gating_for_mixed_factorial(self):
        ws = _custom_general_factorial_worksheet(text_blocks=True)
        win = ModernWindow()
        try:
            win.presenter.worksheet = ws
            win.presenter.define_custom_factorial([1, 2], "general_full", blocks_index=0)
            entry = win.presenter.analyze_factorial(
                3, [1, 2], selected_terms=[[0], [1], [0, 1]], include_blocks=True
            )
            win.refresh()

            # Even though Angle is numeric, general full factorial treats all factors as categorical (< 2 continuous)
            self.assertTrue(win.factorial_plot_actions["analyze_factorial"].isEnabled())
            self.assertTrue(win.predict_actions["analyze_factorial"].isEnabled())
            self.assertFalse(win.contour_plot_actions["analyze_factorial"].isEnabled())
            self.assertFalse(win.surface_plot_actions["analyze_factorial"].isEnabled())
            self.assertFalse(win.operating_window_actions["analyze_response_surface"].isEnabled())

            # R Workbench supports general full factorial (with text factor & text block) and passes R 4.6.1
            self.assertTrue(r_supports(entry))
            script = build_r_script(win.presenter, entry)
            self._run_r(script)

            # Legacy general factorial entry lacking verification_term_columns still reconstructs R contrasts
            legacy = {**entry, "result": {k: v for k, v in entry["result"].items() if k != "verification_term_columns"}}
            self._run_r(build_r_script(win.presenter, legacy))

            # MPX roundtrip preserves R verification
            mpx_path = Path(self._tmp.name) / "gen_r.mpx"
            win.presenter.save(mpx_path)
            reopened = Presenter()
            reopened.load(mpx_path)
            loaded = next(e for e in reopened.history if e["entry_id"] == entry["entry_id"])
            self.assertTrue(r_supports(loaded))
            self._run_r(build_r_script(reopened, loaded))

            # Excel verification rejects general full factorial clearly instead of KeyError('low')
            self.assertFalse(xlsx_supports(entry))
            with self.assertRaisesRegex(ValueError, "R Workbench"):
                build_xlsx_workbook(win.presenter, entry)

            # Excel verification also rejects 2-level factorial with text factor or custom text block
            p_text = Presenter()
            p_text.worksheet = create_factorial(
                [
                    {"name": "Temp", "kind": "number", "low": 100, "high": 200},
                    {"name": "Cat", "kind": "text", "low": "A", "high": "B"},
                ],
                replicates=2,
                blocks=1,
                randomize=False,
            )
            p_text.worksheet.columns.append(Column("Y", "number", [10.0, 12.0, 15.0, 19.0, 10.4, 11.8, 15.3, 18.7]))
            e_text = p_text.analyze_factorial(6, [4, 5])
            self.assertFalse(xlsx_supports(e_text))
            with self.assertRaisesRegex(ValueError, "R Workbench"):
                build_xlsx_workbook(p_text, e_text)

            p_blk = Presenter()
            p_blk.worksheet = Worksheet(
                "TwoLevelTextBlock",
                [
                    Column("Blocks", "text", ["D1", "D1", "D1", "D1", "D2", "D2", "D2", "D2"]),
                    Column("A", "number", [-1, 1, -1, 1, -1, 1, -1, 1]),
                    Column("B", "number", [-1, -1, 1, 1, -1, -1, 1, 1]),
                    Column("Y", "number", [10, 12, 14, 18, 20, 22, 24, 28]),
                ],
            )
            p_blk.define_custom_factorial([1, 2], "two_level", blocks_index=0)
            e_blk = p_blk.analyze_factorial(3, [1, 2], include_blocks=True)
            with self.assertRaisesRegex(ValueError, "R Workbench"):
                build_xlsx_workbook(p_blk, e_blk)
        finally:
            self._close_window(win)


if __name__ == "__main__":
    unittest.main()
