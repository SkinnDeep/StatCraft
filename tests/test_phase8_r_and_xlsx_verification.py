"""Tests for Phase 8: Expanded R Workbench and Excel Verification (Correlation, Fitted Line, Time-Weighted, RSM)."""
from __future__ import annotations

import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("STATCRAFT_TESTING", "1")

import numpy as np
from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.worksheet.formula import ArrayFormula
from PySide6.QtWidgets import QApplication

from statcraft.app import Presenter
from statcraft.model import Column, Worksheet
from statcraft.r_verification import build_script as build_r_script, supports as supports_r, tab_name
from statcraft.xlsx_verification import supports as supports_xlsx, write_verification
from tests.test_inference_r_and_xlsx_verification import InferenceExcelFormulaEvaluator
from tests.test_xlsx_quality_verification import _NA

_APP = QApplication.instance() or QApplication([])


class Phase8ExcelFormulaEvaluator(InferenceExcelFormulaEvaluator):
    """Add CORREL, LINEST, INDEX, SUMPRODUCT, DEVSQ, and ArrayFormula spill support."""

    def __init__(self, wb):
        super().__init__(wb)
        self._array_spills: dict[tuple[str, str], float] = {}
        self._spilled_sheets: set[str] = set()

    def _ensure_sheet_spills(self, sheet_name: str):
        if sheet_name in self._spilled_sheets:
            return
        self._spilled_sheets.add(sheet_name)
        ws = self.wb[sheet_name]
        for row in ws.iter_rows():
            for cell_obj in row:
                raw = cell_obj.value
                if isinstance(raw, ArrayFormula):
                    text = raw.text.strip()
                    if text.upper().startswith("=LINEST(") and text.endswith(")"):
                        inner = text[8:-1]
                        parts = [p.strip() for p in inner.split(",")]
                        mat = self._linest_matrix(sheet_name, parts[0], parts[1], stats_flag=(len(parts) > 3 and parts[3].upper() == "TRUE"))
                        ref_range = raw.ref.split(":")
                        c1_let = "".join(ch for ch in ref_range[0] if ch.isalpha())
                        r1_num = int("".join(ch for ch in ref_range[0] if ch.isdigit()))
                        c1_idx = column_index_from_string(c1_let)
                        for r_off, row_vals in enumerate(mat):
                            for c_off, val in enumerate(row_vals):
                                self._array_spills[(sheet_name, f"{get_column_letter(c1_idx + c_off)}{r1_num + r_off}")] = val

    def _linest_matrix(self, sheet, y_ref: str, x_ref: str, stats_flag: bool = False):
        import re
        from openpyxl.utils import column_index_from_string
        def _rect(ref_str: str):
            m = re.match(r"^(?:([A-Za-z0-9_]+)!)?\$?([A-Z]+)\$?(\d+):\$?([A-Z]+)\$?(\d+)$", ref_str.strip())
            s_name = m.group(1) if m.group(1) else sheet
            c1, r1 = column_index_from_string(m.group(2)), int(m.group(3))
            c2, r2 = column_index_from_string(m.group(4)), int(m.group(5))
            return [[self.cell(s_name, f"{get_column_letter(c)}{r}") for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)]

        y_rows = _rect(y_ref)
        x_rows = _rect(x_ref)
        y = np.asarray([float(row[0]) for row in y_rows], dtype=float)
        X = np.asarray([[float(v) for v in row] for row in x_rows], dtype=float)
        n, p = X.shape
        # Excel LINEST returns slopes in REVERSE input column order, followed by intercept
        X_aug = np.column_stack([X, np.ones(n, dtype=float)])
        beta, _, _, _ = np.linalg.lstsq(X_aug, y, rcond=None)
        slopes_rev = list(reversed(beta[:p].tolist()))
        intercept = float(beta[p])
        row0 = slopes_rev + [intercept]
        if not stats_flag:
            return [row0]
        y_hat = X_aug @ beta
        resid = y - y_hat
        ss_res = float(np.sum(resid ** 2))
        ss_reg = float(np.sum((y_hat - np.mean(y)) ** 2))
        df_res = n - p - 1
        s_err = math.sqrt(ss_res / df_res) if df_res > 0 else 0.0
        r2 = 1.0 - ss_res / float(np.sum((y - np.mean(y)) ** 2))
        f_stat = (ss_reg / p) / (ss_res / df_res) if df_res > 0 and ss_res > 0 else 0.0
        pad = [0.0] * (p - 1)
        return [
            row0,
            [0.0] * (p + 1),
            [r2, s_err] + pad,
            [f_stat, float(df_res)] + pad,
            [ss_reg, ss_res] + pad,
        ]

    def cell(self, sheet_name: str, coord: str):
        self._ensure_sheet_spills(sheet_name)
        key = (sheet_name, coord.replace("$", ""))
        if key in self._array_spills:
            return self._array_spills[key]
        return super().cell(sheet_name, coord)

    def _call_func(self, sheet, name, raw_args):
        if name == "CORREL":
            xs = self._expand_range(sheet, raw_args[0][0])
            ys = self._expand_range(sheet, raw_args[1][0])
            pairs = [
                (float(x), float(y))
                for x, y in zip(xs, ys)
                if self._is_num(x) and self._is_num(y)
            ]
            if len(pairs) < 2:
                return _NA
            xa = np.asarray([p[0] for p in pairs], dtype=float)
            ya = np.asarray([p[1] for p in pairs], dtype=float)
            sx = float(np.std(xa, ddof=1))
            sy = float(np.std(ya, ddof=1))
            if sx <= 0 or sy <= 0:
                return _NA
            return float(np.corrcoef(xa, ya)[0, 1])
        if name == "SUMPRODUCT":
            a = [float(v) if self._is_num(v) else 0.0 for v in self._expand_range(sheet, raw_args[0][0])]
            b = [float(v) if self._is_num(v) else 0.0 for v in self._expand_range(sheet, raw_args[1][0])]
            return float(sum(x * y for x, y in zip(a, b)))
        if name == "SUMSQ":
            vals = [float(v) for arg in raw_args for v in self._expand_range(sheet, arg[0]) if self._is_num(v)]
            return float(sum(x * x for x in vals))
        if name == "DEVSQ":
            vals = [float(v) for v in self._expand_range(sheet, raw_args[0][0]) if self._is_num(v)]
            if not vals:
                return 0.0
            m = sum(vals) / len(vals)
            return float(sum((x - m) ** 2 for x in vals))
        if name == "LINEST":
            y_ref = "".join(str(t) for t in raw_args[0])
            x_ref = "".join(str(t) for t in raw_args[1])
            stats_flag = False
            if len(raw_args) > 3:
                stats_flag = bool(self._eval_tokens(sheet, raw_args[3]))
            return self._linest_matrix(sheet, y_ref, x_ref, stats_flag=stats_flag)
        if name == "INDEX":
            arr = self._eval_tokens(sheet, raw_args[0])
            r_idx = int(self._eval_tokens(sheet, raw_args[1])) - 1
            c_idx = int(self._eval_tokens(sheet, raw_args[2])) - 1
            return float(arr[r_idx][c_idx])
        return super()._call_func(sheet, name, raw_args)


class Phase8VerificationTests(unittest.TestCase):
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

    def test_r_workbench_correlation_fitted_line_and_time_weighted(self):
        p = Presenter()
        p.worksheet.name = "Phase8R"
        p.worksheet.columns = [
            Column("X", "number", [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]),
            Column("Y_Quad", "number", [2.1, 6.3, 12.2, 20.4, 30.1, 42.6, 56.2, 72.5, 90.3, 110.8]),
            Column("Z", "number", [10.0, 11.5, None, 13.0, 15.2, 14.8, 17.1, 18.0, 20.5, 21.0]),
            Column("EWMA_Data", "number", [10.1, 10.4, 9.8, 10.6, 10.2, 9.9, 10.5, 10.8, 11.2, 10.9, 11.4, 11.1]),
        ]

        # 1. Correlation (Pearson & Spearman)
        corr_p = p.correlation([0, 1, 2], method="Pearson", missing="Pairwise")
        self.assertTrue(supports_r(corr_p))
        self.assertEqual(tab_name(corr_p), "Verify_Correlation.R")
        self._run_r(build_r_script(p, corr_p))

        corr_s = p.correlation([0, 1, 2], method="Spearman", missing="Listwise")
        self.assertTrue(supports_r(corr_s))
        self._run_r(build_r_script(p, corr_s))

        # 2. Fitted Line Plot (Linear, Quadratic, Cubic)
        for mtype in ("linear", "quadratic", "cubic"):
            flp = p.fitted_line_plot(1, 0, model_type=mtype, confidence=0.95)
            self.assertTrue(supports_r(flp))
            self.assertEqual(tab_name(flp), "Verify_FittedLine.R")
            self._run_r(build_r_script(p, flp))

        # 3. Time-Weighted Control Charts (EWMA & CUSUM)
        ewma = p.time_weighted_control_chart({
            "chart_type": "EWMA",
            "columns": ["EWMA_Data"],
            "subgroup_spec": 2,
            "weight": 0.25,
            "options": {"estimation_method": "pooled_stdev", "k_sigma": 3.0},
        })
        self.assertTrue(supports_r(ewma))
        self.assertEqual(tab_name(ewma), "Verify_TimeWeighted.R")
        self._run_r(build_r_script(p, ewma))

        cusum = p.time_weighted_control_chart({
            "chart_type": "CUSUM",
            "columns": ["EWMA_Data"],
            "subgroup_spec": 1,
            "target": 10.3,
            "options": {"h": 4.0, "k": 0.5, "use_fir": True, "reset": False},
        })
        self.assertTrue(supports_r(cusum))
        self._run_r(build_r_script(p, cusum))

    def test_excel_verification_fitted_line_correlation_and_rsm(self):
        p = Presenter()
        p.worksheet.name = "Phase8Xlsx"
        p.worksheet.columns = [
            Column("X", "number", [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]),
            Column("Y_Quad", "number", [2.1, 6.3, 12.2, 20.4, 30.1, 42.6, 56.2, 72.5, 90.3, 110.8]),
            Column("Z", "number", [10.0, 11.5, None, 13.0, 15.2, 14.8, 17.1, 18.0, 20.5, 21.0]),
            Column("A", "number", [-1.0, 1.0, -1.0, 1.0, 0.0, 0.0, 0.0, -1.414, 1.414, 0.0]),
            Column("B", "number", [-1.0, -1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.414]),
            Column("RSM_Y", "number", [50.2, 54.8, 52.1, 58.3, 61.5, 62.0, 61.2, 51.4, 56.9, 55.8]),
        ]

        flp = p.fitted_line_plot(1, 0, model_type="quadratic", confidence=0.95)
        corr = p.correlation([0, 1, 2], method="Pearson", missing="Pairwise")
        rsm = p.analyze_response_surface(5, [3, 4])

        for entry in (flp, corr, rsm):
            self.assertTrue(supports_xlsx(entry))
            with tempfile.TemporaryDirectory() as tmp:
                xlsx_path = Path(tmp) / "verify.xlsx"
                write_verification(xlsx_path, p, entry)
                wb = load_workbook(xlsx_path, data_only=False)
                ev = Phase8ExcelFormulaEvaluator(wb)
                self.assertEqual(ev.cell("Verification", "B7"), "Valid")
                self.assertEqual(ev.cell("Verification", "B6"), "PASS")

                # Edit first blue input cell on Inputs sheet -> must detect differences
                wb["Inputs"]["C2"].value = float(wb["Inputs"]["C2"].value) + 25.0
                ev_mut = Phase8ExcelFormulaEvaluator(wb)
                self.assertEqual(ev_mut.cell("Verification", "B6"), "DIFFERENCES FOUND")


if __name__ == "__main__":
    unittest.main()
