"""Tests for R Workbench and Excel verification of Two-Sample t, One-Sample t, Paired t, and One-Way ANOVA."""
from __future__ import annotations

import copy
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('STATCRAFT_TESTING', '1')

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from PySide6.QtWidgets import QApplication
from scipy.stats import beta as beta_dist

from statcraft.app import Presenter
from statcraft.model import Column, Worksheet
from statcraft.modern_app import ModernWindow
from statcraft.r_verification import build_script as build_r_script, supports as supports_r, tab_name
from statcraft.xlsx_verification import supports as supports_xlsx, write_verification
from tests.test_attribute_and_gage_verification import ExtendedExcelFormulaEvaluator
from tests.test_xlsx_quality_verification import _NA

_APP = QApplication.instance() or QApplication([])


class InferenceExcelFormulaEvaluator(ExtendedExcelFormulaEvaluator):
    """Add SUMIF, BETADIST, and BETAINV support for inference verification workbooks."""

    def _call_func(self, sheet, name, raw_args):
        if name == 'SUMIF':
            cond_vals = self._expand_range(sheet, raw_args[0][0])
            crit = self._eval_tokens(sheet, raw_args[1])
            sum_toks = raw_args[2] if len(raw_args) > 2 else raw_args[0]
            sum_vals = self._expand_range(sheet, sum_toks[0])
            total = 0.0
            for cv, sv in zip(cond_vals, sum_vals):
                if self._matches_crit(cv, crit) and self._is_num(sv):
                    total += float(sv)
            return total
        if name == 'BETADIST':
            x = self._eval_tokens(sheet, raw_args[0])
            a = self._eval_tokens(sheet, raw_args[1])
            b = self._eval_tokens(sheet, raw_args[2])
            if x is _NA or a is _NA or b is _NA:
                return _NA
            return float(beta_dist.cdf(float(x), float(a), float(b)))
        if name == 'BETAINV':
            p = self._eval_tokens(sheet, raw_args[0])
            a = self._eval_tokens(sheet, raw_args[1])
            b = self._eval_tokens(sheet, raw_args[2])
            if p is _NA or a is _NA or b is _NA:
                return _NA
            return float(beta_dist.ppf(float(p), float(a), float(b)))
        return super()._call_func(sheet, name, raw_args)


class InferenceVerificationTests(unittest.TestCase):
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

    def test_r_workbench_two_sample_one_sample_paired_and_oneway_anova(self):
        p = Presenter()
        p.worksheet = Worksheet('InferR', [
            Column('M1', 'number', [12.4, 15.1, 13.8, 14.2, 16.0, 13.5, 14.9]),
            Column('M2', 'number', [10.1, 11.4, None, 10.8, 12.2, 9.9, 11.0]),
            Column('StackedY', 'number', [21.0, 23.5, 22.1, 24.0, 18.2, 19.5, 17.8, 20.1, 26.2, 27.1, 25.4, 28.0]),
            Column('Grp', 'text', ['Low', 'Low', 'Low', 'Low', 'Med', 'Med', 'Med', 'Med', 'High', 'High', 'High', 'High']),
            Column('Before', 'number', [100.0, 104.0, 98.0, 110.0, None, 102.0, 107.0]),
            Column('After', 'number', [95.0, 101.0, 96.0, 104.0, 99.0, 98.0, 101.0]),
            Column('TwoGrpY', 'number', [5.1, 6.2, 5.8, 6.4, 8.2, 7.9, 8.7, 9.1]),
            Column('TwoGrpId', 'text', ['A', 'A', 'A', 'A', 'B', 'B', 'B', 'B']),
        ])

        # 1. Two-Sample t: unstacked Welch & stacked Pooled one-sided with non-zero H0
        e_t2_welch = p.two_sample_t({
            'data_format': 1,
            'sample1_col': 0,
            'sample2_col': 1,
            'assume_equal_variances': False,
            'hypothesized_difference': 1.5,
            'confidence_level': 95.0,
            'alternative': 'not_equal',
        })
        e_t2_pooled = p.two_sample_t({
            'data_format': 0,
            'samples_col': 6,
            'sample_ids_col': 7,
            'assume_equal_variances': True,
            'confidence_level': 90.0,
            'alternative': 'less_than',
        })
        e_t2_summ = p.two_sample_t({
            'data_format': 2,
            'summarized': {'n1': 8, 'mean1': 10.0, 'sd1': 2.0, 'n2': 8, 'mean2': 12.0, 'sd2': 2.5},
        })
        self.assertTrue(supports_r(e_t2_welch))
        self.assertTrue(supports_r(e_t2_pooled))
        self.assertFalse(supports_r(e_t2_summ))
        self.assertEqual(tab_name(e_t2_welch), 'Verify_TwoSampleT.R')
        self._run_r(build_r_script(p, e_t2_welch))
        self._run_r(build_r_script(p, e_t2_pooled))

        # 2. One-Sample t: multi-column & single-column without test
        e_t1 = p.one_sample_t({
            'data_format': 0,
            'sample_cols': [0, 1],
            'perform_test': True,
            'hypothesized_mean': 12.0,
            'alternative': 'greater_than',
        })
        e_t1_notest = p.one_sample_t({
            'data_format': 0,
            'sample_cols': [0],
            'perform_test': False,
        })
        e_t1_summ = p.one_sample_t({'data_format': 2, 'summarized': {'n': 10, 'mean': 5.0, 'sd': 1.2}})
        self.assertTrue(supports_r(e_t1))
        self.assertTrue(supports_r(e_t1_notest))
        self.assertFalse(supports_r(e_t1_summ))
        self.assertEqual(tab_name(e_t1), 'Verify_OneSampleT.R')
        self._run_r(build_r_script(p, e_t1))
        self._run_r(build_r_script(p, e_t1_notest))

        # 3. Paired t: with missing pair row & one-sided
        e_tp = p.paired_t({
            'data_format': 1,
            'sample1_col': 4,
            'sample2_col': 5,
            'hypothesized_difference': 2.0,
            'confidence_level': 90.0,
            'alternative': 'greater_than',
        })
        e_tp_summ = p.paired_t({'data_format': 2, 'summarized': {'n': 10, 'mean': 1.5, 'sd': 0.8}})
        self.assertTrue(supports_r(e_tp))
        self.assertFalse(supports_r(e_tp_summ))
        self.assertEqual(tab_name(e_tp), 'Verify_PairedT.R')
        self._run_r(build_r_script(p, e_tp))

        # 4. One-Way ANOVA: stacked equal-variance + Tukey & unstacked Welch
        e_aov_eq = p.oneway_anova(2, 3, options={
            'assume_equal_variances': True,
            'comparisons': {'tukey': True},
        })
        e_aov_w = p.oneway_anova_unstacked([0, 1, 2], options={'assume_equal_variances': False})
        self.assertTrue(supports_r(e_aov_eq))
        self.assertTrue(supports_r(e_aov_w))
        self.assertEqual(tab_name(e_aov_eq), 'Verify_OneWayANOVA.R')
        self._run_r(build_r_script(p, e_aov_eq))
        self._run_r(build_r_script(p, e_aov_w))

        # Tamper detection -> Verification: DIFFERENCES FOUND
        tampered = copy.deepcopy(e_t2_welch)
        tampered['result']['t_statistic'] += 0.25
        self._run_r(build_r_script(p, tampered), expect_pass=False)

        # Stale guard after worksheet edit
        p.worksheet.columns[0].values[0] = 999.0
        p.dirty = True
        with self.assertRaisesRegex(ValueError, 'Rerun'):
            build_r_script(p, e_t2_welch)

    def test_excel_verification_two_sample_t_and_oneway_anova_and_recalc(self):
        p = Presenter()
        p.worksheet = Worksheet('InferXlsx', [
            Column('M1', 'number', [12.4, 15.1, 13.8, 14.2, 16.0, 13.5, 14.9]),
            Column('M2', 'number', [10.1, 11.4, None, 10.8, 12.2, 9.9, 11.0]),
            Column('StackedY', 'number', [21.0, 23.5, 22.1, 24.0, 18.2, 19.5, 17.8, 20.1, 26.2, 27.1, 25.4, 28.0]),
            Column('Grp', 'text', ['Low', 'Low', 'Low', 'Low', 'Med', 'Med', 'Med', 'Med', 'High', 'High', 'High', 'High']),
            Column('TwoGrpY', 'number', [5.1, 6.2, 5.8, 6.4, 8.2, 7.9, 8.7, 9.1]),
            Column('TwoGrpId', 'text', ['A', 'A', 'A', 'A', 'B', 'B', 'B', 'B']),
        ])

        e_welch = p.two_sample_t({
            'data_format': 1,
            'sample1_col': 0,
            'sample2_col': 1,
            'assume_equal_variances': False,
            'hypothesized_difference': 1.0,
            'confidence_level': 95.0,
            'alternative': 'not_equal',
        })
        e_pooled = p.two_sample_t({
            'data_format': 0,
            'samples_col': 4,
            'sample_ids_col': 5,
            'assume_equal_variances': True,
            'confidence_level': 90.0,
            'alternative': 'greater_than',
        })
        e_summ = p.two_sample_t({
            'data_format': 2,
            'summarized': {'n1': 8, 'mean1': 10.0, 'sd1': 2.0, 'n2': 8, 'mean2': 12.0, 'sd2': 2.5},
        })
        e_aov_eq = p.oneway_anova(2, 3, options={'assume_equal_variances': True})
        e_aov_w = p.oneway_anova_unstacked([0, 1, 2], options={'assume_equal_variances': False})

        self.assertTrue(supports_xlsx(e_welch))
        self.assertTrue(supports_xlsx(e_pooled))
        self.assertFalse(supports_xlsx(e_summ))
        self.assertTrue(supports_xlsx(e_aov_eq))
        self.assertTrue(supports_xlsx(e_aov_w))

        with tempfile.TemporaryDirectory() as tmp:
            for idx, (entry, mut_sheet_col, mut_val) in enumerate([
                (e_welch, ('Inputs', 'A2'), 99.0),
                (e_pooled, ('Inputs', 'B2'), 42.0),
                (e_aov_eq, ('Inputs', 'C2'), 95.0),
                (e_aov_w, ('Inputs', 'C2'), 95.0),
            ], 1):
                out_xlsx = Path(tmp) / f'verify_{idx}.xlsx'
                write_verification(out_xlsx, p, entry)
                wb = load_workbook(out_xlsx)
                self.assertEqual(wb.calculation.calcMode, 'auto')
                self.assertTrue(wb.calculation.fullCalcOnLoad)
                ver = wb['Verification']
                self.assertGreaterEqual(len(ver._charts), 1)
                self._assert_axis_readable(ver._charts[0].x_axis)
                self._assert_axis_readable(ver._charts[0].y_axis, check_gridlines=True)

                ev = InferenceExcelFormulaEvaluator(wb)
                self.assertEqual(ev.cell('Verification', 'B7'), 'Valid')
                self.assertEqual(ev.cell('Verification', 'B6'), 'PASS')

                # Check every comparison row matches within tolerance
                row = 10
                while ver[f'A{row}'].value is not None:
                    self.assertEqual(ev.cell('Verification', f'E{row}'), 'Match', f'Row {row}: {ver[f"A{row}"].value}')
                    row += 1

                # Mutate editable input cell -> recalculates to DIFFERENCES FOUND
                wb[mut_sheet_col[0]][mut_sheet_col[1]].value = mut_val
                ev_mut = InferenceExcelFormulaEvaluator(wb)
                self.assertEqual(ev_mut.cell('Verification', 'B6'), 'DIFFERENCES FOUND')

            # .mpx save/reopen preserves R and Excel verification support
            mpx = Path(tmp) / 'infer_verify.mpx'
            p.save(mpx)
            loaded = Presenter()
            loaded.load(mpx)
            saved_welch = next(e for e in loaded.history if e['entry_id'] == e_welch['entry_id'])
            saved_aov = next(e for e in loaded.history if e['entry_id'] == e_aov_eq['entry_id'])
            self.assertTrue(supports_r(saved_welch))
            self.assertTrue(supports_xlsx(saved_welch))
            self.assertTrue(supports_r(saved_aov))
            self.assertTrue(supports_xlsx(saved_aov))

    def test_context_menu_exposes_verification_actions(self):
        p = Presenter()
        p.worksheet = Worksheet('InferMenu', [
            Column('X1', 'number', [10.0, 11.0, 12.0, 13.0, 14.0]),
            Column('X2', 'number', [15.0, 16.0, 17.0, 18.0, 19.0]),
            Column('Y', 'number', [4.0, 5.0, 6.0, 10.0, 11.0, 12.0]),
            Column('G', 'text', ['A', 'A', 'A', 'B', 'B', 'B']),
        ])
        e_t1 = p.one_sample_t({'data_format': 0, 'sample_cols': [0]})
        e_t1_summ = p.one_sample_t({'data_format': 2, 'summarized': {'n': 10, 'mean': 5.0, 'sd': 1.2}})
        e_t2 = p.two_sample_t({'data_format': 1, 'sample1_col': 0, 'sample2_col': 1})
        e_tp = p.paired_t({'data_format': 1, 'sample1_col': 0, 'sample2_col': 1})
        e_aov = p.oneway_anova(2, 3)

        win = ModernWindow(p)
        try:
            for entry, expect_r, expect_xlsx in [
                (e_t1, True, True),
                (e_t1_summ, False, False),
                (e_t2, True, True),
                (e_tp, True, True),
                (e_aov, True, True),
            ]:
                self.assertEqual(supports_r(entry), expect_r)
                self.assertEqual(supports_xlsx(entry), expect_xlsx)
                texts = [a.text() for a in win.build_output_context_menu(entry).actions()]
                self.assertIn('Verify in R Workbench…', texts)
                if expect_xlsx:
                    self.assertIn('Export Excel Verification…', texts)
                else:
                    self.assertNotIn('Export Excel Verification…', texts)
        finally:
            p.dirty = False
            p._results_dirty = False
            win.close()
            win.deleteLater()
            _APP.processEvents()


if __name__ == '__main__':
    unittest.main()
