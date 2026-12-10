"""Tests for Phase 9: Operating Window & Confirmation Experiment Trace and R Workbench Verification."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

from PySide6.QtWidgets import QApplication

from statcraft.app import Presenter
from statcraft.confirmation_experiments import create_confirmation_plan
from statcraft.model_trace import ModelTraceDialog, format_model_trace_summary, observation_trace
from statcraft.modern_app import ModernWindow
from statcraft.operating_window import (
    chemical_operating_window_defaults,
    simulate_chemical_confirmation_responses,
)
from statcraft.r_verification import build_script as build_r_script, supports as supports_r, tab_name

_APP = QApplication.instance() or QApplication([])


class Phase9OperatingWindowWorkflowTests(unittest.TestCase):
    def _find_rscript(self) -> str | None:
        env = os.environ.get("STATCRAFT_QA_RSCRIPT")
        if env and Path(env).exists():
            return env
        found = shutil.which("Rscript")
        if found:
            return found
        default_win = Path(r"C:\Program Files\R\R-4.6.1\bin\x64\Rscript.exe")
        return str(default_win) if default_win.exists() else None

    def _run_r(self, script: str) -> str:
        exe = self._find_rscript()
        if not exe:
            self.skipTest("Rscript not available")
        with tempfile.TemporaryDirectory() as tmp:
            sf = Path(tmp) / "verify.R"
            sf.write_text(script, encoding="utf-8")
            proc = subprocess.run(
                [exe, "--vanilla", str(sf)],
                cwd=tmp,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
            self.assertIn("Verification: PASS", proc.stdout)
            return proc.stdout

    def test_operating_window_and_confirmation_r_verification_trace_and_menu(self):
        p = Presenter()
        y_entry, v_entry = p.load_chemical_operating_window_demo()
        specs, options = chemical_operating_window_defaults(y_entry["recipe"], v_entry["recipe"])
        ow_entry = p.operating_window_3d(specs, 0, 1, options)

        # 1. Model Trace attached & resolvable for Predicted Optimum and Robust Setting
        trace = ow_entry["result"].get("model_trace")
        self.assertIsInstance(trace, dict)
        self.assertEqual(trace["model_family"], "operating_window_3d")
        self.assertEqual(len(trace["observations"]), 4)
        resolved = observation_trace(ow_entry, 1)
        summary_text = format_model_trace_summary(resolved["trace"], resolved)
        self.assertIn("Predicted Mean (Fit):", summary_text)
        self.assertIn("Worst-Case Drift Margin:", summary_text)

        # 2. R Workbench verification for Operating Window
        self.assertTrue(supports_r(ow_entry))
        self.assertEqual(tab_name(ow_entry), "Verify_OperatingWindow.R")
        self._run_r(build_r_script(p, ow_entry))

        # 3. Confirmation Plan + Simulated Runs + R Workbench verification
        run_ws, plan = create_confirmation_plan(
            p.worksheet,
            ow_entry["result"],
            setting_keys=["robust_setting", "predicted_optimum"],
            replicates=3,
            seed=77,
        )
        simulate_chemical_confirmation_responses(run_ws, seed=202)
        p.add_worksheet(run_ws.name)
        p.worksheet.columns = run_ws.columns
        conf_entry = p.evaluate_confirmation_runs(plan)

        self.assertTrue(supports_r(conf_entry))
        self.assertEqual(tab_name(conf_entry), "Verify_Confirmation.R")
        self._run_r(build_r_script(p, conf_entry))

        # 4. Offscreen ModelTraceDialog & Context Menu actions
        win = ModernWindow(p)
        try:
            d_trace = ModelTraceDialog(win, ow_entry)
            self.assertEqual(d_trace.obs_combo.count(), 4)
            d_trace.close()

            ow_menu_texts = [a.text() for a in win.build_output_context_menu(ow_entry).actions()]
            self.assertIn("Verify in R Workbench…", ow_menu_texts)
            self.assertIn("Trace Model Result…", ow_menu_texts)
            self.assertIn("Sensitivity Analysis…", ow_menu_texts)

            conf_menu_texts = [a.text() for a in win.build_output_context_menu(conf_entry).actions()]
            self.assertIn("Verify in R Workbench…", conf_menu_texts)
        finally:
            p.dirty = False
            win.deleteLater()


if __name__ == "__main__":
    unittest.main()
