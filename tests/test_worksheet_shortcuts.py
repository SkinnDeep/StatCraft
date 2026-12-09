"""Regression tests for worksheet navigation, selection, and editing shortcuts."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from statcraft.model import Column, Worksheet
from statcraft.modern_app import ModernWindow


class WorksheetShortcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_ctrl_enter_jumps_to_top_of_next_column(self):
        win = ModernWindow(sandbox_mode=True)
        try:
            win.presenter.worksheet = Worksheet(
                "S1",
                [Column("A", "number", [1.0, 2.0, 3.0]), Column("B", "number", [4.0, 5.0, 6.0])],
            )
            win.refresh()
            win.table.setCurrentCell(2, 0)
            QTest.keyClick(win.table, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(win.table.currentRow(), 0)
            self.assertEqual(win.table.currentColumn(), 1)
        finally:
            win.presenter.dirty = False
            win.close()
            win.deleteLater()
            self.app.processEvents()

    def test_ctrl_l_opens_command_line_and_f4_shortcuts_bound(self):
        win = ModernWindow(sandbox_mode=True)
        try:
            self.assertEqual(win.next_brushed_action.shortcut().toString(), "F4")
            self.assertEqual(win.prev_brushed_action.shortcut().toString(), "Shift+F4")
            self.assertTrue(win.command_line_pane.isHidden())
            win.open_command_line()
            self.assertFalse(win.command_line_pane.isHidden())
            win.toggle_command_line()
            self.assertTrue(win.command_line_pane.isHidden())
        finally:
            win.presenter.dirty = False
            win.close()
            win.deleteLater()
            self.app.processEvents()

    def test_backspace_clears_multi_cell_selection_and_shift_row_selects_range(self):
        win = ModernWindow(sandbox_mode=True)
        try:
            win.presenter.worksheet = Worksheet(
                "S2",
                [Column("A", "number", [10.0, 20.0, 30.0, 40.0]), Column("B", "number", [1.0, 2.0, 3.0, 4.0])],
            )
            win.refresh()
            # Multi-cell range selection + Backspace -> clears all selected cells
            from PySide6.QtWidgets import QTableWidgetSelectionRange
            win.table.setRangeSelected(QTableWidgetSelectionRange(0, 0, 1, 1), True)
            QTest.keyClick(win.table, Qt.Key.Key_Backspace)
            self.assertIsNone(win.presenter.worksheet.columns[0].values[0])
            self.assertIsNone(win.presenter.worksheet.columns[0].values[1])
            self.assertIsNone(win.presenter.worksheet.columns[1].values[0])
            self.assertIsNone(win.presenter.worksheet.columns[1].values[1])
            self.assertEqual(win.presenter.worksheet.columns[0].values[2], 30.0)

            # Row header anchor + Shift+Click selects contiguous rows 1..3
            win._row_selection_anchor = 1
            win.select_worksheet_row(1, extend=False)
            lo, hi = 1, 3
            for r in range(lo + 1, hi + 1):
                win.select_worksheet_row(r, extend=True)
            self.assertEqual(sorted(win._selected_rows), [1, 2, 3])
        finally:
            win.presenter.dirty = False
            win.close()
            win.deleteLater()
            self.app.processEvents()

    def test_pure_graph_opens_without_report_or_text_export_tabs(self):
        win = ModernWindow(sandbox_mode=True)
        try:
            win.presenter.worksheet = Worksheet(
                "G1",
                [Column("X", "number", [1.0, 2.0, 3.0]), Column("Y", "number", [2.0, 4.0, 6.0])],
            )
            entry = win.presenter.scatter_plot(1, 0)
            win.show_result(entry)
            self.assertEqual(win.result_tabs.tabText(win.result_tabs.currentIndex()), "Graph")
            self.assertTrue(win.result_tabs.tabBar().isHidden())
        finally:
            win.presenter.dirty = False
            win.close()
            win.deleteLater()
            self.app.processEvents()

    def test_hidden_columns_in_dialogs_and_conditional_rules_and_shortcuts(self):
        from statcraft.conditional_formatting import effective_highlights
        from statcraft.variable_dialogs import ProcedureDialog

        col = Column("V", "number", [1.0, 5.0, 10.0])
        hl_ne = effective_highlights(col, 3, rules=[{"type": "not_equal_to", "param1": 5.0, "color": "#fecaca"}])
        self.assertEqual(sorted(hl_ne.keys()), ["0", "2"])
        hl_nb = effective_highlights(col, 3, rules=[{"type": "not_between", "param1": 2.0, "param2": 8.0, "color": "#fecaca"}])
        self.assertEqual(sorted(hl_nb.keys()), ["0", "2"])

        win = ModernWindow(sandbox_mode=True)
        try:
            win.presenter.worksheet = Worksheet(
                "H1",
                [Column("A", "number", [1.0, 2.0]), Column("B", "number", [3.0, 4.0])],
            )
            win._hidden_columns = {1}
            win._use_hidden_in_dialogs = False
            dlg_hide = ProcedureDialog(win, "TestHide", win.presenter.worksheet, selectors=[{"key": "x", "label": "Var:"}])
            self.assertEqual(dlg_hide.available.count(), 1)
            dlg_hide.deleteLater()

            win._use_hidden_in_dialogs = True
            dlg_show = ProcedureDialog(win, "TestShow", win.presenter.worksheet, selectors=[{"key": "x", "label": "Var:"}])
            self.assertEqual(dlg_show.available.count(), 2)
            dlg_show.deleteLater()

            # Ctrl+Shift+D is owned uniquely by dark_mode_action (no duplicate on toggle_theme_action)
            self.assertEqual(win.toggle_theme_action.shortcut().toString(), "")
            self.assertEqual(win.dark_mode_action.shortcut().toString(), "Ctrl+Shift+D")
            self.assertEqual([s.toString() for s in win.format_column_action.shortcuts()], ["Ctrl+1", "Ctrl+B"])
        finally:
            win.presenter.dirty = False
            win.close()
            win.deleteLater()
            self.app.processEvents()

    def test_navigator_collapse_persistence_and_shift_home_end_and_up_to_name_row(self):
        win = ModernWindow(sandbox_mode=True)
        try:
            win.presenter.worksheet = Worksheet(
                "S3",
                [Column("A", "number", [1.0, 2.0]), Column("B", "number", [3.0, 4.0]), Column("C", "number", [5.0, 6.0])],
            )
            win.refresh()
            # Up at Row 0 moves focus to column_names
            win.table.setCurrentCell(0, 1)
            QTest.keyClick(win.table, Qt.Key.Key_Up)
            self.assertEqual(win.column_names.currentColumn(), 1)

            # Shift+Home selects from currentColumn() to 0
            win.table.setCurrentCell(0, 2)
            QTest.keyClick(win.table, Qt.Key.Key_Home, Qt.KeyboardModifier.ShiftModifier)
            self.assertEqual(win.table.currentColumn(), 0)
            ranges = win.table.selectedRanges()
            self.assertTrue(any(r.leftColumn() == 0 and r.rightColumn() == 2 for r in ranges))

            # Navigator collapse key stays collapsed across refresh()
            win.presenter.scatter_plot(1, 0)
            win.refresh()
            top = win.navigator.topLevelItem(0)
            self.assertIsNotNone(top)
            win.navigator.collapseItem(top)
            win._record_nav_expand_state(top, False)
            win.refresh()
            self.assertFalse(win.navigator.topLevelItem(0).isExpanded())

            # Ctrl+Shift+Down extends selection from (0, 0) to bottom of block (1, 0)
            win.table.setCurrentCell(0, 0)
            QTest.keyClick(win.table, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            self.assertEqual(win.table.currentRow(), 1)
            self.assertTrue(any(r.topRow() == 0 and r.bottomRow() == 1 and r.leftColumn() == 0 for r in win.table.selectedRanges()))
        finally:
            win.presenter.dirty = False
            win.close()
            win.deleteLater()
            self.app.processEvents()

    def test_delete_key_removes_cells_and_asterisks_and_clear_cells_trims_trailing(self):
        from PySide6.QtWidgets import QTableWidgetSelectionRange

        win = ModernWindow(sandbox_mode=True)
        try:
            win.presenter.worksheet = Worksheet(
                "S_DEL",
                [
                    Column("A", "number", [10.0, 20.0, 30.0]),
                    Column("B", "number", [10.0, None, 30.0]),
                    Column("C", "number", [10.0, None, None, 40.0]),
                    Column("D", "number", [1.0, 2.0, 3.0]),
                    Column("E", "number", [100.0, 200.0, 300.0]),
                ],
            )
            win.refresh()

            # 1. Single cell in middle via Delete key -> removed & shifted up without leftover '*', undo restores.
            win.table.clearSelection()
            win.table.setCurrentCell(1, 0)
            win.table.setRangeSelected(QTableWidgetSelectionRange(1, 0, 1, 0), True)
            QTest.keyClick(win.table, Qt.Key.Key_Delete)
            self.assertEqual(win.presenter.worksheet.columns[0].values, [10.0, 30.0])
            self.assertEqual(win.table.item(2, 0).text(), "")
            win.undo()
            self.assertEqual(win.presenter.worksheet.columns[0].values, [10.0, 20.0, 30.0])

            # 2. Leftover '*' in middle via Delete key -> completely removed.
            self.assertEqual(win.table.item(1, 1).text(), "*")
            win.table.clearSelection()
            win.table.setCurrentCell(1, 1)
            win.table.setRangeSelected(QTableWidgetSelectionRange(1, 1, 1, 1), True)
            QTest.keyClick(win.table, Qt.Key.Key_Delete)
            self.assertEqual(win.presenter.worksheet.columns[1].values, [10.0, 30.0])

            # 3. Trailing '*' exposed when bottom value deleted -> trailing None trimmed completely.
            win.table.clearSelection()
            win.table.setCurrentCell(3, 2)
            win.table.setRangeSelected(QTableWidgetSelectionRange(3, 2, 3, 2), True)
            QTest.keyClick(win.table, Qt.Key.Key_Delete)
            self.assertEqual(win.presenter.worksheet.columns[2].values, [10.0])
            self.assertEqual(win.table.item(1, 2).text(), "")
            self.assertEqual(win.table.item(2, 2).text(), "")
            self.assertEqual(win.table.item(3, 2).text(), "")

            # 4. Full-range single-column selection + Delete key -> emptied completely.
            win.table.clearSelection()
            win.table.setCurrentCell(0, 3)
            win.table.setRangeSelected(QTableWidgetSelectionRange(0, 3, 2, 3), True)
            QTest.keyClick(win.table, Qt.Key.Key_Delete)
            self.assertEqual(win.presenter.worksheet.columns[3].values, [])
            for r in range(3):
                self.assertEqual(win.table.item(r, 3).text(), "")

            # 5. Clear Cells on single bottom cell trims trailing '*', while interior cell keeps '*' alignment.
            win.table.clearSelection()
            win.table.setCurrentCell(2, 4)
            win.table.setRangeSelected(QTableWidgetSelectionRange(2, 4, 2, 4), True)
            win.clear_cells()
            self.assertEqual(win.presenter.worksheet.columns[4].values, [100.0, 200.0])

            win.table.clearSelection()
            win.table.setCurrentCell(0, 4)
            win.table.setRangeSelected(QTableWidgetSelectionRange(0, 4, 0, 4), True)
            win.clear_cells()
            self.assertEqual(win.presenter.worksheet.columns[4].values, [None, 200.0])
            self.assertEqual(win.table.item(0, 4).text(), "*")

            # 6. Delete key while focused in ToolSearchBar edits query text instead of worksheet.
            win.tool_search_bar.focus_search()
            win.tool_search_bar.query_edit.setText("anova")
            win.tool_search_bar.query_edit.setCursorPosition(0)
            QTest.keyClick(win.tool_search_bar.query_edit, Qt.Key.Key_Delete)
            self.assertEqual(win.tool_search_bar.query_edit.text(), "nova")
            self.assertEqual(win.presenter.worksheet.columns[4].values, [None, 200.0])
            win.tool_search_bar.hide_popup()

            # 7. Selected row header + delete_selected_cells removes full row across all columns.
            win.select_worksheet_row(1, extend=False)
            win.delete_selected_cells()
            self.assertEqual(win.presenter.worksheet.columns[0].values, [10.0, 30.0])
            self.assertEqual(win.presenter.worksheet.columns[4].values, [])
        finally:
            win.presenter.dirty = False
            win.presenter._results_dirty = False
            win.close()
            win.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
