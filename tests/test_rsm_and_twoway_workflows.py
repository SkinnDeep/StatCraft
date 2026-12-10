"""Tests for Phase 7: RSM & Two-Way ANOVA Trace, Sensitivity, and Batch Replay workflows."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

from PySide6.QtWidgets import QApplication, QWidget

from statcraft.app import Presenter
from statcraft.model_replay import ApproveModelReplayDialog, ModelReplayDialog, approve, replay
from statcraft.model_sensitivity import ModelSensitivityDialog
from statcraft.model_trace import ModelTraceDialog, observation_trace
from statcraft.mpx import Column, Worksheet


def _rsm_sheet(name: str = "RSM_B1", noise: float = 0.0, outlier: float | None = None) -> Worksheet:
    temp = [-1, 1, -1, 1, -1.414, 1.414, 0, 0, 0, 0, 0, 0, -1, 1, -1, 1, 0, 0]
    press = [-1, -1, 1, 1, 0, 0, -1.414, 1.414, 0, 0, 0, 0, -1, -1, 1, 1, 0, 0]
    y = [
        62.0 + 3.0 * t + 2.0 * p - 1.5 * t * t - 1.0 * p * p + 0.5 * t * p + noise * ((i % 3) - 1) * 0.2
        for i, (t, p) in enumerate(zip(temp, press))
    ]
    if outlier is not None:
        y[0] = outlier
    return Worksheet(
        name=name,
        columns=[
            Column(name="Temp", kind="number", values=temp),
            Column(name="Press", kind="number", values=press),
            Column(name="Yield", kind="number", values=y),
        ],
    )


def _twoway_sheet(name: str = "TW_B1", shift: float = 0.0, outlier: float | None = None) -> Worksheet:
    fa = ["Low", "Low", "Low", "High", "High", "High"] * 3
    fb = ["X", "Y", "Z"] * 6
    vals = [
        30.1, 32.9, 28.0, 34.9, 38.0, 32.9,
        30.4, 32.6, 28.5, 34.6, 38.5, 32.5,
        30.25, 32.75, 28.25, 34.75, 38.25, 32.85,
    ]
    vals = [v + shift for v in vals]
    if outlier is not None:
        vals[0] = outlier
    return Worksheet(
        name=name,
        columns=[
            Column(name="FactorA", kind="text", values=fa),
            Column(name="FactorB", kind="text", values=fb),
            Column(name="Output2W", kind="number", values=vals),
        ],
    )


class RsmAndTwowayWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_rsm_trace_sensitivity_replay_and_mpx(self):
        p = Presenter()
        p.load_worksheets([_rsm_sheet("RSM_B1", noise=1.0, outlier=85.0), _rsm_sheet("RSM_B2", noise=0.5)])
        entry = p.analyze_response_surface(2, [0, 1])

        trace = entry["result"].get("model_trace")
        self.assertIsInstance(trace, dict)
        self.assertEqual(trace["model_family"], "response_surface")
        self.assertEqual(trace["summary"]["n_analyzed"], 18)
        obs1 = observation_trace(entry, 1)
        self.assertFalse(obs1["omitted"])
        self.assertIn("Temp", obs1["record"]["coded"])

        # Sensitivity: exclude flagged outlier row 1 and drop interaction term [0, 1]
        s_excl = p.rsm_sensitivity(entry, "exclude_rows", exclude_rows_spec="1")
        self.assertEqual(s_excl["result"]["excluded_rows"], [1])
        self.assertLess(s_excl["result"]["residual_stdev"], entry["result"]["residual_stdev"])
        self.assertTrue(s_excl["result"]["sensitivity"]["conclusions"])

        s_terms = p.rsm_sensitivity(entry, "model_structure", drop_terms=[[0, 1]])
        self.assertEqual(len(s_terms["result"]["terms"]), 4)

        # Replay baseline onto Batch2
        approve(p, s_excl, min_r_sq=90.0, max_p_value=0.05)
        p.select_worksheet(1)
        replayed = replay(p, s_excl)
        comp = replayed["result"]["workflow_comparison"]
        self.assertTrue(comp["accepted"])
        self.assertEqual(replayed["result"]["excluded_rows"], [1])

        # MPX roundtrip retains trace + sensitivity + replay
        with tempfile.TemporaryDirectory() as td:
            mpx_path = Path(td) / "rsm_workflows.mpx"
            p.save(str(mpx_path))
            p2 = Presenter()
            p2.load(str(mpx_path))
            loaded = p2.history[-1]
            self.assertIn("model_trace", loaded["result"])
            self.assertIn("workflow_comparison", loaded["result"])

    def test_twoway_trace_sensitivity_replay_and_dialogs(self):
        p = Presenter()
        p.load_worksheets([_twoway_sheet("TW_B1", outlier=65.0), _twoway_sheet("TW_B2", shift=2.0)])
        entry = p.twoway_anova(2, 0, 1)

        trace = entry["result"].get("model_trace")
        self.assertIsInstance(trace, dict)
        self.assertEqual(trace["model_family"], "twoway_anova")
        self.assertEqual(trace["summary"]["n_analyzed"], 18)
        obs1 = observation_trace(entry, 1)
        self.assertIn("R", obs1["record"]["flags"])

        # Sensitivity: interaction_mode (With -> Additive) & exclude_rows
        s_add = p.twoway_sensitivity(entry, "interaction_mode")
        self.assertFalse(s_add["result"]["fit_interaction"])
        s_excl = p.twoway_sensitivity(entry, "exclude_rows", exclude_rows_spec=[1])
        self.assertEqual(s_excl["result"]["excluded_rows"], [1])
        self.assertLess(s_excl["result"]["s"], entry["result"]["s"])

        # Replay onto TW_B2
        approve(p, s_excl, min_r_sq=90.0, max_p_value=0.05)
        p.select_worksheet(1)
        replayed = replay(p, s_excl)
        self.assertTrue(replayed["result"]["workflow_comparison"]["accepted"])

        # Dialog construction smoke (offscreen)
        class _DummyWin(QWidget):
            def __init__(self, pres):
                super().__init__()
                self.presenter = pres
                self.dark_mode = False
            def refresh(self): pass
            def show_result(self, *a, **kw): pass

        win = _DummyWin(p)
        p.select_worksheet(0)
        d_trace = ModelTraceDialog(win, entry)
        self.assertEqual(d_trace.obs_combo.count(), 18)
        d_trace.close()

        d_sens = ModelSensitivityDialog(win, entry)
        self.assertEqual(d_sens.mode_combo.count(), 2)
        d_sens.close()

        d_app = ApproveModelReplayDialog(win, s_excl)
        self.assertTrue(d_app.use_p.isChecked())
        d_app.close()

        p.select_worksheet(1)
        d_rep = ModelReplayDialog(win, s_excl)
        self.assertIn("Output2W", d_rep.preview_label.text())
        d_rep.close()
        win.close()


if __name__ == "__main__":
    unittest.main()
