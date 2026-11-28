"""Regression tests for v122.0.0-qa4 Report Samples filtering, near-zero chart ticks, and compact Split View."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QTableWidget

from statcraft import modern_charts, modern_expanded_charts, settings_scope
from statcraft.app import Presenter
from statcraft.model import Column, Worksheet
from statcraft.modern_app import ModernWindow
from statcraft.modern_expanded_charts import ExpandedChartWidget


_APP = QApplication.instance() or QApplication([])


def _everyday24_length_worksheet() -> Worksheet:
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
    return Worksheet(
        "Everyday24",
        [
            Column("Length", "number", length),
            Column("Width", "number", width),
        ],
    )


def _table_headers(table: QTableWidget) -> list[str]:
    return [
        table.horizontalHeaderItem(c).text() if table.horizontalHeaderItem(c) is not None else ""
        for c in range(table.columnCount())
    ]


class VisualPolishQa4Tests(unittest.TestCase):
    def _make_window(self, width: int = 1280, height: int = 672, dark: bool = False) -> ModernWindow:
        win = ModernWindow(sandbox_mode=True)
        win.closeEvent = lambda event: event.accept()
        win.set_dark_mode(dark)
        win.resize(width, height)
        win.show()
        _APP.processEvents()
        return win

    def _cleanup_window(self, win: ModernWindow) -> None:
        win.presenter.dirty = False
        win.presenter._results_dirty = False
        win.close()
        win.deleteLater()
        _APP.processEvents()

    def test_one_sample_t_and_z_samples_tables_hide_raw_data_and_use_standard_headers(self):
        prev_ws = settings_scope._sandbox_workspace
        with tempfile.TemporaryDirectory() as tmp_dir:
            settings_scope.configure_sandbox_process(Path(tmp_dir))
            win = self._make_window(1280, 672, dark=False)
            try:
                win.presenter.worksheet = _everyday24_length_worksheet()
                win.refresh()

                e_t = win.presenter.one_sample_t(
                    {"data_format": 0, "sample_cols": [0], "perform_test": True, "hypothesized_mean": 10.0}
                )
                win.show_result(e_t, target_tab="Report")
                _APP.processEvents()
                content = win.result_tabs.currentWidget().content
                t_tables = content.findChildren(QTableWidget)
                self.assertTrue(t_tables, "One-Sample t Report missing Samples table")
                t_table = t_tables[0]
                t_headers = _table_headers(t_table)
                self.assertNotIn("Raw Data", t_headers)
                self.assertEqual(
                    t_headers,
                    ["Sample", "N", "Mean", "StDev", "SE Mean", "DF", "Lower CI", "Upper CI", "T-Value", "P-Value"],
                )
                for col in range(t_table.columnCount()):
                    txt = t_table.item(0, col).text()
                    self.assertFalse(", " in txt and "9.82" in txt, f"Raw data leaked into cell {col}: {txt}")

                e_z = win.presenter.one_sample_z(
                    {"data_format": 0, "sample_cols": [0], "sigma": 0.2, "perform_test": True, "hypothesized_mean": 10.0}
                )
                win.show_result(e_z, target_tab="Report")
                _APP.processEvents()
                content_z = win.result_tabs.currentWidget().content
                z_tables = content_z.findChildren(QTableWidget)
                self.assertTrue(z_tables, "One-Sample Z Report missing Samples table")
                z_table = z_tables[0]
                z_headers = _table_headers(z_table)
                self.assertNotIn("Raw Data", z_headers)
                self.assertEqual(
                    z_headers,
                    ["Sample", "N", "Mean", "SE Mean", "Lower CI", "Upper CI", "Z-Value", "P-Value"],
                )
                for col in range(z_table.columnCount()):
                    txt = z_table.item(0, col).text()
                    self.assertFalse(", " in txt and "9.82" in txt, f"Raw data leaked into Z cell {col}: {txt}")
            finally:
                self._cleanup_window(win)
                settings_scope._sandbox_workspace = prev_ws

    def test_span_relative_near_zero_fmt_and_probability_plot_axis(self):
        for fmt_fn in (modern_expanded_charts._fmt, modern_charts._fmt):
            self.assertEqual(fmt_fn(-4.440892098500626e-16, span=4.362), "0")
            self.assertEqual(fmt_fn(-0.0), "0")
            self.assertEqual(fmt_fn(0.0), "0")
            self.assertEqual(fmt_fn(2.5e-15, span=1e-14), "2.5e-15")

        p = Presenter()
        p.worksheet = _everyday24_length_worksheet()
        entry = p.expanded_graph("probability_plot", [0])
        widget = ExpandedChartWidget(entry)
        try:
            widget.resize(800, 420)
            drawn_labels: list[str] = []
            orig_text = widget._text

            def _capture_text(painter, rect, text, *args, **kwargs):
                drawn_labels.append(str(text))
                return orig_text(painter, rect, text, *args, **kwargs)

            widget._text = _capture_text
            pixmap = widget.grab()
            self.assertFalse(pixmap.isNull())
            self.assertIn("0", drawn_labels, f"Expected snapped '0' X-axis tick in {drawn_labels}")
            for lbl in drawn_labels:
                self.assertNotIn("e-16", lbl.lower(), f"Found unsnapped e-16 tick: {lbl}")
                self.assertNotIn("e-15", lbl.lower(), f"Found unsnapped e-15 tick: {lbl}")
        finally:
            widget.close()
            widget.deleteLater()
            _APP.processEvents()

        # Verify ChartWidget._axes non-nice_ticks branch also snaps near-zero midpoint noise to "0"
        dummy = modern_charts.ChartWidget.__new__(modern_charts.ChartWidget)
        dummy.annotation_axes = {}
        dummy.annotation_positions = {}
        dummy.annotation_limits = {}
        dummy.panel_annotation_limits = {}
        dummy._panel_index = 0
        dummy.annotation_grid = False
        dummy.annotation_x_ref = []
        dummy.annotation_y_ref = []
        dummy.remember_axes = lambda plot: None
        dummy.graph_style = lambda key, **kw: dict(color="#697884", line_width=1, visible=True)
        chart_labels: list[str] = []
        dummy._text = lambda p, rect, txt, *a, **kw: chart_labels.append(str(txt))
        img = QImage(500, 200, QImage.Format.Format_ARGB32)
        painter = QPainter(img)
        try:
            dummy._axes(
                painter,
                QRectF(0, 0, 500, 200),
                (-2.181 - 4.440892098500626e-16, 2.181),
                (-1.0 - 4.440892098500626e-16, 1.0),
                "Theoretical Quantile",
                "Length",
                nice_ticks=False,
            )
        finally:
            painter.end()
        self.assertIn("0", chart_labels)
        for lbl in chart_labels:
            self.assertNotIn("e-16", lbl.lower())

    def test_compact_split_view_shows_samples_row0_and_keeps_worksheet_visible(self):
        prev_ws = settings_scope._sandbox_workspace
        for width, height in ((1203, 665), (1280, 672)):
            for dark in (False, True):
                with tempfile.TemporaryDirectory() as tmp_dir:
                    settings_scope.configure_sandbox_process(Path(tmp_dir))
                    win = self._make_window(width, height, dark=dark)
                    try:
                        win.presenter.worksheet = _everyday24_length_worksheet()
                        entry = win.presenter.one_sample_t(
                            {"data_format": 0, "sample_cols": [0], "perform_test": True, "hypothesized_mean": 10.0}
                        )
                        win.show_result(entry, target_tab="Report")
                        _APP.processEvents()

                        scroll = win.result_tabs.currentWidget()
                        content = scroll.content
                        tables = content.findChildren(QTableWidget)
                        self.assertTrue(tables)
                        table0 = tables[0]
                        self.assertEqual(table0.columnCount(), 10)
                        if _APP.platformName() != "offscreen":
                            self.assertFalse(
                                table0.horizontalScrollBar().isVisible(),
                                f"{width}x{height} dark={dark}: horizontal scrollbar unexpectedly visible",
                            )
                        row0_bottom = (
                            table0.mapTo(content, QPoint(0, 0)).y()
                            + table0.horizontalHeader().height()
                            + table0.rowHeight(0)
                        )
                        vp_h = scroll.viewport().height()
                        self.assertLessEqual(
                            row0_bottom,
                            vp_h,
                            f"{width}x{height} dark={dark}: Samples row 0 bottom ({row0_bottom}) clipped below viewport ({vp_h})",
                        )
                        split_sizes = win.work_splitter.sizes()
                        self.assertGreaterEqual(
                            split_sizes[1],
                            150,
                            f"{width}x{height} dark={dark}: worksheet split too small ({split_sizes})",
                        )
                    finally:
                        self._cleanup_window(win)
                        settings_scope._sandbox_workspace = prev_ws


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(VisualPolishQa4Tests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    rc = 0 if result.wasSuccessful() else 1
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    k32.TerminateProcess(k32.GetCurrentProcess(), rc)
