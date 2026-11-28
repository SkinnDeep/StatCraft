"""Regression tests for v122.0.0-qa3 compact dialog sizing, Split View report table visibility, and substantive executive briefs."""
from __future__ import annotations

from itertools import product
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFrame, QLabel, QTableWidget

from statcraft.app import Presenter
from statcraft.best_subsets_dialogs import BestSubsetsDialog
from statcraft.executive_summary import generate_executive_summary
from statcraft.fitted_line_plot_dialog import FittedLinePlotDialog
from statcraft.glm_dialogs import GeneralLinearModelDialog
from statcraft.model import Column, Worksheet
from statcraft.modern_app import ModernWindow
from statcraft.regression_dialog import FitRegressionModelDialog
from statcraft.stepwise_dialogs import StepwiseRegressionDialog


_APP = QApplication.instance() or QApplication([])


def _everyday24_worksheet() -> Worksheet:
    length = [
        9.82, 9.95, 9.78, 9.91, 10.04, 10.12, 9.98, 10.09,
        9.88, 9.94, 10.01, 9.85, 10.22, 10.35, 10.18, 10.29,
        10.41, 10.30, 10.48, 10.36, 10.15, 10.26, 10.19, 10.33,
    ]
    width = [
        4.95, 5.10, 4.88, 5.02, 5.12, 5.20, 5.04, 5.15,
        4.91, 5.08, 5.18, 4.97, 5.25, 5.38, 5.19, 5.31,
        5.42, 5.28, 5.50, 5.35, 5.16, 5.29, 5.21, 5.34,
    ]
    before = [round(v - 0.14 + (0.04 if i % 3 == 0 else -0.02), 2) for i, v in enumerate(length)]
    after = [round(v + 0.18 + (0.03 if i >= 12 else 0.0), 2) for i, v in enumerate(length)]
    setting = ["Low"] * 12 + ["High"] * 12
    line = ["A", "B"] * 12
    defects = [2, 3, 1, 2, 4, 3, 2, 5, 1, 2, 11, 3] * 2
    inspected = [100] * 24
    return Worksheet(
        "Everyday24",
        [
            Column("Length", "number", length),
            Column("Width", "number", width),
            Column("Before", "number", before),
            Column("After", "number", after),
            Column("Setting", "text", setting),
            Column("Line", "text", line),
            Column("Defects", "number", defects),
            Column("Inspected", "number", inspected),
        ],
    )


class CodexQa3FixesTests(unittest.TestCase):
    def _make_window(self, dark: bool = False) -> ModernWindow:
        win = ModernWindow(sandbox_mode=True)
        win.closeEvent = lambda event: event.accept()
        win.set_dark_mode(dark)
        win.resize(1280, 672)
        win.show()
        _APP.processEvents()
        return win

    def _cleanup_window(self, win: ModernWindow) -> None:
        win.presenter.dirty = False
        win.presenter._results_dirty = False
        win.close()
        win.deleteLater()
        _APP.processEvents()

    def test_procedure_dialogs_fit_compact_1280x672_with_visible_footer(self):
        win = self._make_window(dark=False)
        try:
            win.presenter.worksheet = _everyday24_worksheet()
            win.refresh()
            _APP.processEvents()

            for dlg_cls in (
                FittedLinePlotDialog,
                BestSubsetsDialog,
                StepwiseRegressionDialog,
                GeneralLinearModelDialog,
                FitRegressionModelDialog,
            ):
                dlg = dlg_cls(win)
                try:
                    dlg.show()
                    _APP.processEvents()
                    msh = dlg.minimumSizeHint()
                    self.assertLessEqual(
                        msh.height(),
                        520,
                        f"{dlg_cls.__name__} minimumSizeHint height too tall: {msh.height()}",
                    )
                    self.assertLessEqual(
                        dlg.height(),
                        560,
                        f"{dlg_cls.__name__} actual height too tall: {dlg.height()}",
                    )
                    btn_box = dlg.findChild(QDialogButtonBox)
                    self.assertIsNotNone(btn_box, f"{dlg_cls.__name__} missing QDialogButtonBox")
                    self.assertTrue(btn_box.isVisible(), f"{dlg_cls.__name__} footer button box hidden")
                    btn_bottom = btn_box.mapTo(dlg, QPoint(0, btn_box.height() - 1)).y()
                    self.assertLess(
                        btn_bottom,
                        dlg.height(),
                        f"{dlg_cls.__name__} footer clips bottom ({btn_bottom} >= {dlg.height()})",
                    )
                finally:
                    dlg.close()
                    dlg.deleteLater()
                    _APP.processEvents()
        finally:
            self._cleanup_window(win)

    def test_everyday_executive_briefs_and_split_view_table_visibility(self):
        p = Presenter()
        p.worksheet = _everyday24_worksheet()

        e_ost = p.one_sample_t({"data_format": 0, "sample_cols": [0], "perform_test": True, "hypothesized_mean": 10.0})
        e_pt = p.paired_t({"data_format": 0, "sample1_col": 2, "sample2_col": 3})
        e_corr = p.correlation([0, 1, 2, 3], "Pearson", "Pairwise", 0.95)
        e_norm = p.normality(0, "Anderson-Darling")
        e_fl = p.fitted_line_plot(0, 1, "linear")
        e_glm = p.general_linear_model(0, [4, 5], [])
        e_attr = p.attribute_control_chart(
            {"chart_type": "P", "variables": [6], "is_subgroup_col": True, "subgroup_col_idx": 7}
        )

        rows_grr = list(product((1, 2, 3), ("A", "B"), (1, 2, 3)))
        ws_grr = p.add_worksheet("GageRR_Crossed")
        ws_grr.columns = [
            Column("Part", "number", [r[0] for r in rows_grr]),
            Column("Operator", "text", [r[1] for r in rows_grr]),
            Column(
                "Reading",
                "number",
                [10.0 + r[0] * 0.5 + (0.06 if r[1] == "B" else 0.0) + (r[2] - 2) * 0.02 for r in rows_grr],
            ),
        ]
        p.worksheet = ws_grr
        e_grr = p.gage_rr(2, 0, 1)

        for label, entry in (
            ("one_sample_t", e_ost),
            ("paired_t", e_pt),
            ("correlation", e_corr),
            ("normality", e_norm),
            ("fitted_line_plot", e_fl),
            ("general_linear_model", e_glm),
            ("attribute_control", e_attr),
            ("gage_rr", e_grr),
        ):
            bullets = generate_executive_summary(entry)
            self.assertGreaterEqual(len(bullets), 1, f"{label} produced no brief bullets")
            self.assertNotIn("StatCraft completed evaluation for", " ".join(bullets), f"{label} hit generic fallback")

        for dark in (False, True):
            win = self._make_window(dark=dark)
            try:
                win.presenter.worksheet = _everyday24_worksheet()
                ost = win.presenter.one_sample_t(
                    {"data_format": 0, "sample_cols": [0], "perform_test": True, "hypothesized_mean": 10.0}
                )
                corr = win.presenter.correlation([0, 1, 2, 3], "Pearson", "Pairwise", 0.95)

                for expected_kind, entry in (("one_sample_t", ost), ("correlation", corr)):
                    win.show_result(entry, target_tab="Report")
                    _APP.processEvents()
                    scroll = win.result_tabs.currentWidget()
                    content = scroll.content
                    tables = content.findChildren(QTableWidget)
                    self.assertTrue(tables, f"{expected_kind} Report missing QTableWidget")
                    brief_card = content.findChild(QFrame, "executiveBriefCard")
                    self.assertIsNotNone(brief_card, f"{expected_kind} Report missing executiveBriefCard")
                    if dark:
                        self.assertIn("#052e16", brief_card.styleSheet())
                    table0 = tables[0]
                    table0_y = table0.mapTo(content, QPoint(0, 0)).y()
                    brief_y = brief_card.mapTo(content, QPoint(0, 0)).y()
                    self.assertLess(
                        table0_y,
                        brief_y,
                        f"{expected_kind} dark={dark}: table ({table0_y}) should appear above brief ({brief_y})",
                    )
                    vp_h = scroll.viewport().height()
                    self.assertLess(
                        table0_y + 28,
                        vp_h,
                        f"{expected_kind} dark={dark}: first table y+28={table0_y + 28} pushed below viewport height={vp_h}",
                    )
                    brief_text = " ".join(lbl.text() for lbl in brief_card.findChildren(QLabel))
                    self.assertNotIn("StatCraft completed evaluation for", brief_text)
                    self.assertTrue(any(ch.isdigit() for ch in brief_text), f"Expected stats in brief: {brief_text}")
            finally:
                self._cleanup_window(win)


if __name__ == "__main__":
    unittest.main()
