"""Traceability, Sensitivity Analysis, and Batch Workflow Replay for Crossed Gage R&R."""
from __future__ import annotations

import copy
import math
import statistics
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .dialog_theme import AutoErrorLabel, clamp_dialog_to_screen, dialog_stylesheet, is_dark_active
from .imr_trace import format_trace_fields
from .quality_sensitivity import _run_on_source_worksheet as _with_source_worksheet


def _finite(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _vc_map(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row.get('key', ''): row for row in (result.get('variance_components') or [])}


def _aiag_status(pct_sv: float | None) -> str:
    if pct_sv is None:
        return '*'
    if pct_sv < 10.0:
        return 'Acceptable (<10%)'
    if pct_sv <= 30.0:
        return 'Marginal (10-30%)'
    return 'Unacceptable (>30%)'


# ---------------------------------------------------------------------------
# Traceable Gage R&R Results (Workflow 4)
# ---------------------------------------------------------------------------

def build_gage_rr_trace(
    worksheet,
    parameters: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    """Capture immutable cell-by-cell replicate and row provenance for Crossed Gage R&R."""
    parts = [str(p) for p in (result.get('parts') or [])]
    operators = [str(o) for o in (result.get('operators') or [])]
    opts = dict(result.get('options') or result.get('settings') or {})
    excl_ops = {str(v).strip() for v in (opts.get('exclude_operators') or [])}
    excl_parts = {str(v).strip() for v in (opts.get('exclude_parts') or [])}

    grouped: dict[tuple[str, str], list[tuple[int, float]]] = {}
    used_rows: set[int] = set()
    for item in (result.get('plot_data') or {}).get('rows') or []:
        r1 = int(item['row']) + 1
        used_rows.add(r1)
        key = (str(item['part']), str(item['operator']))
        val = _finite(item['value'])
        if val is not None:
            grouped.setdefault(key, []).append((r1, val))

    cells: list[dict[str, Any]] = []
    for p_lbl in parts:
        for o_lbl in operators:
            pairs = grouped.get((p_lbl, o_lbl), [])
            rows_1 = [r1 for r1, _ in pairs]
            vals = [v for _, v in pairs]
            mean_v = _finite(statistics.fmean(vals)) if vals else None
            rng_v = _finite(max(vals) - min(vals)) if vals else None
            sd_v = _finite(statistics.stdev(vals)) if len(vals) >= 2 else 0.0
            cells.append({
                'id': f'{p_lbl} × {o_lbl}',
                'part': p_lbl,
                'operator': o_lbl,
                'rows': rows_1,
                'values': vals,
                'mean': mean_v,
                'range': rng_v,
                'stdev': sd_v,
            })

    p_col_idx = parameters.get('part_index')
    o_col_idx = parameters.get('operator_index')
    n_ws_rows = getattr(worksheet, 'row_count', 0)
    omitted_rows: list[dict[str, Any]] = []
    for r1 in range(1, n_ws_rows + 1):
        if r1 in used_rows:
            continue
        r0 = r1 - 1
        p_raw = worksheet.columns[p_col_idx].values[r0] if (isinstance(p_col_idx, int) and 0 <= p_col_idx < len(worksheet.columns) and r0 < len(worksheet.columns[p_col_idx].values)) else None
        o_raw = worksheet.columns[o_col_idx].values[r0] if (isinstance(o_col_idx, int) and 0 <= o_col_idx < len(worksheet.columns) and r0 < len(worksheet.columns[o_col_idx].values)) else None
        if (o_raw is not None and str(o_raw).strip() in excl_ops) or (p_raw is not None and str(p_raw).strip() in excl_parts):
            reason = 'Excluded by sensitivity'
        else:
            reason = 'Missing measurement, part, or operator'
        omitted_rows.append({'row': r1, 'reason': reason})

    vcs = _vc_map(result)
    grr = vcs.get('total_grr', {})
    return {
        'worksheet_name': getattr(worksheet, 'name', 'Worksheet'),
        'columns': {
            'measurement': result.get('measurement', ''),
            'part': result.get('part', ''),
            'operator': result.get('operator', ''),
        },
        'parts': parts,
        'operators': operators,
        'repeats': int(result.get('repeats', 0)),
        'cells': cells,
        'omitted_rows': omitted_rows,
        'options': {
            'study_multiplier': opts.get('study_multiplier', 6.0),
            'tolerance': opts.get('tolerance'),
            'process_stdev': opts.get('process_stdev'),
            'remove_interaction': bool(opts.get('remove_interaction', True)),
            'interaction_alpha': opts.get('interaction_alpha', 0.05),
            'exclude_operators': sorted(excl_ops),
            'exclude_parts': sorted(excl_parts),
        },
        'summary': {
            'n_analyzed': int(result.get('n', len(used_rows))),
            'n_omitted': len(omitted_rows),
            'pct_grr_sv': _finite(grr.get('percent_study_variation')),
            'pct_grr_contrib': _finite(grr.get('percent_contribution')),
            'pct_grr_tol': _finite(grr.get('percent_tolerance')),
            'ndc': result.get('ndc'),
            'interaction_pooled': bool((result.get('interaction') or {}).get('pooled', False)),
        },
    }


def cell_trace(entry: dict[str, Any], key: int | str) -> dict[str, Any]:
    """Resolve a Part × Operator cell or omitted row against a Gage R&R saved trace."""
    trace = (entry.get('result') or {}).get('gage_rr_trace')
    if not isinstance(trace, dict):
        raise ValueError('This result does not contain a saved Gage R&R trace.')

    cells = trace.get('cells') or []
    omitted = trace.get('omitted_rows') or []
    if isinstance(key, int) and not isinstance(key, bool):
        om = next((o for o in omitted if o.get('row') == key), None)
        if om is not None:
            return {'trace': trace, 'omitted': True, 'record': om}
    match = next((c for c in cells if c.get('id') == key), None)
    if match is None:
        raise ValueError(f'Gage R&R trace target {key!r} was not found.')
    return {'trace': trace, 'omitted': False, 'record': match}


def format_gage_rr_trace_summary(trace: dict[str, Any], resolved: dict[str, Any]) -> str:
    rec = resolved['record']
    cols = trace.get('columns') or {}
    lines = [
        f"Saved inputs from {trace.get('worksheet_name', 'worksheet')} · Measurement: {cols.get('measurement', '')}",
        f"Part: {cols.get('part', '')} ({len(trace.get('parts') or [])}) · Operator: {cols.get('operator', '')} ({len(trace.get('operators') or [])}) · Repeats: {trace.get('repeats', '')}",
        '',
    ]
    if resolved['omitted']:
        lines.extend([
            f"Worksheet row {rec['row']}: Omitted from Gage R&R study",
            f"Reason: {rec.get('reason', 'Missing data')}",
        ])
    else:
        lines.append(f"Cell: {rec.get('id', '')}")
        lines.append(f"Cell Mean:  {rec['mean']:.6g}" if rec.get('mean') is not None else 'Cell Mean:  *')
        lines.append(f"Cell Range: {rec['range']:.6g}" if rec.get('range') is not None else 'Cell Range: *')
        lines.append(f"Cell StDev: {rec['stdev']:.6g}" if rec.get('stdev') is not None else 'Cell StDev: *')
        lines.append('Replicates:')
        for r1, val in zip(rec.get('rows') or [], rec.get('values') or []):
            lines.append(f'  Row {r1}: {val:.6g}')

    lines.extend([
        '',
        'Omitted Rows',
        *(
            [f"  Row {om['row']}: {om['reason']}" for om in (trace.get('omitted_rows') or [])]
            or ['  None']
        ),
        '',
        'Study Summary',
        *format_trace_fields(trace.get('summary') or {}),
        '',
        'Saved Study Options',
        *format_trace_fields(trace.get('options') or {}),
    ])
    return '\n'.join(lines)


class GageRRTraceDialog(QDialog):
    """Inspect cell-by-cell replicates, omitted rows, and saved options for Crossed Gage R&R."""

    def __init__(self, parent, entry: dict[str, Any], stale: Any = False):
        super().__init__(parent)
        self.entry = entry
        self.setWindowTitle('Trace Gage R&R Result')
        self.setStyleSheet(dialog_stylesheet(is_dark_active(parent)))

        self.trace = (entry.get('result') or {}).get('gage_rr_trace')
        if not isinstance(self.trace, dict):
            raise ValueError('This result does not contain a saved Gage R&R trace.')

        layout = QVBoxLayout(self)
        hdr = QLabel(f"Saved inputs from {self.trace.get('worksheet_name', 'worksheet')}  ·  {entry.get('title', '')}")
        hdr.setWordWrap(True)
        layout.addWidget(hdr)

        if stale is True:
            stale_lbl = QLabel(
                'Note: The current worksheet has changed since this Gage R&R study ran. Showing original saved inputs.'
            )
            stale_lbl.setObjectName('secondary')
            stale_lbl.setWordWrap(True)
            layout.addWidget(stale_lbl)

        bar = QHBoxLayout()
        bar.addWidget(QLabel('Part × Operator Cell:'))
        self.cell_combo = QComboBox(self)
        for c in self.trace.get('cells') or []:
            m_txt = f"{c['mean']:.4g}" if c.get('mean') is not None else '*'
            self.cell_combo.addItem(f"{c['id']} — Mean={m_txt} (n={len(c.get('values') or [])})", c['id'])
        for om in self.trace.get('omitted_rows') or []:
            self.cell_combo.addItem(f"Row {om['row']} (Omitted — {om['reason']})", om['row'])
        bar.addWidget(self.cell_combo, 1)

        self.copy_btn = QPushButton('Copy Summary', self)
        self.copy_btn.setAutoDefault(False)
        self.copy_btn.clicked.connect(self._copy_summary)
        bar.addWidget(self.copy_btn)
        layout.addLayout(bar)

        self.metrics_label = QLabel('')
        self.metrics_label.setWordWrap(True)
        layout.addWidget(self.metrics_label)

        self.rep_table = QTableWidget(0, 2, self)
        self.rep_table.setHorizontalHeaderLabels(['Worksheet Row', 'Measurement'])
        self.rep_table.verticalHeader().setVisible(False)
        self.rep_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.rep_table.setMaximumHeight(150)
        layout.addWidget(self.rep_table)

        self.details = QPlainTextEdit(self)
        self.details.setReadOnly(True)
        layout.addWidget(self.details, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.cell_combo.currentIndexChanged.connect(self.refresh)
        self.refresh()
        clamp_dialog_to_screen(self, 660, 520, min_w=500, min_h=380)

    def refresh(self) -> None:
        if self.cell_combo.count() == 0:
            return
        resolved = cell_trace(self.entry, self.cell_combo.currentData())
        rec = resolved['record']
        if resolved['omitted']:
            self.metrics_label.setText(f"Row {rec['row']}: Omitted ({rec.get('reason', 'Missing')})")
            self.rep_table.setRowCount(0)
        else:
            self.metrics_label.setText(
                f"Mean = {rec['mean']:.6g}   ·   Range = {rec['range']:.6g}   ·   StDev = {rec['stdev']:.6g}"
            )
            pairs = list(zip(rec.get('rows') or [], rec.get('values') or []))
            self.rep_table.setRowCount(len(pairs))
            for idx, (r1, val) in enumerate(pairs):
                for c_idx, txt in enumerate((f'Row {r1}', f'{val:.6g}')):
                    it = QTableWidgetItem(txt)
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.rep_table.setItem(idx, c_idx, it)
        self.details.setPlainText(format_gage_rr_trace_summary(self.trace, resolved))

    def _copy_summary(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self.details.toPlainText())


# ---------------------------------------------------------------------------
# Gage R&R Sensitivity Analysis (Workflow 3)
# ---------------------------------------------------------------------------

def _build_gage_rr_conclusions(base_res: dict[str, Any], scen_res: dict[str, Any]) -> list[dict[str, str]]:
    b_map = _vc_map(base_res)
    s_map = _vc_map(scen_res)
    b_sv = _finite((b_map.get('total_grr') or {}).get('percent_study_variation'))
    s_sv = _finite((s_map.get('total_grr') or {}).get('percent_study_variation'))
    b_stat = _aiag_status(b_sv)
    s_stat = _aiag_status(s_sv)

    b_ndc = base_res.get('ndc')
    s_ndc = scen_res.get('ndc')
    b_pool = 'Yes' if (base_res.get('interaction') or {}).get('pooled') else 'No'
    s_pool = 'Yes' if (scen_res.get('interaction') or {}).get('pooled') else 'No'

    conclusions = [
        {
            'criterion': '%StudyVar (Total GRR)',
            'baseline': f'{b_sv:.2f}%' if b_sv is not None else '*',
            'scenario': f'{s_sv:.2f}%' if s_sv is not None else '*',
            'status': 'Held' if (b_sv is not None and s_sv is not None and abs(b_sv - s_sv) < 2.0) else ('Held' if b_sv == s_sv else 'Changed'),
        },
        {
            'criterion': 'AIAG %StudyVar Status',
            'baseline': b_stat,
            'scenario': s_stat,
            'status': 'Held' if b_stat == s_stat else 'Changed',
        },
        {
            'criterion': 'Number of Distinct Categories (NDC)',
            'baseline': str(b_ndc) if b_ndc is not None else '*',
            'scenario': str(s_ndc) if s_ndc is not None else '*',
            'status': 'Held' if b_ndc == s_ndc else 'Changed',
        },
        {
            'criterion': 'Interaction Pooled',
            'baseline': b_pool,
            'scenario': s_pool,
            'status': 'Held' if b_pool == s_pool else 'Changed',
        },
    ]
    b_tol = _finite((b_map.get('total_grr') or {}).get('percent_tolerance'))
    s_tol = _finite((s_map.get('total_grr') or {}).get('percent_tolerance'))
    if b_tol is not None or s_tol is not None:
        conclusions.append({
            'criterion': '%Tolerance (Total GRR)',
            'baseline': f'{b_tol:.2f}%' if b_tol is not None else '*',
            'scenario': f'{s_tol:.2f}%' if s_tol is not None else '*',
            'status': 'Held' if (b_tol is not None and s_tol is not None and abs(b_tol - s_tol) < 2.0) else 'Changed',
        })
    return conclusions


def run_gage_rr_sensitivity(
    presenter,
    baseline_entry: dict[str, Any],
    mode: str,
    drop_operator: str | None = None,
    drop_part: str | None = None,
    options_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run a Gage R&R sensitivity branch (drop operator, drop part, or options branch)."""
    if not isinstance(baseline_entry, dict) or baseline_entry.get('recipe', {}).get('action') != 'gage_rr':
        raise ValueError('Select a saved Crossed Gage R&R result.')
    if presenter.result_stale(baseline_entry) is not False:
        raise ValueError('Rerun the Gage R&R study on its source worksheet before branching.')

    params = copy.deepcopy(baseline_entry['recipe']['parameters'])
    base_res = baseline_entry['result']
    opts = copy.deepcopy(params.get('options') or {})

    if mode == 'drop_operator':
        ops = [str(o) for o in (base_res.get('operators') or [])]
        if len(ops) < 3:
            raise ValueError('Dropping an operator requires at least 3 operators in the baseline study.')
        if not drop_operator or str(drop_operator).strip() not in ops:
            raise ValueError('Choose a valid operator from the baseline study to drop.')
        excl = sorted({*(str(x) for x in (opts.get('exclude_operators') or [])), str(drop_operator).strip()})
        opts['exclude_operators'] = excl
        desc = f'Drop Operator: {drop_operator}'
    elif mode == 'drop_part':
        parts = [str(p) for p in (base_res.get('parts') or [])]
        if len(parts) < 3:
            raise ValueError('Dropping a part requires at least 3 parts in the baseline study.')
        if not drop_part or str(drop_part).strip() not in parts:
            raise ValueError('Choose a valid part from the baseline study to drop.')
        excl = sorted({*(str(x) for x in (opts.get('exclude_parts') or [])), str(drop_part).strip()})
        opts['exclude_parts'] = excl
        desc = f'Drop Part: {drop_part}'
    elif mode == 'options_branch':
        ov = dict(options_overrides or {})
        if not ov:
            raise ValueError('Specify at least one study option change.')
        opts.update(ov)
        desc = 'Options branch (' + ', '.join(f'{k}={v}' for k, v in ov.items()) + ')'
    else:
        raise ValueError(f'Unsupported Gage R&R sensitivity mode {mode!r}.')

    source = presenter.result_worksheet(baseline_entry)
    new_entry = _with_source_worksheet(
        presenter,
        source,
        lambda: presenter.gage_rr(
            params['measurement_index'],
            params['part_index'],
            params['operator_index'],
            options=opts,
        ),
    )
    new_entry['result']['sensitivity'] = {
        'kind': 'gage_rr_sensitivity',
        'mode': mode,
        'baseline_entry_id': baseline_entry.get('entry_id'),
        'baseline_title': baseline_entry.get('title', 'Gage R&R'),
        'scenario_description': desc,
        'conclusions': _build_gage_rr_conclusions(base_res, new_entry['result']),
    }
    presenter._results_dirty = True
    return new_entry


class GageRRSensitivityDialog(QDialog):
    """Configure a Gage R&R sensitivity branch (drop operator, drop part, or options)."""

    def __init__(self, window, baseline_entry: dict[str, Any]):
        super().__init__(window)
        self.window = window
        self.baseline = baseline_entry
        self.entry = None
        self.setWindowTitle('Gage R&R Sensitivity Analysis')
        self.setStyleSheet(dialog_stylesheet(is_dark_active(window)))

        res = baseline_entry['result']
        opts = dict(res.get('options') or {})
        vcs = _vc_map(res)
        sv = _finite((vcs.get('total_grr') or {}).get('percent_study_variation'))
        sv_txt = f'{sv:.2f}%' if sv is not None else '*'

        layout = QVBoxLayout(self)
        hdr = QLabel(f"Baseline: {baseline_entry.get('title', '')}  ·  %GRR(SV)={sv_txt}  ·  NDC={res.get('ndc', '*')}")
        hdr.setWordWrap(True)
        layout.addWidget(hdr)

        form = QFormLayout()
        self.mode_combo = QComboBox(self)
        self.mode_combo.addItem('Study / ANOVA Options Branch', 'options_branch')
        if len(res.get('operators') or []) >= 3:
            self.mode_combo.addItem('Drop Operator', 'drop_operator')
        if len(res.get('parts') or []) >= 3:
            self.mode_combo.addItem('Drop Part', 'drop_part')
        form.addRow('Sensitivity Branch:', self.mode_combo)
        layout.addLayout(form)

        self.stack = QStackedWidget(self)

        # Options page
        opt_page = QWidget(self.stack)
        opt_form = QFormLayout(opt_page)
        self.chk_remove_int = QCheckBox('Pool interaction when p >= alpha', opt_page)
        self.chk_remove_int.setChecked(bool(opts.get('remove_interaction', True)))
        opt_form.addRow(self.chk_remove_int)

        self.alpha_spin = QDoubleSpinBox(opt_page)
        self.alpha_spin.setRange(0.01, 0.99)
        self.alpha_spin.setDecimals(2)
        self.alpha_spin.setSingleStep(0.05)
        self.alpha_spin.setValue(float(opts.get('interaction_alpha', 0.05)))
        opt_form.addRow('Interaction Alpha:', self.alpha_spin)

        self.mult_edit = QLineEdit(str(opts.get('study_multiplier', 6.0)), opt_page)
        opt_form.addRow('Study Multiplier:', self.mult_edit)

        self.tol_edit = QLineEdit('' if opts.get('tolerance') is None else str(opts['tolerance']), opt_page)
        self.tol_edit.setPlaceholderText('Optional tolerance (USL - LSL)')
        opt_form.addRow('Tolerance:', self.tol_edit)
        self.stack.addWidget(opt_page)

        self._page_map: dict[str, int] = {'options_branch': 0}

        if len(res.get('operators') or []) >= 3:
            op_page = QWidget(self.stack)
            op_form = QFormLayout(op_page)
            self.op_combo = QComboBox(op_page)
            for op in res['operators']:
                self.op_combo.addItem(str(op), str(op))
            op_form.addRow('Exclude Operator:', self.op_combo)
            self._page_map['drop_operator'] = self.stack.addWidget(op_page)
        else:
            self.op_combo = None

        if len(res.get('parts') or []) >= 3:
            pt_page = QWidget(self.stack)
            pt_form = QFormLayout(pt_page)
            self.part_combo = QComboBox(pt_page)
            for pt in res['parts']:
                self.part_combo.addItem(str(pt), str(pt))
            pt_form.addRow('Exclude Part:', self.part_combo)
            self._page_map['drop_part'] = self.stack.addWidget(pt_page)
        else:
            self.part_combo = None

        layout.addWidget(self.stack)
        self.mode_combo.currentIndexChanged.connect(
            lambda: self.stack.setCurrentIndex(self._page_map[self.mode_combo.currentData()])
        )

        self.error = AutoErrorLabel(self)
        layout.addWidget(self.error)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        clamp_dialog_to_screen(self, 520, 360, min_w=420, min_h=280)

    def validate(self) -> None:
        try:
            mode = self.mode_combo.currentData()
            if mode == 'drop_operator':
                entry = self.window.presenter.gage_rr_sensitivity(
                    self.baseline, 'drop_operator', drop_operator=self.op_combo.currentData(),
                )
            elif mode == 'drop_part':
                entry = self.window.presenter.gage_rr_sensitivity(
                    self.baseline, 'drop_part', drop_part=self.part_combo.currentData(),
                )
            else:
                mult = float(self.mult_edit.text().strip())
                tol_txt = self.tol_edit.text().strip()
                tol = float(tol_txt) if tol_txt else None
                entry = self.window.presenter.gage_rr_sensitivity(
                    self.baseline,
                    'options_branch',
                    options_overrides={
                        'remove_interaction': self.chk_remove_int.isChecked(),
                        'interaction_alpha': float(self.alpha_spin.value()),
                        'study_multiplier': mult,
                        'tolerance': tol,
                    },
                )
            self.entry = entry
            self.window.refresh()
            self.window.show_result(entry, target_tab='Report')
        except (ValueError, TypeError, ArithmeticError) as exc:
            self.error.setText(str(exc))
            return
        self.accept()


# ---------------------------------------------------------------------------
# Batch Workflow Replay for Gage R&R (Workflow 6)
# ---------------------------------------------------------------------------

def _gage_summary(source, entry: dict[str, Any]) -> dict[str, Any]:
    res = entry['result']
    vcs = _vc_map(res)
    grr = vcs.get('total_grr', {})
    rep = vcs.get('repeatability', {})
    repro = vcs.get('reproducibility', {})
    return {
        'worksheet': source.name,
        'measurement': res.get('measurement', ''),
        'part': res.get('part', ''),
        'operator': res.get('operator', ''),
        'n': int(res.get('n', 0)),
        'pct_grr_sv': _finite(grr.get('percent_study_variation')),
        'pct_grr_contrib': _finite(grr.get('percent_contribution')),
        'pct_grr_tol': _finite(grr.get('percent_tolerance')),
        'pct_repeat_sv': _finite(rep.get('percent_study_variation')),
        'pct_repro_sv': _finite(repro.get('percent_study_variation')),
        'ndc': res.get('ndc'),
    }


def approve(
    presenter,
    entry: dict[str, Any],
    max_pct_grr: float | None = 30.0,
    min_ndc: int | None = 5,
    max_pct_tolerance: float | None = None,
) -> dict[str, Any]:
    """Approve a fresh Crossed Gage R&R baseline for recalibration batch replay."""
    if not isinstance(entry, dict) or entry.get('recipe', {}).get('action') != 'gage_rr':
        raise ValueError('Select a saved Crossed Gage R&R result.')
    if presenter.result_stale(entry) is not False:
        raise ValueError('Rerun the Gage R&R study before approving it as a replay baseline.')

    req_grr = _finite(max_pct_grr)
    if max_pct_grr is not None and (req_grr is None or req_grr <= 0 or req_grr > 100):
        raise ValueError('Maximum %StudyVar (GRR) must lie in (0, 100].')
    req_ndc = None
    if min_ndc is not None:
        if isinstance(min_ndc, bool) or not isinstance(min_ndc, int) or min_ndc < 1:
            raise ValueError('Minimum NDC must be a positive integer.')
        req_ndc = int(min_ndc)
    req_tol = _finite(max_pct_tolerance)
    if max_pct_tolerance is not None and (req_tol is None or req_tol <= 0 or req_tol > 100):
        raise ValueError('Maximum %Tolerance must lie in (0, 100].')
    if req_grr is None and req_ndc is None and req_tol is None:
        raise ValueError('Enable at least one Gage R&R acceptance criterion.')

    source = presenter.result_worksheet(entry)
    params = entry['recipe']['parameters']
    res = entry['result']
    comparison = res.get('workflow_comparison')
    previous = res.get('workflow_replay')
    if comparison and previous:
        comparison.setdefault('baseline', copy.deepcopy(previous['baseline']))
        comparison.setdefault('criteria', copy.deepcopy(previous['criteria']))

    m_col = source.columns[params['measurement_index']]
    p_col = source.columns[params['part_index']]
    o_col = source.columns[params['operator_index']]
    template = {
        'kind': 'gage_rr_replay',
        'options': copy.deepcopy(params.get('options') or {}),
        'roles': {
            'measurement': m_col.name,
            'part': p_col.name,
            'operator': o_col.name,
        },
        'baseline': _gage_summary(source, entry),
        'criteria': {
            'max_pct_grr': req_grr,
            'min_ndc': req_ndc,
            'max_pct_tolerance': req_tol,
        },
    }
    res['workflow_replay'] = template
    presenter._results_dirty = True
    return template


def preview(
    worksheet,
    template: dict[str, Any],
    measurement_index: int | None = None,
    part_index: int | None = None,
    operator_index: int | None = None,
) -> dict[str, Any]:
    """Validate mapped Measurement, Part, and Operator columns for Gage R&R replay."""
    sheet = worksheet.worksheet if hasattr(worksheet, 'worksheet') else worksheet
    roles = template.get('roles') or {}

    def _pick(given, target_name, used, req_num=False):
        if given is not None:
            return given
        for idx, col in enumerate(sheet.columns):
            if idx in used or (req_num and col.kind != 'number'):
                continue
            if col.name.strip().casefold() == str(target_name).strip().casefold():
                return idx
        for idx, col in enumerate(sheet.columns):
            if idx in used or (req_num and col.kind != 'number'):
                continue
            return idx
        return None

    used: set[int] = set()
    m_idx = _pick(measurement_index, roles.get('measurement', ''), used, req_num=True)
    if m_idx is not None:
        used.add(m_idx)
    p_idx = _pick(part_index, roles.get('part', ''), used, req_num=False)
    if p_idx is not None:
        used.add(p_idx)
    o_idx = _pick(operator_index, roles.get('operator', ''), used, req_num=False)

    indices = [m_idx, p_idx, o_idx]
    if any(type(i) is not int or not 0 <= i < len(sheet.columns) for i in indices) or len(set(indices)) != 3:
        raise ValueError('Choose three distinct columns for Measurement, Part, and Operator.')

    m_col, p_col, o_col = [sheet.columns[i] for i in indices]
    if m_col.kind != 'number' or p_col.kind not in ('number', 'text') or o_col.kind not in ('number', 'text'):
        raise ValueError('Measurement must be numeric; Part and Operator must be numeric or text.')

    from .gage_rr import analyze
    probe = analyze(sheet, m_idx, p_idx, o_idx, options=template.get('options'))
    mapping_text = (
        f"{roles.get('measurement', 'Meas')} → C{m_idx + 1} {m_col.name}, "
        f"{roles.get('part', 'Part')} → C{p_idx + 1} {p_col.name}, "
        f"{roles.get('operator', 'Op')} → C{o_idx + 1} {o_col.name}"
    )
    return {
        'ready': True,
        'measurement_index': m_idx,
        'part_index': p_idx,
        'operator_index': o_idx,
        'mapping_text': mapping_text,
        'preview_text': (
            f"Recalibration sheet: {sheet.name}\n"
            f"Balanced design: {len(probe['parts'])} parts × {len(probe['operators'])} operators × {probe['repeats']} repeats (N={probe['n']})\n"
            f"Mapping: {mapping_text}"
        ),
    }


def replay(
    presenter,
    baseline_entry_or_template: dict[str, Any],
    measurement_index: int | None = None,
    part_index: int | None = None,
    operator_index: int | None = None,
) -> dict[str, Any]:
    """Replay an approved Crossed Gage R&R template onto the active worksheet."""
    template = (
        baseline_entry_or_template['result']['workflow_replay']
        if 'result' in baseline_entry_or_template and 'workflow_replay' in baseline_entry_or_template['result']
        else baseline_entry_or_template
    )
    if not isinstance(template, dict) or template.get('kind') != 'gage_rr_replay':
        raise ValueError('Approve a Crossed Gage R&R baseline before replaying on a new worksheet.')

    info = preview(presenter.worksheet, template, measurement_index, part_index, operator_index)
    new_entry = presenter.gage_rr(
        info['measurement_index'],
        info['part_index'],
        info['operator_index'],
        options=template.get('options'),
    )
    current = _gage_summary(presenter.worksheet, new_entry)
    baseline = template['baseline']
    crit = template['criteria']

    checks: list[dict[str, Any]] = []
    if crit.get('max_pct_grr') is not None:
        v = current.get('pct_grr_sv')
        ok = (v is not None and v <= crit['max_pct_grr'])
        checks.append({'criterion': f"%GRR(SV) <= {crit['max_pct_grr']:.1f}%", 'status': 'PASS' if ok else 'REVIEW'})
    if crit.get('min_ndc') is not None:
        v = current.get('ndc')
        ok = (v is not None and v >= crit['min_ndc'])
        checks.append({'criterion': f"NDC >= {crit['min_ndc']}", 'status': 'PASS' if ok else 'REVIEW'})
    if crit.get('max_pct_tolerance') is not None:
        v = current.get('pct_grr_tol')
        ok = (v is not None and v <= crit['max_pct_tolerance'])
        checks.append({'criterion': f"%GRR(Tol) <= {crit['max_pct_tolerance']:.1f}%", 'status': 'PASS' if ok else 'REVIEW'})

    accepted = all(c['status'] == 'PASS' for c in checks)
    new_entry['result']['workflow_comparison'] = {
        'kind': 'gage_rr_replay',
        'mapping': info['mapping_text'],
        'baseline': copy.deepcopy(baseline),
        'replay': current,
        'criteria': copy.deepcopy(crit),
        'checks': checks,
        'accepted': accepted,
        'status': 'PASS' if accepted else 'REVIEW',
    }
    new_entry['result']['workflow_replay'] = copy.deepcopy(template)
    presenter._results_dirty = True
    return new_entry


def comparison_text(result: dict[str, Any]) -> str:
    """Format concise Gage R&R replay comparison block for Report tabs and text export."""
    comp = result.get('workflow_comparison')
    if not isinstance(comp, dict) or comp.get('kind') != 'gage_rr_replay':
        return ''
    base = comp['baseline']
    rep = comp['replay']

    def _fmt(val, suffix=''):
        f = _finite(val)
        return '*' if f is None else f'{f:.2f}{suffix}'

    lines = [
        'Workflow Replay Comparison (Crossed Gage R&R)',
        f"Mapping: {comp.get('mapping', '')}",
        f"Baseline: {base.get('worksheet', '')} (N={base.get('n')})  ->  Recalibration: {rep.get('worksheet', '')} (N={rep.get('n')})",
        f"  %GRR (StudyVar): {_fmt(base.get('pct_grr_sv'), '%')} -> {_fmt(rep.get('pct_grr_sv'), '%')}",
        f"  %Contribution:   {_fmt(base.get('pct_grr_contrib'), '%')} -> {_fmt(rep.get('pct_grr_contrib'), '%')}",
        f"  NDC:             {base.get('ndc', '*')} -> {rep.get('ndc', '*')}",
        'Acceptance Checks:',
        *[f"  - {c['criterion']}: {c['status']}" for c in (comp.get('checks') or [])],
        f"Acceptance: {comp.get('status', 'REVIEW')}",
    ]
    return '\n'.join(lines)


class ApproveGageRRReplayDialog(QDialog):
    """Configure Gage R&R acceptance criteria before approving a replay baseline."""

    def __init__(self, parent, entry: dict[str, Any] | None = None):
        super().__init__(parent)
        self.setWindowTitle('Approve Gage R&R Replay Baseline')
        self.setStyleSheet(dialog_stylesheet(is_dark_active(parent)))

        has_tol = False
        if entry is not None:
            has_tol = (entry.get('result', {}).get('options') or {}).get('tolerance') is not None

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.use_grr = QCheckBox('Require Max %GRR (StudyVar)', self)
        self.use_grr.setChecked(True)
        self.max_grr = QDoubleSpinBox(self)
        self.max_grr.setRange(0.1, 100.0)
        self.max_grr.setDecimals(1)
        self.max_grr.setValue(30.0)
        form.addRow(self.use_grr, self.max_grr)

        self.use_ndc = QCheckBox('Require Minimum NDC', self)
        self.use_ndc.setChecked(True)
        self.min_ndc = QSpinBox(self)
        self.min_ndc.setRange(1, 100)
        self.min_ndc.setValue(5)
        form.addRow(self.use_ndc, self.min_ndc)

        self.use_tol = QCheckBox('Require Max %GRR (Tolerance)', self)
        self.use_tol.setChecked(False)
        self.max_tol = QDoubleSpinBox(self)
        self.max_tol.setRange(0.1, 100.0)
        self.max_tol.setDecimals(1)
        self.max_tol.setValue(30.0)
        self.max_tol.setEnabled(False)
        self.use_tol.setEnabled(has_tol)
        form.addRow(self.use_tol, self.max_tol)
        layout.addLayout(form)

        self.error = AutoErrorLabel(self)
        layout.addWidget(self.error)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept_checked)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.use_grr.toggled.connect(self.max_grr.setEnabled)
        self.use_ndc.toggled.connect(self.min_ndc.setEnabled)
        self.use_tol.toggled.connect(self.max_tol.setEnabled)
        clamp_dialog_to_screen(self, 440, 260, min_w=360, min_h=200)

    def _accept_checked(self) -> None:
        if not (self.use_grr.isChecked() or self.use_ndc.isChecked() or self.use_tol.isChecked()):
            self.error.setText('Enable at least one Gage R&R acceptance criterion.')
            return
        self.error.clear()
        self.accept()

    def thresholds(self) -> dict[str, Any]:
        return {
            'max_pct_grr': float(self.max_grr.value()) if self.use_grr.isChecked() else None,
            'min_ndc': int(self.min_ndc.value()) if self.use_ndc.isChecked() else None,
            'max_pct_tolerance': float(self.max_tol.value()) if self.use_tol.isChecked() else None,
        }


class GageRRReplayDialog(QDialog):
    """Map active worksheet columns onto an approved Crossed Gage R&R template."""

    def __init__(self, window, baseline_entry: dict[str, Any]):
        super().__init__(window)
        self.window = window
        self.template = baseline_entry['result']['workflow_replay']
        self.saved_entry = None
        self.setWindowTitle('Replay Gage R&R on Current Worksheet')
        self.setStyleSheet(dialog_stylesheet(is_dark_active(window)))

        layout = QVBoxLayout(self)
        form = QFormLayout()
        sheet = window.presenter.worksheet
        roles = self.template.get('roles') or {}

        self.meas_combo = QComboBox(self)
        self.part_combo = QComboBox(self)
        self.op_combo = QComboBox(self)
        for idx, col in enumerate(sheet.columns):
            lbl = f'C{idx + 1} {col.name}'
            if col.kind == 'number':
                self.meas_combo.addItem(lbl, idx)
            if col.kind in ('number', 'text'):
                self.part_combo.addItem(lbl, idx)
                self.op_combo.addItem(lbl, idx)

        for combo, key in (
            (self.meas_combo, 'measurement'),
            (self.part_combo, 'part'),
            (self.op_combo, 'operator'),
        ):
            target = str(roles.get(key, '')).strip().casefold()
            for i in range(combo.count()):
                col_i = combo.itemData(i)
                if sheet.columns[col_i].name.strip().casefold() == target:
                    combo.setCurrentIndex(i)
                    break
            combo.currentIndexChanged.connect(self.update_preview)

        form.addRow('Measurement:', self.meas_combo)
        form.addRow('Part:', self.part_combo)
        form.addRow('Operator:', self.op_combo)
        layout.addLayout(form)

        self.preview_label = QLabel('')
        self.preview_label.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_label.setWordWrap(True)
        layout.addWidget(self.preview_label)

        self.error = AutoErrorLabel(self)
        layout.addWidget(self.error)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept_replay)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.update_preview()
        clamp_dialog_to_screen(self, 520, 340, min_w=420, min_h=260)

    def update_preview(self) -> None:
        try:
            info = preview(
                self.window.presenter.worksheet,
                self.template,
                measurement_index=self.meas_combo.currentData(),
                part_index=self.part_combo.currentData(),
                operator_index=self.op_combo.currentData(),
            )
        except ValueError as exc:
            self.preview_label.clear()
            self.error.setText(str(exc))
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
        else:
            self.error.clear()
            self.preview_label.setText(info['preview_text'])
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)

    def accept_replay(self) -> None:
        try:
            self.saved_entry = replay(
                self.window.presenter,
                self.template,
                measurement_index=self.meas_combo.currentData(),
                part_index=self.part_combo.currentData(),
                operator_index=self.op_combo.currentData(),
            )
        except ValueError as exc:
            self.error.setText(str(exc))
            return
        self.accept()
