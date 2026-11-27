"""Regression tests for v122.0.0-qa2 visual polish fixes (pure-graph corner overlap and R Translator counts)."""
from __future__ import annotations

import copy
from itertools import product
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication, QLabel, QToolButton

from statcraft.app import Presenter
from statcraft.attribute_workflows import (
    AttributeInvestigationDialog,
    approve as approve_attribute,
    replay as replay_attribute,
)
from statcraft.connect import ConnectedAnalysis
from statcraft.connect_hub import StatCraftAnalysisBar
from statcraft.model import Column, Worksheet
from statcraft.model_plot_dialogs import FactorialPlotsDialog
from statcraft.modern_app import ModernWindow
from statcraft.quality_sensitivity import run_attribute_sensitivity


_APP = QApplication.instance() or QApplication([])


def _custom_general_factorial_worksheet() -> Worksheet:
    runs = list(product(("B1", "B2"), (0, 15, 30), ("No", "Yes"))) + [("B2", 30, "Yes")]
    angle_effect = {0: 0.0, 15: 13.0, 30: 4.0}
    clip_effect = {0: 3.0, 15: 8.0, 30: -2.0}
    return Worksheet(
        "CustomGeneralDOE",
        [
            Column("Block", "text", [b for b, _, _ in runs]),
            Column("Angle", "number", [a for _, a, _ in runs]),
            Column("Clip", "text", [c for _, _, c in runs]),
            Column(
                "Distance",
                "number",
                [
                    100.0
                    + angle_effect[a]
                    + (20.0 if b == "B2" else -20.0)
                    + (clip_effect[a] if c == "Yes" else 0.0)
                    + (0.3 if idx == 11 else (-0.3 if idx == 12 else 0.0))
                    for idx, (b, a, c) in enumerate(runs)
                ],
            ),
        ],
    )


def _global_rect(widget) -> QRect:
    return QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size())


class VisualPolishQa2Tests(unittest.TestCase):
    def _make_window(self) -> ModernWindow:
        win = ModernWindow(sandbox_mode=True)
        win.closeEvent = lambda event: event.accept()
        win.resize(1200, 720)
        win.show()
        _APP.processEvents()
        return win

    def _cleanup_window(self, win: ModernWindow) -> None:
        win.presenter.dirty = False
        win.presenter._results_dirty = False
        win.close()
        win.deleteLater()
        _APP.processEvents()

    def test_pure_graph_hides_corner_widget_and_restores_on_multitab(self):
        win = self._make_window()
        try:
            # 1. Custom blocked general factorial -> Analyze Factorial -> Factorial Plots (pure graph)
            win.presenter.worksheet = _custom_general_factorial_worksheet()
            win.presenter.define_custom_factorial([1, 2], "general_full", blocks_index=0)
            doe_entry = win.presenter.analyze_factorial(
                3, [1, 2], selected_terms=[[0], [1], [0, 1]], include_blocks=True
            )
            win.refresh()
            _APP.processEvents()

            fp_dlg = FactorialPlotsDialog(win, family="factorial")
            try:
                fp_dlg.validate()
                self.assertIsNotNone(fp_dlg.entry)
                fp_entry = fp_dlg.entry
            finally:
                fp_dlg.deleteLater()

            win.show_result(fp_entry)
            _APP.processEvents()
            self.assertTrue(win.result_tabs.tabBar().isHidden())
            self.assertTrue(win.tab_corner_widget.isHidden())
            self.assertIsNotNone(win._active_graph_frame)
            rcode_btn = win._active_graph_frame.findChild(QToolButton, "graphRCodeBtn")
            self.assertIsNotNone(rcode_btn)
            self.assertFalse(rcode_btn.isHidden())

            # 2. Pure Scatterplot also hides tabBar and tab_corner_widget while keeping GraphFrame R Code visible
            scat_entry = win.presenter.scatter_plot(3, 1)
            win.show_result(scat_entry)
            _APP.processEvents()
            self.assertTrue(win.result_tabs.tabBar().isHidden())
            self.assertTrue(win.tab_corner_widget.isHidden())
            scat_rcode = win._active_graph_frame.findChild(QToolButton, "graphRCodeBtn")
            self.assertIsNotNone(scat_rcode)
            self.assertFalse(scat_rcode.isHidden())

            # 3. Switching to a multi-tab result restores tabBar and tab_corner_widget without intersecting GraphFrame R Code
            win.show_result(doe_entry)
            _APP.processEvents()
            self.assertTrue(win.result_tabs.tabBar().isVisible())
            self.assertTrue(win.tab_corner_widget.isVisible())

            ost_entry = win.presenter.one_sample_t(settings={"data_format": 0, "sample_cols": [3]})
            win.show_result(ost_entry)
            _APP.processEvents()
            self.assertTrue(win.result_tabs.tabBar().isVisible())
            self.assertTrue(win.tab_corner_widget.isVisible())
            self.assertEqual(win.result_tabs.tabText(win.result_tabs.currentIndex()), "Report")

            graph_idx = next(
                i for i in range(win.result_tabs.count()) if win.result_tabs.tabText(i) == "Graph"
            )
            win.result_tabs.setCurrentIndex(graph_idx)
            _APP.processEvents()
            self.assertTrue(win.result_tabs.tabBar().isVisible())
            self.assertTrue(win.tab_corner_widget.isVisible())
            ost_rcode = win._active_graph_frame.findChild(QToolButton, "graphRCodeBtn")
            self.assertIsNotNone(ost_rcode)
            self.assertFalse(ost_rcode.isHidden())
            self.assertFalse(_global_rect(win.tab_corner_widget).intersects(_global_rect(ost_rcode)))

            # 4. Investigation entries remain non-pure-graph (corner widget visible, tab_copy_r_btn hidden)
            ws_attr = win.presenter.add_worksheet("Attr_Inv")
            ws_attr.columns = [
                Column("Defects", "number", [2, 3, 1, 22, 2, 4, 3, 2, 1, 3]),
                Column("Inspected", "number", [100] * 10),
            ]
            win.presenter.worksheet = ws_attr
            p_base = win.presenter.attribute_control_chart(
                {"chart_type": "P", "variables": [0], "is_subgroup_col": True, "subgroup_col_idx": 1}
            )
            inv_dlg = AttributeInvestigationDialog(win, p_base)
            try:
                inv_dlg.notes["cause"].setPlainText("Nozzle shift")
                inv_dlg.notes["evidence"].setPlainText("Row 4 = 22/100")
                inv_dlg.notes["action"].setPlainText("Realigned nozzle")
                inv_dlg.save()
                inv_entry = inv_dlg.saved_entry
                self.assertIsNotNone(inv_entry)
            finally:
                inv_dlg.deleteLater()

            win.show_result(inv_entry, target_tab="Report")
            _APP.processEvents()
            self.assertTrue(win.tab_corner_widget.isVisible())
            self.assertTrue(win.tab_copy_r_btn.isHidden())
        finally:
            self._cleanup_window(win)

    def test_translator_counts_for_attribute_doe_and_legacy_mpx_autoheal(self):
        win = self._make_window()
        try:
            # 1. Attribute P chart (10 subgroups) on a fresh worksheet without pre-populated row_ids
            ws_base = Worksheet(
                "Attr_Base",
                [
                    Column("Defects", "number", [2, 3, 1, 22, 2, 4, 3, 2, 1, 3]),
                    Column("Inspected", "number", [100] * 10),
                    Column("Batch", "text", ["B1", "B1", "B1", "Spike", "B2", "B2", "B2", "B3", "B3", "B3"]),
                ],
            )
            win.presenter.worksheet = ws_base
            p_base = win.presenter.attribute_control_chart(
                {"chart_type": "P", "variables": [0], "is_subgroup_col": True, "subgroup_col_idx": 1}
            )
            conn_p, _ = win._resolve_entry_connected_analysis(p_base)
            self.assertIsNotNone(conn_p)
            self.assertTrue(str(conn_p["worksheet_id"]).startswith("ws-"))
            self.assertEqual(len(conn_p["fitted_row_ids"]), 10)
            win.show_result(p_base, target_tab="Report")
            _APP.processEvents()
            bar_p = win.result_tabs.currentWidget().content.findChild(StatCraftAnalysisBar)
            self.assertIsNotNone(bar_p)
            self.assertIn("N = 10", bar_p.model_info.text())
            self.assertNotIn("N = 0", bar_p.model_info.text())

            # 2. Attribute exclusion sensitivity excluding row 4 -> 9 fitted subgroups
            sens_entry = run_attribute_sensitivity(
                win.presenter,
                p_base,
                mode="exclusion",
                exclude_rows_spec="4",
                treatment="exclude_rows",
            )
            conn_sens, _ = win._resolve_entry_connected_analysis(sens_entry)
            self.assertIsNotNone(conn_sens)
            self.assertEqual(len(conn_sens["fitted_row_ids"]), 9)
            win.show_result(sens_entry, target_tab="Report")
            _APP.processEvents()
            bar_sens = win.result_tabs.currentWidget().content.findChild(StatCraftAnalysisBar)
            self.assertIsNotNone(bar_sens)
            self.assertIn("N = 9", bar_sens.model_info.text())
            self.assertNotIn("N = 0", bar_sens.model_info.text())

            # 3. Attribute replay on 10-row Attr_Batch2
            template = approve_attribute(win.presenter, p_base, max_signals=0, max_center=0.05)
            ws_b2 = win.presenter.add_worksheet("Attr_Batch2")
            ws_b2.columns = [
                Column("Defects", "number", [1, 2, 2, 1, 3, 2, 1, 2, 1, 2]),
                Column("Inspected", "number", [100] * 10),
            ]
            win.presenter.worksheet = ws_b2
            rep_entry = replay_attribute(
                win.presenter,
                template,
                count_index=0,
                size_index=1,
            )
            win.show_result(rep_entry, target_tab="Report")
            _APP.processEvents()
            bar_rep = win.result_tabs.currentWidget().content.findChild(StatCraftAnalysisBar)
            self.assertIsNotNone(bar_rep)
            self.assertIn("N = 10", bar_rep.model_info.text())
            self.assertNotIn("N = 0", bar_rep.model_info.text())

            # 4. Factorial Design creation (stored 4-run half-fraction + preview-only 8-run full)
            fac_stored = win.presenter.create_factorial(
                [
                    {"name": "A", "low": -1, "high": 1},
                    {"name": "B", "low": -1, "high": 1},
                    {"name": "C", "low": -1, "high": 1},
                ],
                generators={"C": "AB"},
                randomize=False,
                store_in_worksheet=True,
                result_level="full_defining",
            )
            win.show_result(fac_stored, target_tab="Report")
            _APP.processEvents()
            bar_fac_s = win.result_tabs.currentWidget().content.findChild(StatCraftAnalysisBar)
            self.assertIsNotNone(bar_fac_s)
            self.assertIn("Design Summary", bar_fac_s.model_info.text())
            self.assertIn("Runs = 4", bar_fac_s.model_info.text())
            self.assertNotIn("N = 0", bar_fac_s.model_info.text())

            fac_preview = win.presenter.create_factorial(
                [
                    {"name": "A", "low": -1, "high": 1},
                    {"name": "B", "low": -1, "high": 1},
                    {"name": "C", "low": -1, "high": 1},
                ],
                randomize=False,
                store_in_worksheet=False,
            )
            win.show_result(fac_preview, target_tab="Report")
            _APP.processEvents()
            bar_fac_p = win.result_tabs.currentWidget().content.findChild(StatCraftAnalysisBar)
            self.assertIsNotNone(bar_fac_p)
            self.assertIn("Design Summary", bar_fac_p.model_info.text())
            self.assertIn("Runs = 8", bar_fac_p.model_info.text())
            self.assertNotIn("N = 0", bar_fac_p.model_info.text())

            # 5. Legacy cached generic connected_analysis auto-heal (fresh vs genuinely stale)
            win.presenter.select_worksheet(win.presenter.native_project.worksheets.index(ws_base))
            legacy_sens = copy.deepcopy(sens_entry)
            legacy_sens["connected_analysis"]["worksheet_id"] = "ws-default"
            legacy_sens["connected_analysis"]["row_ids"] = []
            legacy_sens["connected_analysis"]["fitted_row_ids"] = []
            legacy_sens["connected_analysis"]["omitted_row_ids"] = []
            # Unchanged worksheet: auto-heals to In Sync + N = 9
            win.show_result(legacy_sens, target_tab="Report")
            _APP.processEvents()
            bar_healed = win.result_tabs.currentWidget().content.findChild(StatCraftAnalysisBar)
            self.assertIsNotNone(bar_healed)
            healed_badges = [lbl.text() for lbl in bar_healed.findChildren(QLabel)]
            self.assertIn("✓ In Sync", healed_badges)
            self.assertIn("N = 9", bar_healed.model_info.text())
            self.assertGreater(len(legacy_sens["connected_analysis"]["fitted_row_ids"]), 0)

            # Mutated worksheet (stale fingerprint): preserves stale warning AND shows N = 9 (not N = 0)
            stale_sens = copy.deepcopy(sens_entry)
            stale_sens["connected_analysis"]["worksheet_id"] = "ws-default"
            stale_sens["connected_analysis"]["row_ids"] = []
            stale_sens["connected_analysis"]["fitted_row_ids"] = []
            stale_sens["connected_analysis"]["data_fingerprint"] = "deadbeef"
            win.show_result(stale_sens, target_tab="Report")
            _APP.processEvents()
            bar_stale = win.result_tabs.currentWidget().content.findChild(StatCraftAnalysisBar)
            self.assertIsNotNone(bar_stale)
            stale_badges = [lbl.text() for lbl in bar_stale.findChildren(QLabel)]
            self.assertIn("⚠ Data Modified Since Fit", stale_badges)
            self.assertIn("N = 9", bar_stale.model_info.text())
            self.assertNotIn("N = 0", bar_stale.model_info.text())

            # 6. Minimal generic bar with no fitted_row_ids and no result counts omits "N = 0"
            minimal_bar = StatCraftAnalysisBar(
                win,
                {"title": "Empty", "recipe": {"action": "custom"}},
                {
                    "title": "Empty",
                    "analysis_type": "custom",
                    "worksheet_name": ws_base.name,
                    "response_col_id": "generic",
                    "row_ids": [],
                    "fitted_row_ids": [],
                },
            )
            try:
                self.assertNotIn("N = 0", minimal_bar.model_info.text())
            finally:
                minimal_bar.deleteLater()

            # 7. MPX save/reopen preserves accurate translator counts across Attribute & Factorial reports
            with tempfile.TemporaryDirectory() as tmpdir:
                mpx_path = Path(tmpdir) / "qa2_polish.mpx"
                win.presenter.save(mpx_path)
                reopened = Presenter()
                reopened.load(mpx_path)
                win2 = ModernWindow(reopened, sandbox_mode=True)
                win2.closeEvent = lambda event: event.accept()
                try:
                    for eid, expected_token in (
                        (p_base["entry_id"], "N = 10"),
                        (sens_entry["entry_id"], "N = 9"),
                        (rep_entry["entry_id"], "N = 10"),
                        (fac_stored["entry_id"], "Runs = 4"),
                    ):
                        rec = next(e for e in reopened.history if e.get("entry_id") == eid)
                        win2.show_result(rec, target_tab="Report")
                        _APP.processEvents()
                        bar2 = win2.result_tabs.currentWidget().content.findChild(StatCraftAnalysisBar)
                        self.assertIsNotNone(bar2)
                        self.assertIn(expected_token, bar2.model_info.text())
                        self.assertNotIn("N = 0", bar2.model_info.text())
                finally:
                    reopened.dirty = False
                    reopened._results_dirty = False
                    win2.close()
                    win2.deleteLater()
                    _APP.processEvents()
        finally:
            self._cleanup_window(win)


if __name__ == "__main__":
    unittest.main()
