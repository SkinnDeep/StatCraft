"""Traceable Modeling Results (Workflow 4) for OLS Regression, Factorial DOE, and One-Way ANOVA."""
from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .dialog_theme import clamp_dialog_to_screen, dialog_stylesheet, is_dark_active
from .imr_trace import format_trace_fields


def _finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _json_scalar(val: Any) -> Any:
    if val is None or isinstance(val, (bool, str, int)):
        return val
    if isinstance(val, float):
        return val if math.isfinite(val) else None
    return str(val)


def _r_sq_pct(val: Any) -> float | None:
    f = _finite_float(val)
    if f is None:
        return None
    return f * 100.0 if f <= 1.0 else f


def _safe_cell(sheet, col_idx: int, row_idx0: int) -> Any:
    if not (0 <= col_idx < len(sheet.columns)):
        return None
    col = sheet.columns[col_idx]
    if not (0 <= row_idx0 < len(col.values)):
        return None
    return _json_scalar(col.values[row_idx0])


def build_model_trace(
    worksheet,
    action: str,
    parameters: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    """Capture an immutable observation-level provenance snapshot for modeling results."""
    ws_name = getattr(worksheet, 'name', 'Worksheet')
    n_ws_rows = getattr(worksheet, 'row_count', 0)
    excluded_set = {int(r) for r in (result.get('excluded_rows') or [])}

    if action == 'multiple_regression':
        model_family = 'regression'
        resp_idx = parameters.get('response_index')
        pred_indices = list(parameters.get('predictor_indices') or []) + list(parameters.get('categorical_indices') or [])
        pred_cols = [
            (idx, worksheet.columns[idx].name)
            for idx in pred_indices
            if 0 <= idx < len(worksheet.columns)
        ]
        row_indices = [int(r) for r in (result.get('row_indices') or [])]
        used_rows = {r + 1 for r in row_indices}
        fitted = result.get('fitted') or []
        residuals = result.get('residuals') or []
        std_resids = result.get('standardized_residuals') or []
        leverages = result.get('leverages') or []
        cooks = result.get('cooks_distance') or []
        p_params = max(1, len(result.get('coefficients') or []))
        n_obs = max(1, len(row_indices))
        h_crit = min(0.99, (2.0 * p_params) / n_obs) if n_obs > p_params else 1.0

        observations: list[dict[str, Any]] = []
        for k, r0 in enumerate(row_indices):
            fit_v = _finite_float(fitted[k] if k < len(fitted) else None)
            res_v = _finite_float(residuals[k] if k < len(residuals) else None)
            y_v = _finite_float(_safe_cell(worksheet, resp_idx, r0)) if resp_idx is not None else None
            if y_v is None and fit_v is not None and res_v is not None:
                y_v = _finite_float(fit_v + res_v)
            sres_v = _finite_float(std_resids[k] if k < len(std_resids) else None)
            lev_v = _finite_float(leverages[k] if k < len(leverages) else None)
            ck_v = _finite_float(cooks[k] if k < len(cooks) else None)
            if ck_v is None and sres_v is not None and lev_v is not None:
                ck_v = _finite_float(((sres_v ** 2) / p_params) * (lev_v / max(1e-12, 1.0 - lev_v)))

            flags = []
            if sres_v is not None and abs(sres_v) > 2.0:
                flags.append('R')
            if lev_v is not None and n_obs > p_params and lev_v > h_crit:
                flags.append('X')

            observations.append({
                'id': f'Row {r0 + 1}',
                'row': r0 + 1,
                'y': y_v,
                'fit': fit_v,
                'residual': res_v,
                'std_residual': sres_v,
                'leverage': lev_v,
                'cooks_d': ck_v,
                'flags': ', '.join(flags),
                'inputs': {name: _safe_cell(worksheet, idx, r0) for idx, name in pred_cols},
            })

        omitted_rows = [
            {
                'row': r1,
                'reason': 'Excluded by sensitivity' if r1 in excluded_set else 'Missing response or predictor',
            }
            for r1 in range(1, n_ws_rows + 1)
            if r1 not in used_rows
        ]
        resp_name_val = result.get('response_name') or (
            worksheet.columns[resp_idx].name
            if isinstance(resp_idx, int) and 0 <= resp_idx < len(worksheet.columns)
            else ''
        )
        settings = {
            'response': resp_name_val,
            'predictors': ', '.join(name for _, name in pred_cols) or 'None',
            'confidence': result.get('confidence', parameters.get('confidence', 0.95)),
            'categorical_coding': result.get('categorical_coding_scheme', 'None'),
            'excluded_rows': sorted(excluded_set),
        }
        summary = {
            'n_analyzed': len(observations),
            'n_omitted': len(omitted_rows),
            's': _finite_float(result.get('residual_stdev')),
            'r_sq': _r_sq_pct(result.get('r_squared')),
            'r_sq_adj': _r_sq_pct(result.get('adjusted_r_squared')),
            'f_value': _finite_float(result.get('f')),
            'p_value': _finite_float(result.get('p_value')),
        }

    elif action in ('analyze_factorial', 'analyze_factorial_terms'):
        model_family = 'factorial'
        resp_idx = parameters.get('response_index')
        factor_indices = list(parameters.get('factor_indices') or [])
        factor_coding = result.get('factor_coding') or []
        factor_names = [
            fc.get('name') or (worksheet.columns[idx].name if 0 <= idx < len(worksheet.columns) else f'F{i + 1}')
            for i, (idx, fc) in enumerate(zip(factor_indices, factor_coding))
        ]
        if len(factor_names) < len(factor_indices):
            factor_names = [
                worksheet.columns[idx].name if 0 <= idx < len(worksheet.columns) else f'F{i + 1}'
                for i, idx in enumerate(factor_indices)
            ]

        row_indices = [int(r) for r in (result.get('row_indices') or [])]
        used_rows = {r + 1 for r in row_indices}
        fitted = result.get('fitted') or []
        residuals = result.get('residuals') or []
        std_resids = result.get('standardized_residuals') or []
        leverages = result.get('leverages') or []
        cooks = result.get('cooks_distance') or []
        coded_factors = result.get('coded_factors') or []
        p_params = max(1, len(result.get('coefficients') or []))
        n_obs = max(1, len(row_indices))
        h_crit = min(0.99, (2.0 * p_params) / n_obs) if n_obs > p_params else 1.0

        observations = []
        for k, r0 in enumerate(row_indices):
            fit_v = _finite_float(fitted[k] if k < len(fitted) else None)
            res_v = _finite_float(residuals[k] if k < len(residuals) else None)
            y_v = _finite_float(_safe_cell(worksheet, resp_idx, r0)) if resp_idx is not None else None
            if y_v is None and fit_v is not None and res_v is not None:
                y_v = _finite_float(fit_v + res_v)
            sres_v = _finite_float(std_resids[k] if k < len(std_resids) else None)
            lev_v = _finite_float(leverages[k] if k < len(leverages) else None)
            ck_v = _finite_float(cooks[k] if k < len(cooks) else None)
            if ck_v is None and sres_v is not None and lev_v is not None:
                ck_v = _finite_float(((sres_v ** 2) / p_params) * (lev_v / max(1e-12, 1.0 - lev_v)))

            flags = []
            if sres_v is not None and abs(sres_v) > 2.0:
                flags.append('R')
            if lev_v is not None and n_obs > p_params and lev_v > h_crit:
                flags.append('X')

            inputs = {
                name: _safe_cell(worksheet, idx, r0)
                for idx, name in zip(factor_indices, factor_names)
            }
            coded_map = {}
            if k < len(coded_factors) and isinstance(coded_factors[k], (list, tuple)):
                coded_map = {
                    name: _json_scalar(val)
                    for name, val in zip(factor_names, coded_factors[k])
                }

            observations.append({
                'id': f'Row {r0 + 1}',
                'row': r0 + 1,
                'y': y_v,
                'fit': fit_v,
                'residual': res_v,
                'std_residual': sres_v,
                'leverage': lev_v,
                'cooks_d': ck_v,
                'flags': ', '.join(flags),
                'inputs': inputs,
                'coded': coded_map,
            })

        omitted_rows = [
            {
                'row': r1,
                'reason': 'Excluded by sensitivity' if r1 in excluded_set else 'Missing response or factor level',
            }
            for r1 in range(1, n_ws_rows + 1)
            if r1 not in used_rows
        ]
        settings = {
            'response': result.get('response_name', ''),
            'factors': ', '.join(factor_names) or 'None',
            'terms': ', '.join(result.get('terms') or []) or 'None',
            'blocks_included': bool(result.get('include_blocks', False)),
            'confidence': result.get('confidence', parameters.get('confidence', 0.95)),
            'excluded_rows': sorted(excluded_set),
        }
        summary = {
            'n_analyzed': len(observations),
            'n_omitted': len(omitted_rows),
            's': _finite_float(result.get('residual_standard_error', result.get('residual_stdev'))),
            'r_sq': _r_sq_pct(result.get('r_squared')),
            'r_sq_adj': _r_sq_pct(result.get('adjusted_r_squared')),
            'f_value': _finite_float(result.get('f')),
            'p_value': _finite_float(result.get('p_value')),
        }

    elif action == 'oneway_anova':
        model_family = 'oneway_anova'
        raw_pairs = result.get('raw_pairs') or []
        fits = result.get('fits') or []
        residuals = result.get('residuals') or []
        means_by_level = {
            str(m['level']): m for m in (result.get('means') or [])
        }
        src = result.get('source_info') or {}
        stacked = bool(src.get('stacked', True))
        factor_name = result.get('factor_name', 'Factor')
        resp_name = result.get('response_name', 'Response')
        ms_error = _finite_float((result.get('anova_table') or {}).get('ms_error'))
        s_pooled = _finite_float(result.get('s_pooled'))

        observations = []
        used_rows = set()
        for k, pair in enumerate(raw_pairs):
            y_raw, lvl, r0 = pair
            r1 = int(r0) + 1
            used_rows.add(r1)
            fit_v = _finite_float(fits[k] if k < len(fits) else None)
            res_v = _finite_float(residuals[k] if k < len(residuals) else None)
            lvl_str = str(lvl)
            grp = means_by_level.get(lvl_str, {})
            std_res_v = (
                _finite_float(res_v / s_pooled)
                if (res_v is not None and s_pooled is not None and s_pooled > 0)
                else None
            )
            flags = 'R' if (std_res_v is not None and abs(std_res_v) > 2.0) else ''
            obs_id = f'Row {r1}' if stacked else f'Row {r1} ({lvl_str})'
            observations.append({
                'id': obs_id,
                'row': r1,
                'y': _finite_float(y_raw),
                'fit': fit_v,
                'residual': res_v,
                'std_residual': std_res_v,
                'flags': flags,
                'group': lvl_str,
                'group_n': grp.get('n'),
                'group_mean': _finite_float(grp.get('mean')),
                'group_stdev': _finite_float(grp.get('stdev')),
                'inputs': {factor_name: lvl_str},
            })

        omitted_rows = (
            [
                {'row': r1, 'reason': 'Missing response or factor level'}
                for r1 in range(1, n_ws_rows + 1)
                if r1 not in used_rows
            ]
            if stacked
            else []
        )
        opts = result.get('options') or {}
        anova_tbl = result.get('anova_table') or {}
        mod_sum = result.get('model_summary') or {}
        settings = {
            'response': resp_name,
            'factor': factor_name,
            'layout': 'Stacked' if stacked else 'Unstacked columns',
            'assume_equal_variances': bool(opts.get('assume_equal_variances', True)),
            'confidence': opts.get('confidence', 0.95),
        }
        summary = {
            'n_analyzed': len(observations),
            'n_omitted': len(omitted_rows),
            's': _finite_float(mod_sum.get('s')),
            'r_sq': _finite_float(mod_sum.get('r_sq')),
            'r_sq_adj': _finite_float(mod_sum.get('r_sq_adj')),
            'f_value': _finite_float(anova_tbl.get('f_value')),
            'p_value': _finite_float(anova_tbl.get('p_value')),
            'ms_error': ms_error,
        }
    elif action == 'analyze_response_surface':
        model_family = 'response_surface'
        resp_idx = parameters.get('response_index')
        factor_indices = list(parameters.get('factor_indices') or [])
        block_idx = parameters.get('block_index')
        codes = result.get('surface_coding_information') or result.get('coding_information') or []
        factor_cols = [
            (
                idx,
                worksheet.columns[idx].name if 0 <= idx < len(worksheet.columns) else f'X{i + 1}',
                codes[i] if i < len(codes) and isinstance(codes[i], dict) else None,
            )
            for i, idx in enumerate(factor_indices)
        ]
        row_indices = [int(r) for r in (result.get('row_indices') or [])]
        used_rows = {r + 1 for r in row_indices}
        fitted = result.get('fitted') or []
        residuals = result.get('residuals') or []
        std_resids = result.get('standardized_residuals') or []
        leverages = result.get('leverages') or []
        cooks = result.get('cooks_distance') or []
        p_params = max(1, len(result.get('coefficients') or []))
        n_obs = max(1, len(row_indices))
        h_crit = min(0.99, (3.0 * p_params) / n_obs) if n_obs > p_params else 1.0

        observations = []
        for k, r0 in enumerate(row_indices):
            fit_v = _finite_float(fitted[k] if k < len(fitted) else None)
            res_v = _finite_float(residuals[k] if k < len(residuals) else None)
            y_v = _finite_float(_safe_cell(worksheet, resp_idx, r0)) if resp_idx is not None else None
            if y_v is None and fit_v is not None and res_v is not None:
                y_v = _finite_float(fit_v + res_v)
            sres_v = _finite_float(std_resids[k] if k < len(std_resids) else None)
            lev_v = _finite_float(leverages[k] if k < len(leverages) else None)
            ck_v = _finite_float(cooks[k] if k < len(cooks) else None)
            if ck_v is None and sres_v is not None and lev_v is not None:
                ck_v = _finite_float(((sres_v ** 2) / p_params) * (lev_v / max(1e-12, 1.0 - lev_v)))
            flags = []
            if sres_v is not None and abs(sres_v) > 2.0:
                flags.append('R')
            if lev_v is not None and n_obs > p_params and lev_v > h_crit:
                flags.append('X')
            inputs: dict[str, Any] = {}
            coded: dict[str, Any] = {}
            for idx, name, fc in factor_cols:
                val = _safe_cell(worksheet, idx, r0)
                inputs[name] = val
                if fc and val is not None and fc.get('half_range'):
                    try:
                        c_val = (float(val) - float(fc['center'])) / float(fc['half_range'])
                        coded[name] = round(c_val, 4)
                    except (TypeError, ValueError, ZeroDivisionError):
                        pass
            if isinstance(block_idx, int) and 0 <= block_idx < len(worksheet.columns):
                inputs[worksheet.columns[block_idx].name] = _safe_cell(worksheet, block_idx, r0)
            observations.append({
                'id': f'Row {r0 + 1}',
                'row': r0 + 1,
                'y': y_v,
                'fit': fit_v,
                'residual': res_v,
                'std_residual': sres_v,
                'leverage': lev_v,
                'cooks_d': ck_v,
                'flags': ', '.join(flags),
                'inputs': inputs,
                'coded': coded,
            })

        omitted_rows = [
            {
                'row': r1,
                'reason': 'Excluded by sensitivity' if r1 in excluded_set else 'Missing response, factor, or block',
            }
            for r1 in range(1, n_ws_rows + 1)
            if r1 not in used_rows
        ]
        lof = result.get('lack_of_fit') or {}
        settings = {
            'response': result.get('response_name', ''),
            'factors': ', '.join(name for _, name, _ in factor_cols),
            'terms': ', '.join(t.get('source', '') for t in (result.get('anova_terms') or [])) or 'Quadratic RSM',
            'confidence': result.get('confidence', 0.95),
            'excluded_rows': sorted(excluded_set),
        }
        summary = {
            'n_analyzed': len(observations),
            'n_omitted': len(omitted_rows),
            's': _finite_float(result.get('residual_stdev')),
            'r_sq': _r_sq_pct(result.get('r_squared')),
            'r_sq_adj': _r_sq_pct(result.get('adjusted_r_squared')),
            'f_value': _finite_float(result.get('f')),
            'p_value': _finite_float(result.get('p_value')),
            'lof_p_value': _finite_float(lof.get('p_value')),
        }

    elif action == 'twoway_anova':
        model_family = 'twoway_anova'
        resp_idx = parameters.get('response_index')
        a_idx = parameters.get('factor_a_index')
        b_idx = parameters.get('factor_b_index')
        fit_interaction = bool(result.get('fit_interaction', True))
        fa_name = result.get('factor_a_name') or (
            worksheet.columns[a_idx].name if isinstance(a_idx, int) and 0 <= a_idx < len(worksheet.columns) else 'Factor A'
        )
        fb_name = result.get('factor_b_name') or (
            worksheet.columns[b_idx].name if isinstance(b_idx, int) and 0 <= b_idx < len(worksheet.columns) else 'Factor B'
        )
        grand_mean = _finite_float(result.get('grand_mean')) or 0.0
        a_means = {str(s['level']): _finite_float(s.get('mean')) for s in (result.get('factor_a_stats') or [])}
        b_means = {str(s['level']): _finite_float(s.get('mean')) for s in (result.get('factor_b_stats') or [])}
        cell_lookup = {
            (str(c['factor_a']), str(c['factor_b'])): c
            for row_cells in (result.get('cell_stats') or [])
            for c in (row_cells if isinstance(row_cells, list) else [row_cells])
            if isinstance(c, dict)
        }
        s_val = _finite_float(result.get('s'))
        row_indices = [int(r) for r in (result.get('row_indices') or [])]
        used_rows = {r + 1 for r in row_indices}

        observations = []
        for r0 in row_indices:
            y_v = _finite_float(_safe_cell(worksheet, resp_idx, r0)) if isinstance(resp_idx, int) else None
            a_v = str(_safe_cell(worksheet, a_idx, r0)).strip() if isinstance(a_idx, int) else ''
            b_v = str(_safe_cell(worksheet, b_idx, r0)).strip() if isinstance(b_idx, int) else ''
            cell = cell_lookup.get((a_v, b_v), {})
            cell_mean = _finite_float(cell.get('mean'))
            cell_n = cell.get('count')
            if fit_interaction and cell_mean is not None:
                fit_v = cell_mean
            else:
                ma = a_means.get(a_v)
                mb = b_means.get(b_v)
                fit_v = (
                    _finite_float(ma + mb - grand_mean)
                    if (ma is not None and mb is not None)
                    else cell_mean
                )
            res_v = _finite_float(y_v - fit_v) if (y_v is not None and fit_v is not None) else None
            std_res_v = (
                _finite_float(res_v / s_val)
                if (res_v is not None and s_val is not None and s_val > 0)
                else None
            )
            flags = 'R' if (std_res_v is not None and abs(std_res_v) > 2.0) else ''
            observations.append({
                'id': f'Row {r0 + 1}',
                'row': r0 + 1,
                'y': y_v,
                'fit': fit_v,
                'residual': res_v,
                'std_residual': std_res_v,
                'flags': flags,
                'group': f'{a_v} × {b_v}',
                'group_n': cell_n,
                'group_mean': cell_mean if cell_mean is not None else fit_v,
                'group_stdev': _finite_float(cell.get('stdev')) or 0.0,
                'inputs': {fa_name: a_v, fb_name: b_v},
            })

        omitted_rows = [
            {
                'row': r1,
                'reason': 'Excluded by sensitivity' if r1 in excluded_set else 'Missing response or factor level',
            }
            for r1 in range(1, n_ws_rows + 1)
            if r1 not in used_rows
        ]
        settings = {
            'response': result.get('response_name', ''),
            'factor_a': fa_name,
            'factor_b': fb_name,
            'fit_interaction': fit_interaction,
            'confidence': result.get('confidence', 0.95),
            'excluded_rows': sorted(excluded_set),
        }
        summary = {
            'n_analyzed': len(observations),
            'n_omitted': len(omitted_rows),
            's': s_val,
            'r_sq': _r_sq_pct(result.get('r_squared')),
            'r_sq_adj': _r_sq_pct(result.get('adjusted_r_squared')),
            'p_a': _finite_float(result.get('p_a')),
            'p_b': _finite_float(result.get('p_b')),
            'p_ab': _finite_float(result.get('p_ab')),
        }

    elif action == 'operating_window_3d':
        model_family = 'operating_window_3d'
        observations = []
        omitted_rows = []
        candidates = [result.get('predicted_optimum'), result.get('robust_setting')]
        if isinstance(result.get('selected_setting'), dict):
            candidates.append(result['selected_setting'])
        obs_counter = 1
        for cand in candidates:
            if not isinstance(cand, dict):
                continue
            cand_label = cand.get('label', cand.get('key', 'Candidate'))
            extrap = bool(cand.get('outside_design_region'))
            for resp in (cand.get('responses') or []):
                flags = []
                if extrap:
                    flags.append('EXTRAP')
                if not resp.get('drift_feasible'):
                    flags.append('DRIFT_FAIL')
                elif not resp.get('nominal_feasible'):
                    flags.append('NOM_FAIL')
                observations.append({
                    'row': obs_counter,
                    'id': f"{cand_label} · {resp.get('response_name', 'Response')}",
                    'y': _finite_float(resp.get('nominal_margin')),
                    'fit': _finite_float(resp.get('fit')),
                    'residual': _finite_float(resp.get('worst_drift_margin')),
                    'se_fit': _finite_float(resp.get('se_fit')),
                    'drift_min': _finite_float(resp.get('drift_min')),
                    'drift_max': _finite_float(resp.get('drift_max')),
                    'lower': _finite_float(resp.get('lower')),
                    'upper': _finite_float(resp.get('upper')),
                    'nominal_feasible': bool(resp.get('nominal_feasible')),
                    'drift_feasible': bool(resp.get('drift_feasible')),
                    'setting_label': cand_label,
                    'limiting_response': cand.get('limiting_response', ''),
                    'flags': ', '.join(flags),
                    'inputs': dict(cand.get('factors') or {}),
                })
                obs_counter += 1
        ws_sum = result.get('window_summary') or {}
        opt = result.get('predicted_optimum') or {}
        rob = result.get('robust_setting') or {}
        settings = {
            'x_factor': result.get('x_name', ''),
            'y_factor': result.get('y_name', ''),
            'responses': ', '.join(r.get('response_name', '') for r in (result.get('responses') or [])),
            'drifts': ', '.join(f"{d.get('name')} ±{d.get('delta')}" for d in (result.get('drifts') or [])),
        }
        summary = {
            'n_analyzed': len(observations),
            'n_omitted': 0,
            'drift_feasible_pct': _finite_float(ws_sum.get('drift_feasible_pct')),
            'nominal_feasible_cells': ws_sum.get('nominal_feasible_cells'),
            'drift_feasible_cells': ws_sum.get('drift_feasible_cells'),
            'opt_min_drift_margin': _finite_float(opt.get('min_drift_margin')),
            'robust_min_drift_margin': _finite_float(rob.get('min_drift_margin')),
            'robust_limiting_response': rob.get('limiting_response', ''),
        }
    else:
        raise ValueError(f'Model traceability does not support action {action!r}.')

    return {
        'model_family': model_family,
        'worksheet_name': ws_name,
        'response_name': result.get('response_name') or settings.get('response', ''),
        'method': result.get('method', ''),
        'settings': settings,
        'summary': summary,
        'observations': observations,
        'omitted_rows': omitted_rows,
    }


def observation_trace(
    entry: dict[str, Any],
    obs_key: int | str,
    worksheet=None,
) -> dict[str, Any]:
    """Resolve an observation or omitted row against the entry's saved model trace."""
    result = entry.get('result', {})
    trace = result.get('model_trace')
    if not isinstance(trace, dict) and worksheet is not None:
        recipe = entry.get('recipe', {})
        trace = build_model_trace(
            worksheet,
            recipe.get('action', ''),
            recipe.get('parameters', {}),
            result,
        )
    if not isinstance(trace, dict):
        raise ValueError('This result does not contain a saved model trace.')

    obs_list = trace.get('observations') or []
    omitted_list = trace.get('omitted_rows') or []

    match = None
    if isinstance(obs_key, str):
        match = next((o for o in obs_list if o.get('id') == obs_key), None)
        if match is None and obs_key.startswith('Row '):
            try:
                obs_key = int(obs_key.split()[1])
            except (IndexError, ValueError):
                pass
    if match is None and isinstance(obs_key, int) and not isinstance(obs_key, bool):
        match = next((o for o in obs_list if o.get('row') == obs_key), None)
        if match is None:
            om = next((o for o in omitted_list if o.get('row') == obs_key), None)
            if om is not None:
                return {
                    'trace': trace,
                    'omitted': True,
                    'record': om,
                }
    if match is None:
        raise ValueError(f'Observation {obs_key!r} is not in the saved model trace.')
    return {
        'trace': trace,
        'omitted': False,
        'record': match,
    }


def format_model_trace_summary(trace: dict[str, Any], resolved: dict[str, Any]) -> str:
    """Format a readable plain-text report for a single traced model observation."""
    rec = resolved['record']
    lines = [
        f"Saved inputs from {trace.get('worksheet_name', 'worksheet')} · Response: {trace.get('response_name', '')}",
        f"Method: {trace.get('method', '')}",
        '',
    ]
    if resolved['omitted']:
        lines.extend([
            f"Worksheet row {rec['row']}: Omitted from model fit",
            f"Reason: {rec.get('reason', 'Missing data')}",
        ])
    else:
        flag_note = f"  [Flag: {rec['flags']}]" if rec.get('flags') else ''
        lines.append(f"{rec.get('id', 'Observation')}{flag_note}")
        if trace.get('model_family') == 'operating_window_3d':
            lines.append(f"Predicted Mean (Fit):     {rec['fit']:.6g}" if rec.get('fit') is not None else 'Predicted Mean (Fit):     *')
            if rec.get('se_fit') is not None:
                lines.append(f"SE of Fit:                {rec['se_fit']:.6g}")
            if rec.get('drift_min') is not None and rec.get('drift_max') is not None:
                lines.append(f"Drift Range:              [{rec['drift_min']:.6g}, {rec['drift_max']:.6g}]")
            lines.append(f"Nominal Spec Margin:      {rec['y']:.6g}" if rec.get('y') is not None else 'Nominal Spec Margin:      *')
            lines.append(f"Worst-Case Drift Margin:  {rec['residual']:.6g}" if rec.get('residual') is not None else 'Worst-Case Drift Margin:  *')
            if rec.get('limiting_response'):
                lines.append(f"Setting Limiting Spec:    {rec['limiting_response']}")
        else:
            lines.append(f"Observed (Y):         {rec['y']:.6g}" if rec.get('y') is not None else 'Observed (Y):         *')
            lines.append(f"Fitted Value (Fit):   {rec['fit']:.6g}" if rec.get('fit') is not None else 'Fitted Value (Fit):   *')
            lines.append(f"Residual (Y - Fit):   {rec['residual']:.6g}" if rec.get('residual') is not None else 'Residual (Y - Fit):   *')
        if rec.get('std_residual') is not None:
            lines.append(f"Standardized Resid:   {rec['std_residual']:.6g}")
        if rec.get('leverage') is not None:
            lines.append(f"Leverage (Hi):        {rec['leverage']:.6g}")
        if rec.get('cooks_d') is not None:
            lines.append(f"Cook's Distance:      {rec['cooks_d']:.6g}")
        if rec.get('group') is not None:
            lines.append(
                f"Group '{rec['group']}': N={rec.get('group_n')}, Mean={rec.get('group_mean'):.6g}, StDev={rec.get('group_stdev'):.6g}"
            )
        lines.extend(['', 'Predictor / Factor Inputs'])
        coded = rec.get('coded') or {}
        for k, v in (rec.get('inputs') or {}).items():
            if k in coded:
                lines.append(f'  {k}: {v}  (coded = {coded[k]})')
            else:
                lines.append(f'  {k}: {v}')

    lines.extend([
        '',
        'Omitted Rows',
        *(
            [f"  Row {om['row']}: {om['reason']}" for om in (trace.get('omitted_rows') or [])]
            or ['  None']
        ),
        '',
        'Model Fit Summary',
        *format_trace_fields(trace.get('summary') or {}),
        '',
        'Saved Analysis Settings',
        *format_trace_fields(trace.get('settings') or {}),
    ])
    return '\n'.join(lines)


class ModelTraceDialog(QDialog):
    """Inspect exact row-level provenance and diagnostics saved with a fitted model."""

    def __init__(self, parent, entry: dict[str, Any], stale: Any = False, worksheet=None):
        super().__init__(parent)
        self.entry = entry
        self.setWindowTitle('Trace Model Result')
        self.setStyleSheet(dialog_stylesheet(is_dark_active(parent)))

        res = entry.get('result', {})
        self.trace = res.get('model_trace')
        if not isinstance(self.trace, dict) and worksheet is not None:
            recipe = entry.get('recipe', {})
            self.trace = build_model_trace(
                worksheet,
                recipe.get('action', ''),
                recipe.get('parameters', {}),
                res,
            )
        if not isinstance(self.trace, dict):
            raise ValueError('This result does not contain a saved model trace.')

        layout = QVBoxLayout(self)
        header = QLabel(
            f"Saved inputs from {self.trace.get('worksheet_name', 'worksheet')}  ·  {entry.get('title', '')}"
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        if stale is True:
            stale_lbl = QLabel(
                'Note: The current worksheet has changed since this model was fitted. Showing the original saved inputs.'
            )
            stale_lbl.setObjectName('secondary')
            stale_lbl.setWordWrap(True)
            layout.addWidget(stale_lbl)

        top_bar = QHBoxLayout()
        top_bar.addWidget(QLabel('Observation:'))
        self.obs_combo = QComboBox(self)
        for obs in self.trace.get('observations') or []:
            y_txt = f"{obs['y']:.4g}" if obs.get('y') is not None else '*'
            flag_txt = f" [{obs['flags']}]" if obs.get('flags') else ''
            self.obs_combo.addItem(f"{obs['id']} — Y={y_txt}{flag_txt}", obs['id'])
        for om in self.trace.get('omitted_rows') or []:
            self.obs_combo.addItem(f"Row {om['row']} (Omitted — {om['reason']})", om['row'])
        top_bar.addWidget(self.obs_combo, 1)

        self.copy_btn = QPushButton('Copy Summary', self)
        self.copy_btn.setAutoDefault(False)
        self.copy_btn.clicked.connect(self._copy_summary)
        top_bar.addWidget(self.copy_btn)
        layout.addLayout(top_bar)

        self.metrics_label = QLabel('')
        self.metrics_label.setWordWrap(True)
        layout.addWidget(self.metrics_label)

        self.inputs_table = QTableWidget(0, 3, self)
        self.inputs_table.setHorizontalHeaderLabels(['Predictor / Factor', 'Raw Value', 'Coded / Group Info'])
        self.inputs_table.verticalHeader().setVisible(False)
        self.inputs_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.inputs_table.setMaximumHeight(160)
        layout.addWidget(self.inputs_table)

        self.details = QPlainTextEdit(self)
        self.details.setReadOnly(True)
        layout.addWidget(self.details, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.obs_combo.currentIndexChanged.connect(self.refresh)
        self.refresh()
        clamp_dialog_to_screen(self, 680, 520, min_w=540, min_h=400)

    def _current_resolved(self) -> dict[str, Any]:
        key = self.obs_combo.currentData()
        return observation_trace(self.entry, key)

    def refresh(self) -> None:
        if self.obs_combo.count() == 0:
            self.metrics_label.setText('No observations saved in trace.')
            self.inputs_table.setRowCount(0)
            self.details.setPlainText('')
            return
        resolved = self._current_resolved()
        rec = resolved['record']
        if resolved['omitted']:
            self.metrics_label.setText(f"Row {rec['row']}: Omitted ({rec.get('reason', 'Missing')})")
            self.inputs_table.setRowCount(0)
        else:
            parts = [
                f"Y = {rec['y']:.6g}" if rec.get('y') is not None else 'Y = *',
                f"Fit = {rec['fit']:.6g}" if rec.get('fit') is not None else 'Fit = *',
                f"Residual = {rec['residual']:.6g}" if rec.get('residual') is not None else 'Residual = *',
            ]
            if rec.get('std_residual') is not None:
                parts.append(f"Std Resid = {rec['std_residual']:.4g}")
            if rec.get('leverage') is not None:
                parts.append(f"Hi = {rec['leverage']:.4g}")
            if rec.get('cooks_d') is not None:
                parts.append(f"Cook's D = {rec['cooks_d']:.4g}")
            if rec.get('flags'):
                parts.append(f"Flag = {rec['flags']}")
            self.metrics_label.setText('   ·   '.join(parts))

            inputs = rec.get('inputs') or {}
            coded = rec.get('coded') or {}
            self.inputs_table.setRowCount(len(inputs))
            for r_i, (name, raw_v) in enumerate(inputs.items()):
                extra = ''
                if name in coded:
                    extra = f"Coded: {coded[name]}"
                elif rec.get('group') is not None:
                    extra = f"Group Mean = {rec['group_mean']:.6g} (N={rec['group_n']})"
                for c_i, val_txt in enumerate((str(name), str(raw_v), extra)):
                    it = QTableWidgetItem(val_txt)
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.inputs_table.setItem(r_i, c_i, it)

        self.details.setPlainText(format_model_trace_summary(self.trace, resolved))

    def _copy_summary(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self.details.toPlainText())
