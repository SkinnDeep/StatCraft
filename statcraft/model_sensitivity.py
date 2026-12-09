"""Sensitivity branching for OLS Regression and Factorial DOE models."""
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
    QFormLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .dialog_theme import AutoErrorLabel, clamp_dialog_to_screen, dialog_stylesheet, is_dark_active
from .quality_sensitivity import _parse_row_spec, _run_on_source_worksheet as _with_source_worksheet


def detect_unusual_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Identify high-residual ('R') or high-leverage ('X') observations in OLS/DOE results."""
    row_indices = result.get('row_indices') or []
    fitted = result.get('fitted') or []
    residuals = result.get('residuals') or []
    std_resids = result.get('standardized_residuals') or []
    leverages = result.get('leverages') or []
    n = len(row_indices)
    if n <= 0 or not (len(fitted) == len(residuals) == len(std_resids) == len(leverages) == n):
        return []

    p = max(1, len(result.get('coefficients') or []))
    h_crit = min(0.99, (2.0 * p) / n) if n > p else 1.0
    flagged: list[dict[str, Any]] = []
    for idx0, fit_v, res_v, sres_v, lev_v in zip(row_indices, fitted, residuals, std_resids, leverages):
        flags = []
        if sres_v is not None and math.isfinite(float(sres_v)) and abs(float(sres_v)) > 2.0:
            flags.append('R')
        if lev_v is not None and math.isfinite(float(lev_v)) and n > p and float(lev_v) > h_crit:
            flags.append('X')
        if flags:
            lev_f = float(lev_v)
            sres_f = float(sres_v)
            cooks_d = ((sres_f ** 2) / p) * (lev_f / max(1e-12, 1.0 - lev_f))
            flagged.append({
                'row': int(idx0) + 1,
                'y': float(fit_v) + float(res_v),
                'fit': float(fit_v),
                'residual': float(res_v),
                'std_resid': sres_f,
                'leverage': lev_f,
                'cooks_d': cooks_d,
                'flags': ', '.join(flags),
            })
    return flagged


def _model_alpha(result: dict[str, Any]) -> float:
    conf = float(result.get('confidence', 0.95) or 0.95)
    if conf > 1.0:
        conf /= 100.0
    return max(1e-6, min(0.5, 1.0 - conf))


def _overall_p_value(result: dict[str, Any]) -> float | None:
    if result.get('p_value') is not None:
        return float(result['p_value'])
    anova = result.get('anova') or {}
    if isinstance(anova, dict):
        reg = anova.get('regression')
        if isinstance(reg, dict) and reg.get('p_value') is not None:
            return float(reg['p_value'])
        if anova.get('p_value') is not None:
            return float(anova['p_value'])
    for row in result.get('anova_rows') or []:
        if str(row.get('source', '')).lower() in ('regression', 'model') and row.get('p_value') is not None:
            return float(row['p_value'])
    return None


def _r_sq_values(result: dict[str, Any]) -> tuple[float, float]:
    def _pct(v: Any) -> float:
        val = float(v or 0.0)
        return val * 100.0 if val <= 1.0 else val

    return _pct(result.get('r_squared')), _pct(result.get('adjusted_r_squared'))


def _significant_terms(result: dict[str, Any], alpha: float) -> list[str]:
    names: list[str] = []
    for coef in (result.get('coefficients') or [])[1:]:
        pv = coef.get('p_value')
        if pv is not None and math.isfinite(float(pv)) and float(pv) < alpha:
            names.append(str(coef.get('name', '')))
    return names


def _build_regression_conclusions(base_res: dict[str, Any], scen_res: dict[str, Any]) -> list[dict[str, str]]:
    alpha = _model_alpha(base_res)
    n0 = int(base_res.get('count', len(base_res.get('row_indices', []))))
    n1 = int(scen_res.get('count', len(scen_res.get('row_indices', []))))

    s0 = float(base_res.get('residual_stdev', base_res.get('residual_standard_error', 0.0)) or 0.0)
    s1 = float(scen_res.get('residual_stdev', scen_res.get('residual_standard_error', 0.0)) or 0.0)
    s_held = math.isclose(s0, s1, rel_tol=0.10, abs_tol=1e-6)

    r2_0, r2a_0 = _r_sq_values(base_res)
    r2_1, r2a_1 = _r_sq_values(scen_res)

    p0 = _overall_p_value(base_res)
    p1 = _overall_p_value(scen_res)
    sig_all_0 = (p0 is not None and p0 < alpha)
    sig_all_1 = (p1 is not None and p1 < alpha)

    sig_terms_0 = _significant_terms(base_res, alpha)
    sig_terms_1 = _significant_terms(scen_res, alpha)

    c0 = {str(c.get('name', '')): float(c.get('estimate', 0.0)) for c in (base_res.get('coefficients') or [])[1:]}
    c1 = {str(c.get('name', '')): float(c.get('estimate', 0.0)) for c in (scen_res.get('coefficients') or [])[1:]}
    shared = [name for name in c0 if name in c1]
    flips = [
        name for name in shared
        if abs(c0[name]) > 1e-12 and abs(c1[name]) > 1e-12 and (c0[name] > 0) != (c1[name] > 0)
    ]

    return [
        {
            'criterion': 'Observations (N)',
            'baseline': str(n0),
            'scenario': str(n1),
            'status': 'Held' if n0 == n1 else 'Changed',
        },
        {
            'criterion': 'Residual Std Error (S)',
            'baseline': f'{s0:.4g}',
            'scenario': f'{s1:.4g}',
            'status': 'Held' if s_held else 'Changed',
        },
        {
            'criterion': 'R-sq (%)',
            'baseline': f'{r2_0:.2f}%',
            'scenario': f'{r2_1:.2f}%',
            'status': 'Held' if abs(r2_0 - r2_1) < 2.0 else 'Changed',
        },
        {
            'criterion': 'R-sq (adj) (%)',
            'baseline': f'{r2a_0:.2f}%',
            'scenario': f'{r2a_1:.2f}%',
            'status': 'Held' if abs(r2a_0 - r2a_1) < 2.0 else 'Changed',
        },
        {
            'criterion': f'Overall model p-value (alpha={alpha:g})',
            'baseline': f"{'Significant' if sig_all_0 else 'Not sig.'} (p={p0:.4g})" if p0 is not None else '*',
            'scenario': f"{'Significant' if sig_all_1 else 'Not sig.'} (p={p1:.4g})" if p1 is not None else '*',
            'status': 'Held' if sig_all_0 == sig_all_1 else 'Changed',
        },
        {
            'criterion': f'Significant terms (p < {alpha:g})',
            'baseline': ', '.join(sig_terms_0) or 'None',
            'scenario': ', '.join(sig_terms_1) or 'None',
            'status': 'Held' if set(sig_terms_0) == set(sig_terms_1) else 'Changed',
        },
        {
            'criterion': 'Retained coefficient signs',
            'baseline': f'{len(shared)} shared term(s)',
            'scenario': 'All signs preserved' if not flips else f"Flipped: {', '.join(flips)}",
            'status': 'Held' if not flips else 'Changed',
        },
    ]


def _build_factorial_conclusions(base_res: dict[str, Any], scen_res: dict[str, Any]) -> list[dict[str, str]]:
    alpha = _model_alpha(base_res)
    n0 = int(base_res.get('count', len(base_res.get('row_indices', []))))
    n1 = int(scen_res.get('count', len(scen_res.get('row_indices', []))))

    s0 = float(base_res.get('residual_stdev', base_res.get('residual_standard_error', 0.0)) or 0.0)
    s1 = float(scen_res.get('residual_stdev', scen_res.get('residual_standard_error', 0.0)) or 0.0)
    s_held = math.isclose(s0, s1, rel_tol=0.10, abs_tol=1e-6)

    _, r2a_0 = _r_sq_values(base_res)
    _, r2a_1 = _r_sq_values(scen_res)

    eff0 = {
        str(e.get('term', '')): e
        for e in (base_res.get('effects') or [])
        if e.get('effect') is not None
    }
    eff1 = {
        str(e.get('term', '')): e
        for e in (scen_res.get('effects') or [])
        if e.get('effect') is not None
    }
    sig0 = {t for t, e in eff0.items() if e.get('p_value') is not None and float(e['p_value']) < alpha}
    sig1 = {t for t, e in eff1.items() if e.get('p_value') is not None and float(e['p_value']) < alpha}

    shared = [t for t in eff0 if t in eff1]
    flips = [
        t for t in shared
        if abs(float(eff0[t]['effect'])) > 1e-12
        and abs(float(eff1[t]['effect'])) > 1e-12
        and (float(eff0[t]['effect']) > 0) != (float(eff1[t]['effect']) > 0)
    ]

    top0 = max(eff0.items(), key=lambda kv: abs(float(kv[1]['effect'])), default=(None, None))
    top1 = max(eff1.items(), key=lambda kv: abs(float(kv[1]['effect'])), default=(None, None))
    top0_label = f"{top0[0]} ({float(top0[1]['effect']):+.4g})" if top0[0] else 'None'
    top1_label = f"{top1[0]} ({float(top1[1]['effect']):+.4g})" if top1[0] else 'None'

    return [
        {
            'criterion': 'Runs analyzed (N)',
            'baseline': str(n0),
            'scenario': str(n1),
            'status': 'Held' if n0 == n1 else 'Changed',
        },
        {
            'criterion': 'Residual Std Error (S)',
            'baseline': f'{s0:.4g}',
            'scenario': f'{s1:.4g}',
            'status': 'Held' if s_held else 'Changed',
        },
        {
            'criterion': 'R-sq (adj) (%)',
            'baseline': f'{r2a_0:.2f}%',
            'scenario': f'{r2a_1:.2f}%',
            'status': 'Held' if abs(r2a_0 - r2a_1) < 2.0 else 'Changed',
        },
        {
            'criterion': f'Active significant effects (p < {alpha:g})',
            'baseline': ', '.join(sorted(sig0)) or 'None',
            'scenario': ', '.join(sorted(sig1)) or 'None',
            'status': 'Held' if sig0 == sig1 else 'Changed',
        },
        {
            'criterion': 'Largest absolute effect',
            'baseline': top0_label,
            'scenario': top1_label,
            'status': 'Held' if top0[0] == top1[0] else 'Changed',
        },
        {
            'criterion': 'Effect sign directions',
            'baseline': f'{len(shared)} shared effect(s)',
            'scenario': 'All signs preserved' if not flips else f"Flipped: {', '.join(flips)}",
            'status': 'Held' if not flips else 'Changed',
        },
    ]


def _regression_predictor_terms(sheet, params: dict[str, Any], orig_res: dict[str, Any]) -> list[dict[str, Any]]:
    """Return removable items for regression model-structure sensitivity."""
    cont = list(params.get('predictor_indices') or [])
    cat = list(params.get('categorical_indices') or [])
    all_pred = cont + cat
    model_terms = params.get('model_terms')
    items: list[dict[str, Any]] = []
    if isinstance(model_terms, list) and model_terms:
        higher = [list(t) for t in model_terms if isinstance(t, (list, tuple)) and len(t) > 1]
        for term in higher:
            label = '*'.join(sheet.columns[all_pred[i]].name for i in term if 0 <= i < len(all_pred))
            items.append({'kind': 'term', 'term': term, 'label': label or str(term)})
    for idx in all_pred:
        items.append({'kind': 'predictor', 'index': idx, 'label': sheet.columns[idx].name})
    return items


def run_regression_sensitivity(
    presenter,
    baseline: dict[str, Any],
    mode: str,
    *,
    exclude_rows_spec: Any = None,
    drop_terms: list[Any] | None = None,
    drop_predictors: list[int] | None = None,
) -> dict[str, Any]:
    """Branch a saved OLS regression entry by excluding influential rows or dropping terms/predictors."""
    if not isinstance(baseline, dict) or baseline.get('recipe', {}).get('action') != 'multiple_regression':
        raise ValueError('Select a saved Fit Regression Model result as the sensitivity baseline.')
    if presenter.result_stale(baseline) is not False:
        raise ValueError('Rerun the baseline regression analysis on its source worksheet first.')

    source = presenter.result_worksheet(baseline)
    params = copy.deepcopy(baseline['recipe']['parameters'])
    orig_res = baseline['result']
    n_rows = source.row_count

    if mode == 'exclude_rows':
        parsed = _parse_row_spec(exclude_rows_spec, n_rows)
        existing = list(params.get('exclude_rows') or [])
        merged = sorted(set(existing) | set(parsed))
        if not merged or merged == sorted(existing):
            raise ValueError('Specify at least one new worksheet row (1-based) to exclude.')
        scen_params = dict(params)
        scen_params['exclude_rows'] = merged
        entry = _with_source_worksheet(presenter, source, lambda: presenter.multiple_regression(**scen_params))
        desc = f"Exclude row(s): {', '.join(map(str, parsed or merged))}"
        entry['title'] = f"Sensitivity (Exclude Rows): Multiple Regression — {orig_res.get('response_name', '')}"
        kind = 'regression_sensitivity'
    elif mode == 'model_structure':
        cont = list(params.get('predictor_indices') or [])
        cat = list(params.get('categorical_indices') or [])
        all_pred = cont + cat
        model_terms = copy.deepcopy(params.get('model_terms'))
        drop_term_tuples = {
            tuple(sorted(t))
            for t in (drop_terms or [])
            if isinstance(t, (list, tuple)) and t
        }
        drop_names = {str(t) for t in (drop_terms or []) if isinstance(t, str)}
        drop_pred_set = set(drop_predictors or [])
        for idx in all_pred:
            if source.columns[idx].name in drop_names:
                drop_pred_set.add(idx)

        changed_parts = []
        new_terms = model_terms
        if isinstance(model_terms, list) and model_terms and (drop_term_tuples or drop_names):
            kept_terms = []
            for t in model_terms:
                if not isinstance(t, (list, tuple)):
                    continue
                t_key = tuple(sorted(t))
                t_name = '*'.join(source.columns[all_pred[i]].name for i in t if 0 <= i < len(all_pred))
                if len(t) > 1 and (t_key in drop_term_tuples or t_name in drop_names):
                    changed_parts.append(f'drop {t_name}')
                    continue
                kept_terms.append(list(t))
            new_terms = kept_terms

        new_cont = [i for i in cont if i not in drop_pred_set]
        new_cat = [i for i in cat if i not in drop_pred_set]
        new_all = new_cont + new_cat
        if not new_all:
            raise ValueError('At least one continuous or categorical predictor must remain in the model.')

        if drop_pred_set & set(all_pred):
            for idx in sorted(drop_pred_set & set(all_pred)):
                changed_parts.append(f'drop {source.columns[idx].name}')
            if isinstance(new_terms, list) and new_terms:
                pos_map = {old_pos: new_all.index(col_idx) for old_pos, col_idx in enumerate(all_pred) if col_idx in new_all}
                remapped = []
                for t in new_terms:
                    if all(pos in pos_map for pos in t):
                        remapped.append([pos_map[pos] for pos in t])
                new_terms = remapped or [[k] for k in range(len(new_all))]

        if not changed_parts:
            raise ValueError('Select at least one higher-order term or predictor to drop.')

        scen_params = {
            'response_index': params['response_index'],
            'predictor_indices': new_cont,
            'confidence': params.get('confidence', 0.95),
        }
        if new_cat:
            scen_params['categorical_indices'] = new_cat
            if 'categorical_coding' in params:
                scen_params['categorical_coding'] = copy.deepcopy(params['categorical_coding'])
        if new_terms is not None:
            scen_params['model_terms'] = new_terms
        if params.get('exclude_rows'):
            scen_params['exclude_rows'] = list(params['exclude_rows'])

        entry = _with_source_worksheet(presenter, source, lambda: presenter.multiple_regression(**scen_params))
        desc = f"Model structure: {', '.join(changed_parts)}"
        entry['title'] = f"Sensitivity (Model Structure): Multiple Regression — {orig_res.get('response_name', '')}"
        kind = 'regression_sensitivity'
    else:
        raise ValueError("Regression sensitivity mode must be 'exclude_rows' or 'model_structure'.")

    entry['result']['sensitivity'] = {
        'kind': kind,
        'mode': mode,
        'baseline_title': baseline['title'],
        'baseline_id': baseline.get('entry_id'),
        'scenario_description': desc,
        'excluded_rows': list(entry['result'].get('excluded_rows', [])),
        'conclusions': _build_regression_conclusions(orig_res, entry['result']),
    }
    return entry


def _factorial_term_items(orig_res: dict[str, Any], params: dict[str, Any]) -> list[dict[str, Any]]:
    factor_terms = list(orig_res.get('factor_terms') or [])
    selected_terms = orig_res.get('selected_terms') or []
    items: list[dict[str, Any]] = []
    for name, idx_list in zip(factor_terms, selected_terms):
        if len(idx_list) > 1:
            items.append({'label': name, 'term': list(idx_list)})
    return items


def run_factorial_sensitivity(
    presenter,
    baseline: dict[str, Any],
    mode: str,
    *,
    exclude_rows_spec: Any = None,
    drop_terms: list[Any] | None = None,
    toggle_blocks: bool = False,
) -> dict[str, Any]:
    """Branch a saved Factorial DOE entry by row exclusion or term/block reduction."""
    action = baseline.get('recipe', {}).get('action') if isinstance(baseline, dict) else None
    if action not in ('analyze_factorial', 'analyze_factorial_terms'):
        raise ValueError('Select a saved Analyze Factorial Design result as the sensitivity baseline.')
    if presenter.result_stale(baseline) is not False:
        raise ValueError('Rerun the baseline factorial analysis on its source worksheet first.')

    source = presenter.result_worksheet(baseline)
    params = copy.deepcopy(baseline['recipe']['parameters'])
    orig_res = baseline['result']
    n_rows = source.row_count

    if mode == 'exclude_rows':
        parsed = _parse_row_spec(exclude_rows_spec, n_rows)
        existing = list(params.get('exclude_rows') or [])
        merged = sorted(set(existing) | set(parsed))
        if not merged or merged == sorted(existing):
            raise ValueError('Specify at least one new worksheet row (1-based) to exclude.')
        scen_params = dict(params)
        scen_params['exclude_rows'] = merged
        entry = _with_source_worksheet(presenter, source, lambda: presenter.analyze_factorial(**scen_params))
        desc = f"Exclude row(s): {', '.join(map(str, parsed or merged))}"
        entry['title'] = f"Sensitivity (Exclude Rows): {orig_res.get('response_name', '')}"
        kind = 'factorial_sensitivity'
    elif mode == 'model_structure':
        base_terms = [list(t) for t in (orig_res.get('selected_terms') or [])]
        factor_terms = list(orig_res.get('factor_terms') or [])
        drop_tuples = {tuple(sorted(t)) for t in (drop_terms or []) if isinstance(t, (list, tuple)) and t}
        drop_names = {str(t) for t in (drop_terms or []) if isinstance(t, str)}

        kept_terms = []
        dropped_labels = []
        for name, t in zip(factor_terms, base_terms):
            t_key = tuple(sorted(t))
            if len(t) > 1 and (t_key in drop_tuples or name in drop_names):
                dropped_labels.append(name)
            else:
                kept_terms.append(list(t))

        # Preserve hierarchical parent terms for any retained higher-order terms.
        if kept_terms:
            kept_set = {tuple(sorted(t)) for t in kept_terms}
            for t in list(kept_terms):
                if len(t) > 1:
                    for factor_pos in t:
                        if (factor_pos,) not in kept_set:
                            kept_set.add((factor_pos,))
                            kept_terms.append([factor_pos])
            kept_terms.sort(key=lambda t: (len(t), t))

        cur_blocks = bool(orig_res.get('include_blocks', False))
        new_blocks = not cur_blocks if toggle_blocks else params.get('include_blocks')
        if toggle_blocks and int(orig_res.get('blocks', 1) or 1) <= 1:
            raise ValueError('This design does not contain multiple blocks to toggle.')
        if not dropped_labels and not toggle_blocks:
            raise ValueError('Select at least one interaction term to drop or toggle Blocks.')
        if not kept_terms:
            raise ValueError('At least one main effect must remain in the factorial model.')

        scen_params = dict(params)
        if dropped_labels:
            scen_params['selected_terms'] = kept_terms
        if toggle_blocks:
            scen_params['include_blocks'] = new_blocks

        entry = _with_source_worksheet(presenter, source, lambda: presenter.analyze_factorial(**scen_params))
        parts = []
        if dropped_labels:
            parts.append(f"drop {', '.join(dropped_labels)}")
        if toggle_blocks:
            parts.append('include Blocks' if new_blocks else 'omit Blocks')
        desc = f"Model structure: {'; '.join(parts)}"
        entry['title'] = f"Sensitivity (Model Structure): {orig_res.get('response_name', '')}"
        kind = 'factorial_sensitivity'
    else:
        raise ValueError("Factorial sensitivity mode must be 'exclude_rows' or 'model_structure'.")

    entry['result']['sensitivity'] = {
        'kind': kind,
        'mode': mode,
        'baseline_title': baseline['title'],
        'baseline_id': baseline.get('entry_id'),
        'scenario_description': desc,
        'excluded_rows': list(entry['result'].get('excluded_rows', [])),
        'conclusions': _build_factorial_conclusions(orig_res, entry['result']),
    }
    return entry


class ModelSensitivityDialog(QDialog):
    """Configure row-exclusion or model-structure sensitivity for OLS Regression or Factorial DOE."""

    def __init__(self, window, baseline_entry: dict[str, Any]):
        super().__init__(window)
        self.window = window
        self.baseline = baseline_entry
        self.entry = None
        self._action = baseline_entry.get('recipe', {}).get('action', '')
        self._is_factorial = self._action in ('analyze_factorial', 'analyze_factorial_terms')
        self.setWindowTitle('Model Sensitivity Analysis')
        self.setStyleSheet(dialog_stylesheet(is_dark_active(window)))

        source = window.presenter.result_worksheet(baseline_entry)
        res = baseline_entry['result']
        params = baseline_entry['recipe']['parameters']
        n_obs = int(res.get('count', len(res.get('row_indices', []))))
        s_val = float(res.get('residual_stdev', res.get('residual_standard_error', 0.0)) or 0.0)
        _, r2a = _r_sq_values(res)

        layout = QVBoxLayout(self)
        summary = QLabel(
            f"Baseline: {baseline_entry.get('title', '')}  ·  N={n_obs}  ·  S={s_val:.4g}  ·  R-sq(adj)={r2a:.1f}%"
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)

        form = QFormLayout()
        self.mode_combo = QComboBox(self)
        self.mode_combo.addItem('Exclude Influential / Flagged Rows', 'exclude_rows')
        self.mode_combo.addItem('Model Structure / Term Reduction', 'model_structure')
        form.addRow('Sensitivity Branch:', self.mode_combo)
        layout.addLayout(form)

        self.stack = QStackedWidget(self)

        # Page 0: Row exclusion + auto-detected unusual rows
        excl_page = QWidget(self.stack)
        excl_lay = QVBoxLayout(excl_page)
        excl_lay.setContentsMargins(0, 0, 0, 0)
        self._unusual_rows = detect_unusual_rows(res)
        lbl_unusual = QLabel('Detected Unusual Observations (R = large residual, X = high leverage):')
        lbl_unusual.setWordWrap(True)
        excl_lay.addWidget(lbl_unusual)
        self.unusual_list = QListWidget(excl_page)
        self.unusual_list.setMaximumHeight(150)
        for item_info in self._unusual_rows:
            txt = (
                f"Row {item_info['row']}  [{item_info['flags']}]  "
                f"Y={item_info['y']:.4g}, Fit={item_info['fit']:.4g}, "
                f"SRES={item_info['std_resid']:.2f}, Hi={item_info['leverage']:.3f}"
            )
            li = QListWidgetItem(txt)
            li.setData(Qt.ItemDataRole.UserRole, item_info['row'])
            li.setFlags(li.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            li.setCheckState(Qt.CheckState.Unchecked)
            self.unusual_list.addItem(li)
        if not self._unusual_rows:
            empty_li = QListWidgetItem('(No unusual R/X rows flagged; enter row numbers below)')
            empty_li.setFlags(Qt.ItemFlag.NoItemFlags)
            self.unusual_list.addItem(empty_li)
        excl_lay.addWidget(self.unusual_list)

        row_form = QFormLayout()
        self.rows_edit = QLineEdit(excl_page)
        self.rows_edit.setPlaceholderText('e.g. 2, 7 or 10:12 (1-based worksheet rows)')
        row_form.addRow('Additional Rows (1-based):', self.rows_edit)
        excl_lay.addLayout(row_form)
        self.stack.addWidget(excl_page)

        # Page 1: Model structure / term reduction
        struct_page = QWidget(self.stack)
        struct_lay = QVBoxLayout(struct_page)
        struct_lay.setContentsMargins(0, 0, 0, 0)
        struct_lbl = QLabel('Select higher-order terms or predictors to drop in the scenario:')
        struct_lbl.setWordWrap(True)
        struct_lay.addWidget(struct_lbl)

        self.terms_list = QListWidget(struct_page)
        self.terms_list.setMaximumHeight(165)
        if self._is_factorial:
            self._term_items = _factorial_term_items(res, params)
        else:
            self._term_items = _regression_predictor_terms(source, params, res)
        for item_info in self._term_items:
            li = QListWidgetItem(item_info['label'])
            li.setData(Qt.ItemDataRole.UserRole, item_info)
            li.setFlags(li.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            li.setCheckState(Qt.CheckState.Unchecked)
            self.terms_list.addItem(li)
        if not self._term_items:
            empty_ti = QListWidgetItem('(No removable terms or predictors available)')
            empty_ti.setFlags(Qt.ItemFlag.NoItemFlags)
            self.terms_list.addItem(empty_ti)
        struct_lay.addWidget(self.terms_list)

        self.chk_toggle_blocks = QCheckBox(struct_page)
        if self._is_factorial and int(res.get('blocks', 1) or 1) > 1:
            cur_blk = bool(res.get('include_blocks', False))
            self.chk_toggle_blocks.setText(
                f"Toggle Blocks term (currently {'Included' if cur_blk else 'Excluded'})"
            )
            self.chk_toggle_blocks.setVisible(True)
        else:
            self.chk_toggle_blocks.setVisible(False)
        struct_lay.addWidget(self.chk_toggle_blocks)
        self.stack.addWidget(struct_page)

        layout.addWidget(self.stack)
        self.mode_combo.currentIndexChanged.connect(self.stack.setCurrentIndex)

        self.error = AutoErrorLabel(self)
        layout.addWidget(self.error)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        clamp_dialog_to_screen(self, 580, 480, min_w=480, min_h=360)

    def _selected_rows(self) -> list[int]:
        rows: set[int] = set()
        for i in range(self.unusual_list.count()):
            it = self.unusual_list.item(i)
            r = it.data(Qt.ItemDataRole.UserRole)
            if isinstance(r, int) and it.checkState() == Qt.CheckState.Checked:
                rows.add(r)
        txt = self.rows_edit.text().strip()
        if txt:
            rows.update(_parse_row_spec(txt, self.window.presenter.result_worksheet(self.baseline).row_count))
        return sorted(rows)

    def validate(self):
        try:
            mode = self.mode_combo.currentData()
            if mode == 'exclude_rows':
                rows = self._selected_rows()
                if self._is_factorial:
                    entry = self.window.presenter.factorial_sensitivity(
                        self.baseline, 'exclude_rows', exclude_rows_spec=rows,
                    )
                else:
                    entry = self.window.presenter.regression_sensitivity(
                        self.baseline, 'exclude_rows', exclude_rows_spec=rows,
                    )
            else:
                drop_terms = []
                drop_predictors = []
                for i in range(self.terms_list.count()):
                    it = self.terms_list.item(i)
                    info = it.data(Qt.ItemDataRole.UserRole)
                    if not isinstance(info, dict) or it.checkState() != Qt.CheckState.Checked:
                        continue
                    if self._is_factorial:
                        drop_terms.append(info['term'])
                    elif info.get('kind') == 'term':
                        drop_terms.append(info['term'])
                    elif info.get('kind') == 'predictor':
                        drop_predictors.append(info['index'])

                if self._is_factorial:
                    entry = self.window.presenter.factorial_sensitivity(
                        self.baseline,
                        'model_structure',
                        drop_terms=drop_terms,
                        toggle_blocks=self.chk_toggle_blocks.isChecked(),
                    )
                else:
                    entry = self.window.presenter.regression_sensitivity(
                        self.baseline,
                        'model_structure',
                        drop_terms=drop_terms,
                        drop_predictors=drop_predictors,
                    )
            self.entry = entry
            self.window.refresh()
            self.window.show_result(entry, target_tab='Report')
        except (ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
            self.error.setText(str(exc))
            return
        self.accept()
