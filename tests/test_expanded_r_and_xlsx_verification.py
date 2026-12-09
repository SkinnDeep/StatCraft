"""Tests for expanded R Workbench (categorical OLS, RSM, Two-Way ANOVA) and Excel verification (One-Sample t, Paired t, Two-Way ANOVA)."""
from __future__ import annotations

import copy
from itertools import product
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('STATCRAFT_TESTING', '1')

from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication

from statcraft.app import Presenter
from statcraft.model import Column, Worksheet
from statcraft.modern_app import ModernWindow
from statcraft.r_verification import build_script as build_r_script, supports as supports_r, tab_name
from statcraft.response_surface import create as create_rsm_design
from statcraft.xlsx_verification import supports as supports_xlsx, write_verification
from tests.test_inference_r_and_xlsx_verification import InferenceExcelFormulaEvaluator

_APP = QApplication.instance() or QApplication([])


class ExpandedVerificationTests(unittest.TestCase):
    def _find_rscript(self) -> str | None:
        env = os.environ.get('STATCRAFT_QA_RSCRIPT')
        if env and Path(env).exists():
            return env
        found = shutil.which('Rscript')
        if found:
            return found
        default_win = Path(r'C:\Program Files\R\R-4.6.1\bin\x64\Rscript.exe')
        return str(default_win) if default_win.exists() else None

    def _run_r(self, script: str, expect_pass: bool = True) -> str:
        exe = self._find_rscript()
        if not exe:
            self.skipTest('Rscript not available')
        with tempfile.TemporaryDirectory() as tmp:
            sf = Path(tmp) / 'verify.R'
            sf.write_text(script, encoding='utf-8')
            proc = subprocess.run(
                [exe, '--vanilla', str(sf)],
                cwd=tmp,
                capture_output=True,
                encoding='utf-8',
                errors='replace',
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            if expect_pass:
                self.assertIn('Verification: PASS', proc.stdout, proc.stdout)
                self.assertTrue((Path(tmp) / 'Rplots.pdf').is_file())
            else:
                self.assertIn('Verification: DIFFERENCES FOUND', proc.stdout, proc.stdout)
            return proc.stdout

    def _assert_axis_readable(self, axis, check_gridlines=False):
        self.assertIs(axis.delete, False)
        self.assertEqual(axis.tickLblPos, 'low')
        self.assertEqual(axis.majorTickMark, 'out')
        if check_gridlines:
            self.assertEqual(axis.majorGridlines.spPr.line.solidFill.srgbClr, 'DFE5EC')

    def test_r_workbench_categorical_ols_rsm_and_twoway_anova(self):
        # 1. Categorical + quadratic + interaction OLS regression with exclude_rows
        p = Presenter()
        x1 = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0]
        mat = ['M1', 'M2', 'M3', 'M1', 'M2', 'M3', 'M1', 'M2', 'M3', 'M1', 'M2', 'M3']
        noise = [0.2, -0.3, 0.15, -0.25, 0.4, -0.1, 0.3, -0.2, 0.05, -0.35, 0.25, 0.1]
        y = [
            15.0 + 1.8 * x + 0.25 * (x ** 2) + (3.0 if m == 'M2' else (-2.0 if m == 'M3' else 0.0)) + noise[i]
            for i, (x, m) in enumerate(zip(x1, mat))
        ]
        y[5] += 40.0  # Outlier at row 6 to test exclude_rows=[6]
        p.worksheet = Worksheet(
            'CatOLS',
            [
                Column('Speed', 'number', x1),
                Column('Line', 'text', mat),
                Column('Output', 'number', y),
            ],
        )
        e_dummy = p.multiple_regression(
            2, [0], categorical_indices=[1], model_terms=[[0], [1], [0, 0], [0, 1]],
            categorical_coding={'scheme': '1_0', 'references': {'Line': 'M1'}},
            exclude_rows=[6],
        )
        e_eff = p.multiple_regression(
            2, [0], categorical_indices=[1], model_terms=[[0], [1], [0, 0]],
            categorical_coding={'scheme': 'minus_one_plus_one', 'references': {'Line': 'M3'}},
        )
        self.assertTrue(supports_r(e_dummy))
        self.assertTrue(supports_r(e_eff))
        self.assertEqual(tab_name(e_dummy), 'Verify_OLS.R')
        self._run_r(build_r_script(p, e_dummy))
        self._run_r(build_r_script(p, e_eff))

        # 2. Unblocked Response Surface (CCD with Lack-of-Fit & Pure Error)
        p_rsm = Presenter()
        rsm_ws = create_rsm_design(
            [{'name': 'Temp', 'low': 100.0, 'high': 200.0}, {'name': 'Time', 'low': 10.0, 'high': 30.0}],
            kind='central_composite',
            centers=5,
            randomize=False,
        )
        p_rsm.worksheet = rsm_ws
        rsm_noise = [0.25, -0.3, 0.15, -0.2, 0.35, -0.15, 0.2, -0.1, 0.3, -0.25, 0.1, -0.35, 0.05]
        y_rsm = []
        for i in range(rsm_ws.row_count):
            row = rsm_ws.row(i)
            t_c = (row[4] - 150.0) / 50.0
            tm_c = (row[5] - 20.0) / 10.0
            y_rsm.append(80.0 + 4.0 * t_c + 2.5 * tm_c - 3.0 * (t_c ** 2) - 1.5 * (tm_c ** 2) + 1.2 * t_c * tm_c + rsm_noise[i])
        rsm_ws.columns.append(Column('Yield', 'number', y_rsm))
        e_rsm = p_rsm.analyze_response_surface(6, [4, 5])
        self.assertTrue(supports_r(e_rsm))
        self.assertEqual(tab_name(e_rsm), 'Verify_RSM.R')
        self._run_r(build_r_script(p_rsm, e_rsm))

        # 3. Balanced Two-Way ANOVA (with & without interaction) vs unbalanced rejection
        p_2w = Presenter()
        combos = list(product(('A1', 'A2'), ('B1', 'B2', 'B3'))) * 2
        y_2w = [
            20.0 + (4.0 if a == 'A2' else 0.0) + (2.0 if b == 'B2' else (-3.0 if b == 'B3' else 0.0))
            + (2.5 if (a == 'A2' and b == 'B3') else 0.0) + (0.2 if i < 6 else -0.2)
            for i, (a, b) in enumerate(combos)
        ]
        p_2w.worksheet = Worksheet(
            'TwoWayR',
            [
                Column('FactA', 'text', [a for a, _ in combos]),
                Column('FactB', 'text', [b for _, b in combos]),
                Column('Resp', 'number', y_2w),
            ],
        )
        e_2w_int = p_2w.twoway_anova(2, 0, 1, fit_interaction=True)
        e_2w_add = p_2w.twoway_anova(2, 0, 1, fit_interaction=False)
        self.assertTrue(supports_r(e_2w_int))
        self.assertTrue(supports_r(e_2w_add))
        self.assertEqual(tab_name(e_2w_int), 'Verify_TwoWayANOVA.R')
        self._run_r(build_r_script(p_2w, e_2w_int))
        self._run_r(build_r_script(p_2w, e_2w_add))

        # Tamper detection -> DIFFERENCES FOUND
        tampered = copy.deepcopy(e_rsm)
        tampered['result']['f'] += 1.5
        self._run_r(build_r_script(p_rsm, tampered), expect_pass=False)

        # Unbalanced Two-Way ANOVA rejected by R and Excel verification
        p_2w.worksheet.columns[0].values.append('A1')
        p_2w.worksheet.columns[1].values.append('B1')
        p_2w.worksheet.columns[2].values.append(25.0)
        e_2w_unbal = p_2w.twoway_anova(2, 0, 1, fit_interaction=True)
        self.assertFalse(supports_r(e_2w_unbal))
        self.assertFalse(supports_xlsx(e_2w_unbal))

    def test_excel_verification_one_sample_t_paired_t_and_twoway_anova(self):
        p = Presenter()
        combos = list(product(('Low', 'High'), ('X', 'Y', 'Z'))) * 2
        p.worksheet = Worksheet(
            'Infer2Xlsx',
            [
                Column('S1', 'number', [10.2, 11.1, 10.8, 11.9, 12.4, 11.5]),
                Column('S2', 'number', [9.1, 9.8, 10.2, None, 11.0, 10.4]),
                Column('Before', 'number', [50.0, 54.0, 52.0, None, 58.0, 55.0]),
                Column('After', 'number', [47.0, 50.0, 51.0, 49.0, 53.0, 52.0]),
                Column('FA', 'text', [a for a, _ in combos] + [None] * 0),
                Column('FB', 'text', [b for _, b in combos]),
                Column('Y2W', 'number', [
                    30.0 + (5.0 if a == 'High' else 0.0) + (3.0 if b == 'Y' else (-2.0 if b == 'Z' else 0.0))
                    + (0.3 if i < 6 else -0.3)
                    for i, (a, b) in enumerate(combos)
                ]),
            ],
        )

        e_t1_multi = p.one_sample_t({
            'data_format': 0,
            'sample_cols': [0, 1],
            'perform_test': True,
            'hypothesized_mean': 10.0,
            'alternative': 'greater_than',
        })
        e_t1_notest = p.one_sample_t({'data_format': 0, 'sample_cols': [0], 'perform_test': False})
        e_tp = p.paired_t({
            'data_format': 1,
            'sample1_col': 2,
            'sample2_col': 3,
            'hypothesized_difference': 1.0,
            'alternative': 'not_equal',
        })
        e_2w_int = p.twoway_anova(6, 4, 5, fit_interaction=True)
        e_2w_add = p.twoway_anova(6, 4, 5, fit_interaction=False)

        for e in (e_t1_multi, e_t1_notest, e_tp, e_2w_int, e_2w_add):
            self.assertTrue(supports_xlsx(e))

        with tempfile.TemporaryDirectory() as tmp:
            for idx, (entry, mut_sheet_coord, mut_val) in enumerate([
                (e_t1_multi, ('Inputs', 'A2'), 99.0),
                (e_t1_notest, ('Inputs', 'A2'), 99.0),
                (e_tp, ('Inputs', 'A2'), 99.0),
                (e_2w_int, ('Inputs', 'D2'), 99.0),
                (e_2w_add, ('Inputs', 'D2'), 99.0),
            ], 1):
                out_path = Path(tmp) / f'exp_{idx}.xlsx'
                write_verification(out_path, p, entry)
                wb = load_workbook(out_path)
                self.assertEqual(wb.calculation.calcMode, 'auto')
                self.assertTrue(wb.calculation.fullCalcOnLoad)
                ver = wb['Verification']
                self.assertGreaterEqual(len(ver._charts), 1)
                self._assert_axis_readable(ver._charts[0].x_axis)
                self._assert_axis_readable(ver._charts[0].y_axis, check_gridlines=True)

                ev = InferenceExcelFormulaEvaluator(wb)
                self.assertEqual(ev.cell('Verification', 'B7'), 'Valid')
                self.assertEqual(ev.cell('Verification', 'B6'), 'PASS')

                row = 10
                while ver[f'A{row}'].value is not None:
                    self.assertEqual(ev.cell('Verification', f'E{row}'), 'Match', f'Row {row}: {ver[f"A{row}"].value}')
                    row += 1

                # Mutating editable input flips Verification!B6 to DIFFERENCES FOUND
                wb[mut_sheet_coord[0]][mut_sheet_coord[1]].value = mut_val
                ev_mut = InferenceExcelFormulaEvaluator(wb)
                self.assertEqual(ev_mut.cell('Verification', 'B6'), 'DIFFERENCES FOUND')

            # Context menu verification
            win = ModernWindow(p)
            try:
                for entry, expect_xlsx in [(e_t1_multi, True), (e_tp, True), (e_2w_int, True)]:
                    texts = [a.text() for a in win.build_output_context_menu(entry).actions()]
                    self.assertIn('Verify in R Workbench…', texts)
                    self.assertEqual('Export Excel Verification…' in texts, expect_xlsx)
            finally:
                p.dirty = False
                p._results_dirty = False
                win.close()
                win.deleteLater()
                _APP.processEvents()


if __name__ == '__main__':
    unittest.main()
