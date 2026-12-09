"""Batch workflow replay (Workflow 6) for OLS Regression, Factorial DOE, and One-Way ANOVA."""
from __future__ import annotations

import copy
import math
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)

from .dialog_theme import AutoErrorLabel, clamp_dialog_to_screen, dialog_stylesheet, is_dark_active
from .engine import normalize_numeric

_SUPPORTED = {
    'multiple_regression',
    'analyze_factorial',
    'analyze_factorial_terms',
    'oneway_anova',
    'analyze_response_surface',
    'twoway_anova',
}


def _finite(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _r_sq_pct(val: Any) -> float | None:
    f = _finite(val)
    if f is None:
        return None
    return f * 100.0 if f <= 1.0 else f


def _validate_thresh(val: Any, name: str, lo: float, hi: float | None = None, allow_lo: bool = False) -> float | None:
    if val is None:
        return None
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
        raise ValueError(f'{name} must be a finite number.')
    f = float(val)
    if (f < lo if allow_lo else f <= lo) or (hi is not None and f > hi):
        bound = f'between {lo} and {hi}' if hi is not None else f'greater than {lo}'
        raise ValueError(f'{name} must be {bound}.')
    return f


def _extract_metrics(action: str, worksheet_name: str, response_name: str, result: dict[str, Any]) -> dict[str, Any]:
    if action == 'oneway_anova':
        at = result.get('anova_table') or {}
        ms = result.get('model_summary') or {}
        n = sum(int(m.get('n', 0)) for m in (result.get('means') or []))
        return {
            'worksheet': worksheet_name,
            'response': response_name,
            'n': n,
            's': _finite(ms.get('s')),
            'r_sq': _finite(ms.get('r_sq')),
            'r_sq_adj': _finite(ms.get('r_sq_adj')),
            'f_value': _finite(at.get('f_value')),
            'p_value': _finite(at.get('p_value')),
        }

    if action == 'twoway_anova':
        p_vals = [p for p in (_finite(result.get('p_a')), _finite(result.get('p_b')), _finite(result.get('p_ab'))) if p is not None]
        f_vals = [f for f in (_finite(result.get('f_a')), _finite(result.get('f_b'))) if f is not None]
        return {
            'worksheet': worksheet_name,
            'response': response_name,
            'n': int(result.get('count', 0)),
            's': _finite(result.get('s')),
            'r_sq': _r_sq_pct(result.get('r_squared')),
            'r_sq_adj': _r_sq_pct(result.get('adjusted_r_squared')),
            'f_value': max(f_vals) if f_vals else None,
            'p_value': min(p_vals) if p_vals else None,
        }

    p_val = _finite(result.get('p_value'))
    if p_val is None and isinstance(result.get('anova'), dict):
        reg = result['anova'].get('regression')
        if isinstance(reg, dict):
            p_val = _finite(reg.get('p_value'))
        elif result['anova'].get('p_value') is not None:
            p_val = _finite(result['anova'].get('p_value'))
    return {
        'worksheet': worksheet_name,
        'response': response_name,
        'n': int(result.get('count', len(result.get('row_indices') or []))),
        's': _finite(result.get('residual_stdev', result.get('residual_standard_error'))),
        'r_sq': _r_sq_pct(result.get('r_squared')),
        'r_sq_adj': _r_sq_pct(result.get('adjusted_r_squared')),
        'f_value': _finite(result.get('f')),
        'p_value': p_val,
    }


def _build_roles(source, action: str, params: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    roles: list[dict[str, Any]] = []
    if action == 'multiple_regression':
        r_idx = int(params['response_index'])
        r_col = source.columns[r_idx]
        roles.append({
            'key': 'response',
            'label': 'Response (Y)',
            'name': r_col.name,
            'kind': 'number',
            'role_type': 'response',
        })
        for pos, p_idx in enumerate(params.get('predictor_indices') or []):
            p_col = source.columns[int(p_idx)]
            roles.append({
                'key': f'pred_{pos}',
                'label': f'Continuous predictor ({p_col.name})',
                'name': p_col.name,
                'kind': 'number',
                'role_type': 'continuous',
            })
        for pos, c_idx in enumerate(params.get('categorical_indices') or []):
            c_col = source.columns[int(c_idx)]
            roles.append({
                'key': f'cat_{pos}',
                'label': f'Categorical predictor ({c_col.name})',
                'name': c_col.name,
                'kind': 'any',
                'role_type': 'categorical',
            })
        return roles

    if action in ('analyze_factorial', 'analyze_factorial_terms'):
        r_idx = int(params['response_index'])
        r_col = source.columns[r_idx]
        roles.append({
            'key': 'response',
            'label': 'Response (Y)',
            'name': r_col.name,
            'kind': 'number',
            'role_type': 'response',
        })
        coding = result.get('factor_coding') or []
        for pos, f_idx in enumerate(params.get('factor_indices') or []):
            f_col = source.columns[int(f_idx)]
            fc = coding[pos] if pos < len(coding) else {}
            req_num = (f_col.kind == 'number' and fc.get('half_range') is not None)
            roles.append({
                'key': f'factor_{pos}',
                'label': f'Factor ({f_col.name})',
                'name': f_col.name,
                'kind': 'number' if req_num else 'any',
                'role_type': 'factor',
            })
        return roles

    if action == 'oneway_anova':
        stacked = bool(params.get('stacked', True))
        if stacked:
            r_idx = int(params['response_index'])
            f_idx = int(params['factor_index'])
            r_col = source.columns[r_idx]
            f_col = source.columns[f_idx]
            return [
                {
                    'key': 'response',
                    'label': 'Response',
                    'name': r_col.name,
                    'kind': 'number',
                    'role_type': 'response',
                },
                {
                    'key': 'factor',
                    'label': 'Factor',
                    'name': f_col.name,
                    'kind': 'any',
                    'role_type': 'factor',
                },
            ]
        for pos, idx in enumerate(params.get('response_indices') or []):
            c = source.columns[int(idx)]
            roles.append({
                'key': f'resp_{pos}',
                'label': f'Response level {pos + 1} ({c.name})',
                'name': c.name,
                'kind': 'number',
                'role_type': 'unstacked_response',
            })
        return roles

    if action == 'analyze_response_surface':
        r_idx = int(params['response_index'])
        r_col = source.columns[r_idx]
        roles.append({
            'key': 'response',
            'label': 'Response (Y)',
            'name': r_col.name,
            'kind': 'number',
            'role_type': 'response',
        })
        for pos, f_idx in enumerate(params.get('factor_indices') or []):
            f_col = source.columns[int(f_idx)]
            roles.append({
                'key': f'factor_{pos}',
                'label': f'Continuous factor ({f_col.name})',
                'name': f_col.name,
                'kind': 'number',
                'role_type': 'rsm_factor',
            })
        if params.get('block_index') is not None:
            b_col = source.columns[int(params['block_index'])]
            roles.append({
                'key': 'block',
                'label': f'Block ({b_col.name})',
                'name': b_col.name,
                'kind': 'any',
                'role_type': 'block',
            })
        return roles

    if action == 'twoway_anova':
        r_col = source.columns[int(params['response_index'])]
        a_col = source.columns[int(params['factor_a_index'])]
        b_col = source.columns[int(params['factor_b_index'])]
        return [
            {'key': 'response', 'label': 'Response', 'name': r_col.name, 'kind': 'number', 'role_type': 'response'},
            {'key': 'factor_a', 'label': f'Factor A ({a_col.name})', 'name': a_col.name, 'kind': 'any', 'role_type': 'factor_a'},
            {'key': 'factor_b', 'label': f'Factor B ({b_col.name})', 'name': b_col.name, 'kind': 'any', 'role_type': 'factor_b'},
        ]

    raise ValueError(f'Workflow replay does not support action {action!r}.')


def approve(
    presenter,
    entry: dict[str, Any],
    min_r_sq: float | None = None,
    max_s: float | None = None,
    max_p_value: float | None = 0.05,
) -> dict[str, Any]:
    """Save an approved model replay baseline template on a fresh modeling or ANOVA result."""
    if not isinstance(entry, dict) or entry.get('recipe', {}).get('action') not in _SUPPORTED:
        raise ValueError('Select a saved Regression, Factorial DOE, or One-Way ANOVA result.')
    if presenter.result_stale(entry) is not False:
        raise ValueError('Rerun the model on its source worksheet before approving it as a replay baseline.')

    req_r2 = _validate_thresh(min_r_sq, 'Minimum R-sq (%)', 0.0, 100.0)
    req_s = _validate_thresh(max_s, 'Maximum S', 0.0)
    req_p = _validate_thresh(max_p_value, 'Maximum Model P-Value', 0.0, 1.0)
    if req_r2 is None and req_s is None and req_p is None:
        raise ValueError('Specify at least one acceptance criterion (Min R-sq, Max S, or Max P-Value).')

    recipe = entry['recipe']
    action = recipe['action']
    params = copy.deepcopy(recipe.get('parameters') or {})
    res = entry['result']
    source = presenter.result_worksheet(entry)
    roles = _build_roles(source, action, params, res)

    comparison = res.get('workflow_comparison')
    previous = res.get('workflow_replay')
    if comparison and previous:
        comparison.setdefault('baseline', copy.deepcopy(previous['baseline']))
        comparison.setdefault('criteria', copy.deepcopy(previous['criteria']))

    resp_name = res.get('response_name') or roles[0]['name']
    template = {
        'kind': 'model_replay',
        'action': action,
        'parameters': params,
        'roles': roles,
        'baseline': _extract_metrics(action, source.name, resp_name, res),
        'criteria': {
            'min_r_sq': req_r2,
            'max_s': req_s,
            'max_p_value': req_p,
        },
    }
    res['workflow_replay'] = template
    presenter._results_dirty = True
    return template


def auto_map_roles(worksheet, template: dict[str, Any]) -> dict[str, int]:
    """Best-effort mapping of saved baseline roles onto the active worksheet columns by name."""
    sheet = worksheet.worksheet if hasattr(worksheet, 'worksheet') else worksheet
    used: set[int] = set()
    mapping: dict[str, int] = {}
    for role in template.get('roles') or []:
        req_kind = role.get('kind', 'any')
        target = str(role.get('name', '')).strip().casefold()
        match_idx = None
        for idx, col in enumerate(sheet.columns):
            if idx in used:
                continue
            if req_kind == 'number' and col.kind != 'number':
                continue
            if col.name.strip().casefold() == target:
                match_idx = idx
                break
        if match_idx is None:
            for idx, col in enumerate(sheet.columns):
                if idx in used:
                    continue
                if req_kind == 'number' and col.kind != 'number':
                    continue
                match_idx = idx
                break
        if match_idx is not None:
            mapping[role['key']] = match_idx
            used.add(match_idx)
    return mapping


def preview(worksheet, template: dict[str, Any], mapping: dict[str, int] | None = None) -> dict[str, Any]:
    """Validate mapped batch columns, types, exclusions, and complete rows before replay."""
    sheet = worksheet.worksheet if hasattr(worksheet, 'worksheet') else worksheet
    roles = template.get('roles') or []
    resolved = dict(auto_map_roles(sheet, template)) if mapping is None else dict(mapping)

    mapped_indices: list[int] = []
    mapped_pairs: list[tuple[dict[str, Any], int, Any]] = []
    for role in roles:
        key = role['key']
        idx = resolved.get(key)
        if type(idx) is not int or not (0 <= idx < len(sheet.columns)):
            raise ValueError(f"Select a valid worksheet column for {role['label']}.")
        col = sheet.columns[idx]
        if role.get('kind') == 'number' and col.kind != 'number':
            raise ValueError(f"{role['label']} requires a numeric column (C{idx + 1} {col.name} is {col.kind}).")
        mapped_indices.append(idx)
        mapped_pairs.append((role, idx, col))

    if len(set(mapped_indices)) != len(mapped_indices):
        raise ValueError('Each baseline role must map to a distinct worksheet column.')

    excl_rows = sorted(int(r) for r in (template.get('parameters', {}).get('exclude_rows') or []))
    excl_set = set(excl_rows)
    excl_in = [r for r in excl_rows if 1 <= r <= sheet.row_count]
    excl_out = [r for r in excl_rows if r > sheet.row_count]

    action = template.get('action')
    if action == 'oneway_anova' and not (template.get('parameters', {}).get('stacked', True)):
        valid_n = sum(
            1
            for _, _, col in mapped_pairs
            for v in col.values
            if normalize_numeric(v) is not None
        )
        if any(sum(1 for v in col.values if normalize_numeric(v) is not None) == 0 for _, _, col in mapped_pairs):
            raise ValueError('Each unstacked response column must contain at least one numeric observation.')
    else:
        valid_n = 0
        for r in range(sheet.row_count):
            if (r + 1) in excl_set:
                continue
            row_ok = True
            for role, _, col in mapped_pairs:
                val = col.values[r] if r < len(col.values) else None
                if role.get('kind') == 'number':
                    if normalize_numeric(val) is None:
                        row_ok = False
                        break
                else:
                    if val is None or str(val).strip() == '':
                        row_ok = False
                        break
            if row_ok:
                valid_n += 1
        if valid_n < 3:
            raise ValueError('At least 3 complete non-missing observations are required on the target worksheet.')

    mapping_lines = [f"{role['name']} → C{idx + 1} {col.name}" for role, idx, col in mapped_pairs]
    lines = [
        f'Batch worksheet: {sheet.name} ({valid_n} usable rows)',
        'Column mapping:',
        *[f'  {ln}' for ln in mapping_lines],
    ]
    if excl_rows:
        lines.append(
            f"Saved row exclusions: {', '.join(str(r) for r in excl_rows)}"
            + (f" ({len(excl_out)} beyond batch row count)" if excl_out else '')
        )
    return {
        'ready': True,
        'mapping_resolved': {role['key']: idx for role, idx, _ in mapped_pairs},
        'mapping_text': ', '.join(mapping_lines),
        'valid_n': valid_n,
        'excluded_in_range': excl_in,
        'excluded_out_of_range': excl_out,
        'preview_text': '\n'.join(lines),
    }


def _evaluate_checks(metrics: dict[str, Any], criteria: dict[str, Any]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    min_r2 = criteria.get('min_r_sq')
    if min_r2 is not None:
        r2 = metrics.get('r_sq')
        ok = (r2 is not None and r2 >= float(min_r2))
        checks.append({
            'criterion': f'R-sq >= {float(min_r2):.2f}%',
            'threshold': float(min_r2),
            'actual': r2,
            'status': 'PASS' if ok else 'REVIEW',
        })
    max_s = criteria.get('max_s')
    if max_s is not None:
        s_val = metrics.get('s')
        ok = (s_val is not None and s_val <= float(max_s))
        checks.append({
            'criterion': f'S <= {float(max_s):.4g}',
            'threshold': float(max_s),
            'actual': s_val,
            'status': 'PASS' if ok else 'REVIEW',
        })
    max_p = criteria.get('max_p_value')
    if max_p is not None:
        p_val = metrics.get('p_value')
        ok = (p_val is not None and p_val <= float(max_p))
        checks.append({
            'criterion': f'Model P-Value <= {float(max_p):.4g}',
            'threshold': float(max_p),
            'actual': p_val,
            'status': 'PASS' if ok else 'REVIEW',
        })
    return checks


def replay(presenter, baseline_entry_or_template: dict[str, Any], mapping: dict[str, int] | None = None) -> dict[str, Any]:
    """Replay an approved model template on the active worksheet and record a comparison."""
    template = (
        baseline_entry_or_template['result']['workflow_replay']
        if 'result' in baseline_entry_or_template and 'workflow_replay' in baseline_entry_or_template['result']
        else baseline_entry_or_template
    )
    if not isinstance(template, dict) or template.get('kind') != 'model_replay':
        raise ValueError('Approve a baseline result before replaying on a new worksheet.')

    info = preview(presenter.worksheet, template, mapping)
    resolved = info['mapping_resolved']
    action = template['action']
    params = copy.deepcopy(template.get('parameters') or {})
    excl_in = info['excluded_in_range'] or None

    if action == 'multiple_regression':
        cont_indices = [
            resolved[role['key']]
            for role in template['roles']
            if role['role_type'] == 'continuous'
        ]
        cat_indices = [
            resolved[role['key']]
            for role in template['roles']
            if role['role_type'] == 'categorical'
        ]
        new_entry = presenter.multiple_regression(
            resolved['response'],
            cont_indices,
            confidence=params.get('confidence', 0.95),
            categorical_indices=cat_indices or None,
            model_terms=params.get('model_terms'),
            categorical_coding=params.get('categorical_coding'),
            exclude_rows=excl_in,
        )
    elif action in ('analyze_factorial', 'analyze_factorial_terms'):
        factor_indices = [
            resolved[role['key']]
            for role in template['roles']
            if role['role_type'] == 'factor'
        ]
        new_entry = presenter.analyze_factorial(
            resolved['response'],
            factor_indices,
            max_order=params.get('max_order', 2),
            confidence=params.get('confidence', 0.95),
            plot_residuals=params.get('plot_residuals', True),
            show_factor_coding=params.get('show_factor_coding', True),
            selected_terms=params.get('selected_terms'),
            include_blocks=params.get('include_blocks'),
            exclude_rows=excl_in,
        )
    elif action == 'oneway_anova':
        if params.get('stacked', True):
            new_entry = presenter.oneway_anova(
                resolved['response'],
                resolved['factor'],
                options=params.get('options'),
            )
        else:
            r_indices = [
                resolved[role['key']]
                for role in template['roles']
                if role['role_type'] == 'unstacked_response'
            ]
            new_entry = presenter.oneway_anova_unstacked(
                r_indices,
                options=params.get('options'),
            )
    elif action == 'analyze_response_surface':
        factor_indices = [
            resolved[role['key']]
            for role in template['roles']
            if role['role_type'] == 'rsm_factor'
        ]
        new_entry = presenter.analyze_response_surface(
            resolved['response'],
            factor_indices,
            coding=params.get('coding'),
            terms=params.get('terms'),
            options=params.get('options'),
            block_index=resolved.get('block'),
            exclude_rows=excl_in,
        )
    elif action == 'twoway_anova':
        new_entry = presenter.twoway_anova(
            resolved['response'],
            resolved['factor_a'],
            resolved['factor_b'],
            fit_interaction=params.get('fit_interaction', True),
            display_means=params.get('display_means', True),
            confidence=params.get('confidence', 0.95),
            exclude_rows=excl_in,
        )
    else:
        raise ValueError(f'Unsupported replay action {action!r}.')

    new_res = new_entry['result']
    batch_ws = presenter.worksheet.name
    resp_name = new_res.get('response_name') or presenter.worksheet.columns[resolved.get('response', 0)].name
    current_metrics = _extract_metrics(action, batch_ws, resp_name, new_res)
    baseline_metrics = template['baseline']
    checks = _evaluate_checks(current_metrics, template['criteria'])
    accepted = all(c['status'] == 'PASS' for c in checks)

    def _delta(k: str) -> float | None:
        b = _finite(baseline_metrics.get(k))
        c = _finite(current_metrics.get(k))
        return None if (b is None or c is None) else (c - b)

    new_res['workflow_comparison'] = {
        'kind': 'model_replay',
        'action': action,
        'mapping': info['mapping_text'],
        'baseline': copy.deepcopy(baseline_metrics),
        'replay': current_metrics,
        'deltas': {
            's': _delta('s'),
            'r_sq': _delta('r_sq'),
            'r_sq_adj': _delta('r_sq_adj'),
        },
        'criteria': copy.deepcopy(template['criteria']),
        'checks': checks,
        'accepted': accepted,
        'status': 'PASS' if accepted else 'REVIEW',
    }
    new_res['workflow_replay'] = copy.deepcopy(template)
    presenter._results_dirty = True
    return new_entry


def comparison_text(result: dict[str, Any]) -> str:
    """Format a concise replay comparison block for Report tabs and text export."""
    comp = result.get('workflow_comparison')
    if not isinstance(comp, dict) or comp.get('kind') != 'model_replay':
        return ''
    base = comp['baseline']
    rep = comp['replay']
    deltas = comp.get('deltas') or {}

    def _fmt(v: Any, suffix: str = '') -> str:
        f = _finite(v)
        return '*' if f is None else f'{f:.4g}{suffix}'

    def _row(lbl: str, key: str, suffix: str = '') -> str:
        d = _finite(deltas.get(key))
        d_txt = f' ({d:+.4g}{suffix})' if d is not None else ''
        return f"  {lbl}: {_fmt(base.get(key), suffix)} -> {_fmt(rep.get(key), suffix)}{d_txt}"

    lines = [
        'Workflow Replay Comparison',
        f"Mapping: {comp.get('mapping', '')}",
        f"Baseline: {base.get('worksheet', '')} (N={base.get('n')})  ->  Batch: {rep.get('worksheet', '')} (N={rep.get('n')})",
        _row('S', 's'),
        _row('R-sq', 'r_sq', '%'),
        _row('R-sq(adj)', 'r_sq_adj', '%'),
        f"  Model P-Value: {_fmt(base.get('p_value'))} -> {_fmt(rep.get('p_value'))}",
        'Acceptance Checks:',
        *[f"  - {c['criterion']}: {c['status']}" for c in (comp.get('checks') or [])],
        f"Acceptance: {comp.get('status', 'REVIEW')}",
    ]
    return '\n'.join(lines)


class ApproveModelReplayDialog(QDialog):
    """Configure acceptance thresholds before approving a modeling replay baseline."""

    def __init__(self, parent, entry: dict[str, Any] | None = None):
        super().__init__(parent)
        self.setWindowTitle('Approve Model Replay Baseline')
        self.setStyleSheet(dialog_stylesheet(is_dark_active(parent)))

        layout = QVBoxLayout(self)
        if entry is not None:
            hdr = QLabel(f"Baseline: {entry.get('title', 'Model')}")
            hdr.setWordWrap(True)
            layout.addWidget(hdr)

        form = QFormLayout()
        self.use_r_sq = QCheckBox('Require Minimum R-sq (%)', self)
        self.use_r_sq.setChecked(False)
        self.min_r_sq = QDoubleSpinBox(self)
        self.min_r_sq.setRange(1.0, 100.0)
        self.min_r_sq.setDecimals(1)
        self.min_r_sq.setValue(70.0)
        self.min_r_sq.setEnabled(False)
        form.addRow(self.use_r_sq, self.min_r_sq)

        self.use_s = QCheckBox('Require Maximum S', self)
        self.use_s.setChecked(False)
        self.max_s = QDoubleSpinBox(self)
        self.max_s.setRange(1e-6, 1e9)
        self.max_s.setDecimals(4)
        self.max_s.setValue(10.0)
        self.max_s.setEnabled(False)
        form.addRow(self.use_s, self.max_s)

        self.use_p = QCheckBox('Require Max Model P-Value', self)
        self.use_p.setChecked(True)
        self.max_p = QDoubleSpinBox(self)
        self.max_p.setRange(0.0001, 1.0)
        self.max_p.setDecimals(4)
        self.max_p.setSingleStep(0.01)
        self.max_p.setValue(0.05)
        form.addRow(self.use_p, self.max_p)
        layout.addLayout(form)

        self.error = AutoErrorLabel(self)
        layout.addWidget(self.error)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept_checked)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.use_r_sq.toggled.connect(self.min_r_sq.setEnabled)
        self.use_s.toggled.connect(self.max_s.setEnabled)
        self.use_p.toggled.connect(self.max_p.setEnabled)
        clamp_dialog_to_screen(self, 440, 260, min_w=360, min_h=200)

    def _accept_checked(self) -> None:
        if not (self.use_r_sq.isChecked() or self.use_s.isChecked() or self.use_p.isChecked()):
            self.error.setText('Enable at least one acceptance threshold.')
            return
        self.error.clear()
        self.accept()

    def thresholds(self) -> dict[str, float | None]:
        return {
            'min_r_sq': float(self.min_r_sq.value()) if self.use_r_sq.isChecked() else None,
            'max_s': float(self.max_s.value()) if self.use_s.isChecked() else None,
            'max_p_value': float(self.max_p.value()) if self.use_p.isChecked() else None,
        }


class ModelReplayDialog(QDialog):
    """Map active worksheet columns onto an approved modeling replay baseline."""

    def __init__(self, window, baseline_entry: dict[str, Any]):
        super().__init__(window)
        self.window = window
        self.template = baseline_entry['result']['workflow_replay']
        self.saved_entry = None
        self.setWindowTitle('Replay Model on Current Worksheet')
        self.setStyleSheet(dialog_stylesheet(is_dark_active(window)))

        layout = QVBoxLayout(self)
        form = QFormLayout()
        sheet = window.presenter.worksheet
        default_map = auto_map_roles(sheet, self.template)

        self.role_combos: dict[str, QComboBox] = {}
        for role in self.template['roles']:
            combo = QComboBox(self)
            req_kind = role.get('kind', 'any')
            for idx, col in enumerate(sheet.columns):
                if req_kind == 'number' and col.kind != 'number':
                    continue
                combo.addItem(f'C{idx + 1} {col.name}', idx)
            target_idx = default_map.get(role['key'])
            if target_idx is not None:
                pos = combo.findData(target_idx)
                if pos >= 0:
                    combo.setCurrentIndex(pos)
            combo.currentIndexChanged.connect(self.update_preview)
            form.addRow(role['label'] + ':', combo)
            self.role_combos[role['key']] = combo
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
        clamp_dialog_to_screen(self, 540, 380, min_w=420, min_h=280)

    def _current_mapping(self) -> dict[str, Any]:
        return {key: combo.currentData() for key, combo in self.role_combos.items()}

    def update_preview(self) -> None:
        try:
            info = preview(self.window.presenter.worksheet, self.template, self._current_mapping())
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
            self.saved_entry = replay(self.window.presenter, self.template, self._current_mapping())
        except ValueError as exc:
            self.error.setText(str(exc))
            return
        self.accept()
