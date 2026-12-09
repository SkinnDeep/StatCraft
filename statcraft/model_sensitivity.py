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


def detect_oneway_unusual_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Identify unusual response observations (|Std Resid| > 2) in a stacked One-Way ANOVA result."""
    raw_pairs = result.get('raw_pairs') or []
    fits = result.get('fits') or []
    residuals = result.get('residuals') or []
    s_pooled = result.get('s_pooled')
    if not raw_pairs or s_pooled is None or not math.isfinite(float(s_pooled)) or float(s_pooled) <= 0:
        return []
    sp = float(s_pooled)
    flagged: list[dict[str, Any]] = []
    for (y_v, lvl, r0), fit_v, res_v in zip(raw_pairs, fits, residuals):
        sres = float(res_v) / sp
        if abs(sres) > 2.0:
            flagged.append({
                'row': int(r0) + 1,
                'group': str(lvl),
                'y': float(y_v),
                'fit': float(fit_v),
                'residual': float(res_v),
                'std_resid': sres,
                'flags': 'R',
            })
    return flagged


def _oneway_f_and_p(res: dict[str, Any]) -> tuple[float | None, float | None]:
    opts = res.get('options') or {}
    if not opts.get('assume_equal_variances', True) and isinstance(res.get('welch_anova'), dict):
        w = res['welch_anova']
        return float(w['f']), float(w['p_value'])
    at = res.get('anova_table') or {}
    f_v = at.get('f_value')
    p_v = at.get('p_value')
    return (float(f_v) if f_v is not None else None), (float(p_v) if p_v is not None else None)


def _build_oneway_conclusions(base_res: dict[str, Any], scen_res: dict[str, Any]) -> list[dict[str, str]]:
    alpha = 1.0 - float((base_res.get('options') or {}).get('confidence', 0.95) or 0.95)
    n0 = sum(int(m.get('n', 0)) for m in (base_res.get('means') or []))
    n1 = sum(int(m.get('n', 0)) for m in (scen_res.get('means') or []))

    ms0 = base_res.get('model_summary') or {}
    ms1 = scen_res.get('model_summary') or {}
    s0 = float(ms0.get('s', 0.0) or 0.0)
    s1 = float(ms1.get('s', 0.0) or 0.0)
    r2_0 = float(ms0.get('r_sq', 0.0) or 0.0)
    r2_1 = float(ms1.get('r_sq', 0.0) or 0.0)

    f0, p0 = _oneway_f_and_p(base_res)
    f1, p1 = _oneway_f_and_p(scen_res)
    sig0 = (p0 is not None and p0 < alpha)
    sig1 = (p1 is not None and p1 < alpha)

    return [
        {
            'criterion': 'Observations (N)',
            'baseline': str(n0),
            'scenario': str(n1),
            'status': 'Held' if n0 == n1 else 'Changed',
        },
        {
            'criterion': 'Pooled StDev (S)',
            'baseline': f'{s0:.4g}',
            'scenario': f'{s1:.4g}',
            'status': 'Held' if math.isclose(s0, s1, rel_tol=0.10, abs_tol=1e-6) else 'Changed',
        },
        {
            'criterion': 'R-sq (%)',
            'baseline': f'{r2_0:.2f}%',
            'scenario': f'{r2_1:.2f}%',
            'status': 'Held' if abs(r2_0 - r2_1) < 2.0 else 'Changed',
        },
        {
            'criterion': 'F-Value',
            'baseline': f'{f0:.4g}' if f0 is not None and math.isfinite(f0) else '*',
            'scenario': f'{f1:.4g}' if f1 is not None and math.isfinite(f1) else '*',
            'status': 'Held' if (f0 is not None and f1 is not None and math.isfinite(f0) and math.isfinite(f1) and math.isclose(f0, f1, rel_tol=0.10, abs_tol=1e-6)) else 'Changed',
        },
        {
            'criterion': f'Factor Significance (alpha={alpha:g})',
            'baseline': f"{'Significant' if sig0 else 'Not sig.'} (p={p0:.4g})" if p0 is not None else '*',
            'scenario': f"{'Significant' if sig1 else 'Not sig.'} (p={p1:.4g})" if p1 is not None else '*',
            'status': 'Held' if sig0 == sig1 else 'Changed',
        },
    ]


def run_oneway_sensitivity(
    presenter,
    baseline_entry: dict[str, Any],
    mode: str,
    exclude_rows_spec: Any = None,
    drop_level: str | None = None,
) -> dict[str, Any]:
    """Run a sensitivity branch on a saved One-Way ANOVA result."""
    if not isinstance(baseline_entry, dict) or baseline_entry.get('recipe', {}).get('action') != 'oneway_anova':
        raise ValueError('Select a saved One-Way ANOVA result as the sensitivity baseline.')
    baseline = baseline_entry
    if presenter.result_stale(baseline) is not False:
        raise ValueError('Rerun the baseline One-Way ANOVA on its source worksheet before branching.')

    source = presenter.result_worksheet(baseline)
    params = copy.deepcopy(baseline['recipe']['parameters'])
    orig_res = baseline['result']
    opts = copy.deepcopy(params.get('options') or orig_res.get('options') or {})
    stacked = bool(params.get('stacked', True))

    if mode == 'variance_assumption':
        new_eq = not bool(opts.get('assume_equal_variances', True))
        opts['assume_equal_variances'] = new_eq
        if stacked:
            entry = _with_source_worksheet(
                presenter, source,
                lambda: presenter.oneway_anova(params['response_index'], params['factor_index'], options=opts),
            )
        else:
            entry = _with_source_worksheet(
                presenter, source,
                lambda: presenter.oneway_anova_unstacked(params['response_indices'], options=opts),
            )
        desc = 'Variance assumption: ' + ('Equal variances assumed' if new_eq else 'Welch (unequal variances)')
        entry['title'] = f"Sensitivity (Variance Assumption): {orig_res.get('response_name', 'One-Way ANOVA')}"
    elif mode == 'exclude_rows':
        if not stacked:
            raise ValueError('Row-by-row exclusion applies to stacked One-Way ANOVA.')
        rows = _parse_row_spec(exclude_rows_spec, source.row_count)
        if not rows:
            raise ValueError('Specify at least one 1-based worksheet row to exclude.')
        merged = sorted({*(int(r) for r in (opts.get('exclude_rows') or [])), *rows})
        opts['exclude_rows'] = merged
        entry = _with_source_worksheet(
            presenter, source,
            lambda: presenter.oneway_anova(params['response_index'], params['factor_index'], options=opts),
        )
        desc = f"Exclude rows ({', '.join(str(r) for r in merged)})"
        entry['title'] = f"Sensitivity (Exclude Rows): {orig_res.get('response_name', 'One-Way ANOVA')}"
    elif mode == 'drop_level':
        levels = [str(m['level']) for m in (orig_res.get('means') or [])]
        if len(levels) < 3:
            raise ValueError('Dropping a factor level requires at least 3 factor levels in the baseline.')
        if not drop_level or str(drop_level).strip() not in levels:
            raise ValueError('Choose a valid factor level from the baseline study to drop.')
        lvl_s = str(drop_level).strip()
        if stacked:
            excl_lvls = [*(str(x) for x in (opts.get('exclude_levels') or [])), lvl_s]
            opts['exclude_levels'] = list(dict.fromkeys(excl_lvls))
            entry = _with_source_worksheet(
                presenter, source,
                lambda: presenter.oneway_anova(params['response_index'], params['factor_index'], options=opts),
            )
        else:
            r_indices = list(params.get('response_indices') or [])
            drop_idx = next(
                (i for i in r_indices if (source.columns[i].name or f'C{i + 1}') == lvl_s),
                None,
            )
            if drop_idx is None:
                raise ValueError(f'Level column {lvl_s!r} was not found.')
            kept = [i for i in r_indices if i != drop_idx]
            entry = _with_source_worksheet(
                presenter, source,
                lambda: presenter.oneway_anova_unstacked(kept, options=opts),
            )
        desc = f'Drop level: {lvl_s}'
        entry['title'] = f"Sensitivity (Drop {lvl_s}): {orig_res.get('response_name', 'One-Way ANOVA')}"
    else:
        raise ValueError("One-Way ANOVA sensitivity mode must be 'variance_assumption', 'exclude_rows', or 'drop_level'.")

    entry['result']['sensitivity'] = {
        'kind': 'oneway_sensitivity',
        'mode': mode,
        'baseline_title': baseline['title'],
        'baseline_id': baseline.get('entry_id'),
        'scenario_description': desc,
        'conclusions': _build_oneway_conclusions(orig_res, entry['result']),
    }
    return entry


def _rsm_term_items(res: dict[str, Any]) -> list[dict[str, Any]]:
    terms = res.get('surface_terms') or res.get('terms') or []
    anova_terms = res.get('anova_terms') or []
    items: list[dict[str, Any]] = []
    for idx, t in enumerate(terms):
        if isinstance(t, list) and len(t) > 1:
            label = (
                anova_terms[idx]['source']
                if idx < len(anova_terms) and isinstance(anova_terms[idx], dict)
                else '*'.join(f'F{i + 1}' for i in t)
            )
            items.append({'label': str(label), 'term': list(t), 'kind': 'term'})
    return items


def _build_rsm_conclusions(base_res: dict[str, Any], scen_res: dict[str, Any]) -> list[dict[str, str]]:
    alpha = _model_alpha(base_res)
    conclusions = _build_regression_conclusions(base_res, scen_res)
    lof0 = (base_res.get('lack_of_fit') or {}).get('p_value')
    lof1 = (scen_res.get('lack_of_fit') or {}).get('p_value')
    if lof0 is not None or lof1 is not None:
        s0 = f'{float(lof0):.4g}' if lof0 is not None else '*'
        s1 = f'{float(lof1):.4g}' if lof1 is not None else '*'
        held = (
            (lof0 is not None and lof1 is not None and (float(lof0) < alpha) == (float(lof1) < alpha))
            or (lof0 is None and lof1 is None)
        )
        conclusions.append({
            'criterion': 'Lack-of-Fit P-Value',
            'baseline': s0,
            'scenario': s1,
            'status': 'Held' if held else 'Changed',
        })
    return conclusions


def run_rsm_sensitivity(
    presenter,
    baseline: dict[str, Any],
    mode: str = 'exclude_rows',
    *,
    exclude_rows_spec: str | list[int] | None = None,
    drop_terms: list[Any] | None = None,
) -> dict[str, Any]:
    """Run sensitivity branching for Response Surface Regression (exclude rows or drop higher-order terms)."""
    recipe = baseline.get('recipe', {})
    if recipe.get('action') != 'analyze_response_surface':
        raise ValueError('Select a Response Surface Regression result to run RSM sensitivity.')
    if presenter.result_stale(baseline) is not False:
        raise ValueError('Rerun the baseline Response Surface Regression on its source worksheet first.')

    params = copy.deepcopy(recipe['parameters'])
    orig_res = baseline['result']
    source = presenter.result_worksheet(baseline)
    n_rows = source.row_count

    if mode == 'exclude_rows':
        parsed = _parse_row_spec(exclude_rows_spec, n_rows)
        existing = list(params.get('exclude_rows') or [])
        merged = sorted(set(existing) | set(parsed))
        if not merged or merged == sorted(existing):
            raise ValueError('Specify at least one new worksheet row (1-based) to exclude.')
        scen_params = dict(params)
        scen_params['exclude_rows'] = merged
        entry = _with_source_worksheet(
            presenter, source,
            lambda: presenter.analyze_response_surface(**scen_params),
        )
        desc = f"Exclude row(s): {', '.join(map(str, parsed or merged))}"
        entry['title'] = f"Sensitivity (Exclude Rows): {orig_res.get('response_name', 'RSM')}"
    elif mode == 'model_structure':
        base_terms = [list(t) for t in (orig_res.get('surface_terms') or orig_res.get('terms') or [])]
        drop_tuples = {tuple(t) for t in (drop_terms or []) if isinstance(t, (list, tuple)) and len(t) > 1}
        if not drop_tuples:
            raise ValueError('Select at least one quadratic or interaction term to drop.')
        kept_terms = [t for t in base_terms if not (len(t) > 1 and tuple(t) in drop_tuples)]
        if len(kept_terms) == len(base_terms):
            raise ValueError('Selected higher-order terms were not found in the baseline RSM model.')
        scen_params = dict(params)
        scen_params['terms'] = kept_terms
        entry = _with_source_worksheet(
            presenter, source,
            lambda: presenter.analyze_response_surface(**scen_params),
        )
        desc = f"Drop {len(base_terms) - len(kept_terms)} higher-order term(s)"
        entry['title'] = f"Sensitivity (Model Structure): {orig_res.get('response_name', 'RSM')}"
    else:
        raise ValueError("RSM sensitivity mode must be 'exclude_rows' or 'model_structure'.")

    entry['result']['sensitivity'] = {
        'kind': 'rsm_sensitivity',
        'mode': mode,
        'baseline_title': baseline['title'],
        'baseline_id': baseline.get('entry_id'),
        'scenario_description': desc,
        'excluded_rows': list(entry['result'].get('excluded_rows', [])),
        'conclusions': _build_rsm_conclusions(orig_res, entry['result']),
    }
    return entry


def detect_twoway_unusual_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Identify unusual response observations (|Std Resid| > 2) from a Two-Way ANOVA model trace."""
    trace = result.get('model_trace') or {}
    flagged: list[dict[str, Any]] = []
    for obs in trace.get('observations') or []:
        sres = obs.get('std_residual')
        if sres is not None and math.isfinite(float(sres)) and abs(float(sres)) > 2.0:
            flagged.append({
                'row': int(obs['row']),
                'group': obs.get('group', ''),
                'y': float(obs['y']),
                'fit': float(obs['fit']),
                'residual': float(obs['residual']),
                'std_resid': float(sres),
                'flags': 'R',
            })
    return flagged


def _build_twoway_conclusions(base_res: dict[str, Any], scen_res: dict[str, Any]) -> list[dict[str, str]]:
    alpha = _model_alpha(base_res)
    n0 = int(base_res.get('count', 0))
    n1 = int(scen_res.get('count', 0))
    s0 = float(base_res.get('s', 0.0) or 0.0)
    s1 = float(scen_res.get('s', 0.0) or 0.0)
    r2_0, r2a_0 = _r_sq_values(base_res)
    r2_1, r2a_1 = _r_sq_values(scen_res)
    conclusions = [
        {'criterion': 'Observations (N)', 'baseline': str(n0), 'scenario': str(n1), 'status': 'Held' if n0 == n1 else 'Changed'},
        {'criterion': 'Residual Std. Error (S)', 'baseline': f'{s0:.4g}', 'scenario': f'{s1:.4g}', 'status': 'Held' if math.isclose(s0, s1, rel_tol=0.10, abs_tol=1e-6) else 'Changed'},
        {'criterion': 'R-sq(adj) (%)', 'baseline': f'{r2a_0:.2f}%', 'scenario': f'{r2a_1:.2f}%', 'status': 'Held' if abs(r2a_1 - r2a_0) <= 5.0 else 'Changed'},
    ]
    for label, key in ((base_res.get('factor_a_name', 'Factor A'), 'p_a'), (base_res.get('factor_b_name', 'Factor B'), 'p_b'), ('Interaction', 'p_ab')):
        p0 = base_res.get(key)
        p1 = scen_res.get(key)
        if p0 is not None or p1 is not None:
            s_p0 = f'{float(p0):.4g}' if p0 is not None else 'Omitted'
            s_p1 = f'{float(p1):.4g}' if p1 is not None else 'Omitted'
            held = (p0 is not None and p1 is not None and (float(p0) < alpha) == (float(p1) < alpha)) or (p0 is None and p1 is None)
            conclusions.append({'criterion': f'{label} P-Value', 'baseline': s_p0, 'scenario': s_p1, 'status': 'Held' if held else 'Changed'})
    return conclusions


def run_twoway_sensitivity(
    presenter,
    baseline: dict[str, Any],
    mode: str = 'interaction_mode',
    *,
    exclude_rows_spec: str | list[int] | None = None,
) -> dict[str, Any]:
    """Run sensitivity branching for Two-Way ANOVA (additive vs interaction, or exclude rows)."""
    recipe = baseline.get('recipe', {})
    if recipe.get('action') != 'twoway_anova':
        raise ValueError('Select a Two-Way ANOVA result to run sensitivity.')
    if presenter.result_stale(baseline) is not False:
        raise ValueError('Rerun the baseline Two-Way ANOVA on its source worksheet first.')

    params = copy.deepcopy(recipe['parameters'])
    orig_res = baseline['result']
    source = presenter.result_worksheet(baseline)
    n_rows = source.row_count

    if mode == 'interaction_mode':
        new_inter = not bool(params.get('fit_interaction', True))
        scen_params = dict(params)
        scen_params['fit_interaction'] = new_inter
        entry = _with_source_worksheet(presenter, source, lambda: presenter.twoway_anova(**scen_params))
        desc = 'Include interaction' if new_inter else 'Additive (no interaction)'
        entry['title'] = f"Sensitivity ({'Interaction' if new_inter else 'Additive'}): {orig_res.get('response_name', 'Two-Way ANOVA')}"
    elif mode == 'exclude_rows':
        parsed = _parse_row_spec(exclude_rows_spec, n_rows)
        existing = list(params.get('exclude_rows') or [])
        merged = sorted(set(existing) | set(parsed))
        if not merged or merged == sorted(existing):
            raise ValueError('Specify at least one new worksheet row (1-based) to exclude.')
        scen_params = dict(params)
        scen_params['exclude_rows'] = merged
        entry = _with_source_worksheet(presenter, source, lambda: presenter.twoway_anova(**scen_params))
        desc = f"Exclude row(s): {', '.join(map(str, parsed or merged))}"
        entry['title'] = f"Sensitivity (Exclude Rows): {orig_res.get('response_name', 'Two-Way ANOVA')}"
    else:
        raise ValueError("Two-Way ANOVA sensitivity mode must be 'interaction_mode' or 'exclude_rows'.")

    entry['result']['sensitivity'] = {
        'kind': 'twoway_sensitivity',
        'mode': mode,
        'baseline_title': baseline['title'],
        'baseline_id': baseline.get('entry_id'),
        'scenario_description': desc,
        'excluded_rows': list(entry['result'].get('excluded_rows', [])),
        'conclusions': _build_twoway_conclusions(orig_res, entry['result']),
    }
    return entry


class ModelSensitivityDialog(QDialog):
    """Configure sensitivity branching for OLS Regression, Factorial DOE, or One-Way ANOVA."""

    def __init__(self, window, baseline_entry: dict[str, Any]):
        super().__init__(window)
        self.window = window
        self.baseline = baseline_entry
        self.entry = None
        self._action = baseline_entry.get('recipe', {}).get('action', '')
        self._is_factorial = self._action in ('analyze_factorial', 'analyze_factorial_terms')
        self._is_oneway = self._action == 'oneway_anova'
        self._is_rsm = self._action == 'analyze_response_surface'
        self._is_twoway = self._action == 'twoway_anova'
        self.setWindowTitle('Model Sensitivity Analysis')
        self.setStyleSheet(dialog_stylesheet(is_dark_active(window)))

        source = window.presenter.result_worksheet(baseline_entry)
        res = baseline_entry['result']
        params = baseline_entry['recipe']['parameters']
        if self._is_oneway:
            n_obs = sum(int(m.get('n', 0)) for m in (res.get('means') or []))
            s_val = float((res.get('model_summary') or {}).get('s', 0.0) or 0.0)
            r2a = float((res.get('model_summary') or {}).get('r_sq_adj', 0.0) or 0.0)
        elif self._is_twoway:
            n_obs = int(res.get('count', 0))
            s_val = float(res.get('s', 0.0) or 0.0)
            _, r2a = _r_sq_values(res)
        else:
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
        self.stack = QStackedWidget(self)
        self._page_map: dict[str, int] = {}

        if self._is_oneway:
            stacked = bool(params.get('stacked', True))
            cur_eq = bool((res.get('options') or {}).get('assume_equal_variances', True))
            var_page = QWidget(self.stack)
            var_lay = QVBoxLayout(var_page)
            var_lbl = QLabel(
                f"Current variance assumption: {'Equal variances' if cur_eq else 'Welch (unequal variances)'}.\n"
                f"Scenario will rerun using: {'Welch (unequal variances)' if cur_eq else 'Equal variances'}."
            )
            var_lbl.setWordWrap(True)
            var_lay.addWidget(var_lbl)
            self._page_map['variance_assumption'] = self.stack.addWidget(var_page)
            self.mode_combo.addItem('Variance Assumption (Equal vs Welch)', 'variance_assumption')

            if stacked:
                self._unusual_rows = detect_oneway_unusual_rows(res)
                excl_page = self._build_exclude_rows_page()
                self._page_map['exclude_rows'] = self.stack.addWidget(excl_page)
                self.mode_combo.addItem('Exclude Influential / Flagged Rows', 'exclude_rows')
            else:
                self._unusual_rows = []
                self.unusual_list = None
                self.rows_edit = None

            levels = [str(m['level']) for m in (res.get('means') or [])]
            if len(levels) >= 3:
                lvl_page = QWidget(self.stack)
                lvl_form = QFormLayout(lvl_page)
                self.level_combo = QComboBox(lvl_page)
                for lv in levels:
                    self.level_combo.addItem(lv, lv)
                lvl_form.addRow('Drop Factor Level:', self.level_combo)
                self._page_map['drop_level'] = self.stack.addWidget(lvl_page)
                self.mode_combo.addItem('Drop Factor Level', 'drop_level')
            else:
                self.level_combo = None
            self.terms_list = None
            self.chk_toggle_blocks = None
        elif self._is_twoway:
            cur_inter = bool(params.get('fit_interaction', True))
            inter_page = QWidget(self.stack)
            inter_lay = QVBoxLayout(inter_page)
            inter_lbl = QLabel(
                f"Current model: {'With Interaction (A × B)' if cur_inter else 'Additive (Main Effects Only)'}.\n"
                f"Scenario will rerun using: {'Additive (Main Effects Only)' if cur_inter else 'With Interaction (A × B)'}."
            )
            inter_lbl.setWordWrap(True)
            inter_lay.addWidget(inter_lbl)
            self._page_map['interaction_mode'] = self.stack.addWidget(inter_page)
            self.mode_combo.addItem('Interaction Term (With vs Additive)', 'interaction_mode')

            self._unusual_rows = detect_twoway_unusual_rows(res)
            excl_page = self._build_exclude_rows_page()
            self._page_map['exclude_rows'] = self.stack.addWidget(excl_page)
            self.mode_combo.addItem('Exclude Influential / Flagged Rows', 'exclude_rows')
            self.level_combo = None
            self.terms_list = None
            self.chk_toggle_blocks = None
        else:
            self.mode_combo.addItem('Exclude Influential / Flagged Rows', 'exclude_rows')
            self.mode_combo.addItem('Model Structure / Term Reduction', 'model_structure')
            self._unusual_rows = detect_unusual_rows(res)
            excl_page = self._build_exclude_rows_page()
            self._page_map['exclude_rows'] = self.stack.addWidget(excl_page)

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
            elif self._is_rsm:
                self._term_items = _rsm_term_items(res)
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
            self._page_map['model_structure'] = self.stack.addWidget(struct_page)
            self.level_combo = None

        form.addRow('Sensitivity Branch:', self.mode_combo)
        layout.addLayout(form)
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
        clamp_dialog_to_screen(self, 580, 480, min_w=480, min_h=360)

    def _build_exclude_rows_page(self) -> QWidget:
        excl_page = QWidget(self.stack)
        excl_lay = QVBoxLayout(excl_page)
        excl_lay.setContentsMargins(0, 0, 0, 0)
        lbl_unusual = QLabel('Detected Unusual Observations (R = large residual, X = high leverage):')
        lbl_unusual.setWordWrap(True)
        excl_lay.addWidget(lbl_unusual)
        self.unusual_list = QListWidget(excl_page)
        self.unusual_list.setMaximumHeight(150)
        for item_info in self._unusual_rows:
            if 'leverage' in item_info:
                txt = (
                    f"Row {item_info['row']}  [{item_info['flags']}]  "
                    f"Y={item_info['y']:.4g}, Fit={item_info['fit']:.4g}, "
                    f"SRES={item_info['std_resid']:.2f}, Hi={item_info['leverage']:.3f}"
                )
            else:
                txt = (
                    f"Row {item_info['row']} ({item_info.get('group', '')})  [{item_info['flags']}]  "
                    f"Y={item_info['y']:.4g}, Fit={item_info['fit']:.4g}, SRES={item_info['std_resid']:.2f}"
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
        return excl_page

    def _selected_rows(self) -> list[int]:
        rows: set[int] = set()
        if self.unusual_list is not None:
            for i in range(self.unusual_list.count()):
                it = self.unusual_list.item(i)
                r = it.data(Qt.ItemDataRole.UserRole)
                if isinstance(r, int) and it.checkState() == Qt.CheckState.Checked:
                    rows.add(r)
        if self.rows_edit is not None:
            txt = self.rows_edit.text().strip()
            if txt:
                rows.update(_parse_row_spec(txt, self.window.presenter.result_worksheet(self.baseline).row_count))
        return sorted(rows)

    def validate(self):
        try:
            mode = self.mode_combo.currentData()
            if self._is_oneway:
                if mode == 'variance_assumption':
                    entry = self.window.presenter.oneway_sensitivity(self.baseline, 'variance_assumption')
                elif mode == 'exclude_rows':
                    entry = self.window.presenter.oneway_sensitivity(
                        self.baseline, 'exclude_rows', exclude_rows_spec=self._selected_rows(),
                    )
                else:
                    entry = self.window.presenter.oneway_sensitivity(
                        self.baseline, 'drop_level', drop_level=self.level_combo.currentData(),
                    )
            elif self._is_twoway:
                if mode == 'interaction_mode':
                    entry = self.window.presenter.twoway_sensitivity(self.baseline, 'interaction_mode')
                else:
                    entry = self.window.presenter.twoway_sensitivity(
                        self.baseline, 'exclude_rows', exclude_rows_spec=self._selected_rows(),
                    )
            elif mode == 'exclude_rows':
                rows = self._selected_rows()
                if self._is_factorial:
                    entry = self.window.presenter.factorial_sensitivity(
                        self.baseline, 'exclude_rows', exclude_rows_spec=rows,
                    )
                elif self._is_rsm:
                    entry = self.window.presenter.rsm_sensitivity(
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
                    if self._is_factorial or self._is_rsm:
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
                elif self._is_rsm:
                    entry = self.window.presenter.rsm_sensitivity(
                        self.baseline,
                        'model_structure',
                        drop_terms=drop_terms,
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
