"""Tests for fuzzy menu-bar tool search, real-time menu locator, and freeze-panes init."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from statcraft.command_palette import (
    collect_menu_actions,
    collect_menu_tools,
    damerau_levenshtein,
    search_menu_tools,
)
from statcraft.modern_app import ModernWindow


class TestToolSearchAndMenuLocator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = ModernWindow(sandbox_mode=True)
        self.window.show()
        self.app.processEvents()
        self.tools = collect_menu_tools(self.window.menuBar())

    def tearDown(self):
        self.window.menu_locator.clear()
        self.window.tool_search_bar.hide_popup()
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def test_damerau_levenshtein_and_menu_collection(self):
        self.assertEqual(damerau_levenshtein("anova", "anvoa"), 1)
        self.assertEqual(damerau_levenshtein("histogram", "histgoram"), 1)
        self.assertGreater(len(self.tools), 60)
        self.assertEqual(len(collect_menu_actions(self.window.menuBar())), len(self.tools))
        # Every tool entry carries a non-empty menu_chain ending at its own action.
        for entry in self.tools:
            self.assertGreaterEqual(len(entry.menu_chain), 1)
            self.assertIs(entry.menu_chain[-1][1], entry.action)

    def test_fuzzy_misspellings_synonyms_and_nonsense(self):
        typo_expectations = [
            ("histgoram", "Histogram"),
            ("regresion", "Regression"),
            ("capabilty", "Capability"),
            ("guage rr", "Gage"),
            ("weibul", "Weibull"),
            ("normlity", "Normality"),
            ("anvoa", "One-Way"),
            ("parreto", "Pareto"),
            ("scaterplot", "Scatterplot"),
            ("corelation", "Correlation"),
            ("factoral", "Factorial"),
        ]
        for query, expected_substr in typo_expectations:
            with self.subTest(query=query):
                matches = search_menu_tools(query, self.tools, limit=8)
                self.assertTrue(matches, f"Expected matches for {query!r}")
                top_paths = " | ".join(m[0].breadcrumb for m in matches[:5])
                self.assertIn(expected_substr.lower(), top_paths.lower())

        synonym_expectations = [
            ("cpk", "Capability"),
            ("ols", "Regression"),
            ("grr", "Gage"),
            ("glm", "General Linear Model"),
            ("imr", "I-MR"),
            ("t test", "t"),
            ("regression fit", "Fit Regression Model"),
        ]
        for query, expected_substr in synonym_expectations:
            with self.subTest(query=query):
                matches = search_menu_tools(query, self.tools, limit=8)
                self.assertTrue(matches, f"Expected matches for {query!r}")
                top_paths = " | ".join(m[0].breadcrumb for m in matches[:5])
                self.assertIn(expected_substr.lower(), top_paths.lower())

        self.assertEqual(search_menu_tools("zzzzqqqqxxxx", self.tools), [])

    def test_clicking_search_result_locates_menu_without_launching(self):
        bar = self.window.tool_search_bar
        header = self.window.tool_search_header
        menubar = self.window.menuBar()
        self.assertIsNone(menubar.cornerWidget(Qt.Corner.TopRightCorner))
        self.assertTrue(header.isVisible())
        self.assertTrue(bar.isVisible())
        self.assertLess(
            header.mapTo(self.window, header.rect().topLeft()).y(),
            menubar.mapTo(self.window, menubar.rect().topLeft()).y(),
        )
        win_center_x = self.window.rect().center().x()
        bar_center_x = bar.mapTo(self.window, bar.rect().center()).x()
        self.assertLessEqual(abs(bar_center_x - win_center_x), 4)
        self.assertTrue(bar.shortcut_badge.isVisible())

        bar.focus_search()
        bar.query_edit.setText("histgoram")
        self.app.processEvents()
        self.assertFalse(bar.shortcut_badge.isVisible())
        self.assertTrue(bar.popup.isVisible())
        self.assertGreaterEqual(bar.popup.results_list.count(), 1)
        popup_center_x = bar.popup.geometry().center().x()
        bar_global_center_x = bar.mapToGlobal(bar.rect().center()).x()
        self.assertLessEqual(abs(popup_center_x - bar_global_center_x), 6)

        first_item = bar.popup.results_list.item(0)
        entry = first_item.data(Qt.ItemDataRole.UserRole)
        self.assertIn("Histogram", entry.title)

        fired = []
        entry.action.triggered.connect(lambda _=False: fired.append("triggered"))

        # Clicking the result locates the tool in the real menu bar rather than launching it.
        bar.popup.results_list.itemClicked.emit(first_item)
        self.app.processEvents()

        self.assertEqual(fired, [])
        self.assertFalse(bar.popup.isVisible())
        locator = self.window.menu_locator
        self.assertEqual(len(locator.open_menus), len(entry.menu_chain))
        for menu, (_, expected_act) in zip(locator.open_menus, entry.menu_chain):
            self.assertTrue(menu.isVisible())
            self.assertIs(menu.activeAction(), expected_act)
        self.assertTrue(locator.callout.isVisible())
        self.assertIn("Graph", locator.callout.path_label.text())
        self.assertIn("Histogram", locator.callout.path_label.text())

        locator.clear()
        self.assertFalse(locator.callout.isVisible())
        self.assertEqual(locator.open_menus, [])

    def test_enter_locates_nested_submenu_and_ctrl_enter_launches(self):
        bar = self.window.tool_search_bar
        bar.focus_search()
        bar.query_edit.setText("create factoral design")
        self.app.processEvents()
        entry = bar.popup.current_entry()
        self.assertIsNotNone(entry)
        self.assertIn("Create Factorial Design", entry.title)
        self.assertGreaterEqual(len(entry.menu_chain), 3)

        triggered = []
        with patch.object(entry.action, "trigger", side_effect=lambda: triggered.append(entry.title)):
            QTest.keyClick(bar.query_edit, Qt.Key.Key_Return)
            self.app.processEvents()
            self.assertEqual(triggered, [])
            locator = self.window.menu_locator
            self.assertEqual(len(locator.open_menus), len(entry.menu_chain))
            for menu, (_, expected_act) in zip(locator.open_menus, entry.menu_chain):
                self.assertTrue(menu.isVisible())
                self.assertIs(menu.activeAction(), expected_act)
            self.assertTrue(locator.callout.isVisible())
            self.assertIn("DOE", locator.callout.path_label.text())

            # Ctrl+Enter explicitly launches instead of locating.
            bar.focus_search()
            bar.query_edit.setText("create factoral design")
            self.app.processEvents()
            QTest.keyClick(bar.query_edit, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
            self.app.processEvents()
            self.assertEqual(triggered, [entry.title])

    def test_theme_mode_switch_and_freeze_panes(self):
        self.window.resize(1440, 800)
        self.app.processEvents()
        bar = self.window.tool_search_bar
        win_center_x = self.window.rect().center().x()
        bar_center_x = bar.mapTo(self.window, bar.rect().center()).x()
        self.assertLessEqual(abs(bar_center_x - win_center_x), 4)

        self.window.set_dark_mode(True)
        self.app.processEvents()
        self.window.set_dark_mode(False)
        self.app.processEvents()

        self.window.set_ui_mode("jmp")
        self.app.processEvents()
        self.assertIsNone(self.window.menuBar().cornerWidget(Qt.Corner.TopRightCorner))
        self.assertTrue(self.window.tool_search_header.isVisible())
        self.assertTrue(bar.isVisible())
        self.window.set_ui_mode("minitab")
        self.app.processEvents()

        self.window.table.setCurrentCell(1, 1)
        self.window.freeze_panes()
        self.app.processEvents()
        self.assertTrue(self.window.table.frozen_panes.active)
        self.window.unfreeze_panes()
        self.app.processEvents()
        self.assertFalse(self.window.table.frozen_panes.active)


if __name__ == "__main__":
    unittest.main()
