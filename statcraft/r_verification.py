"""Generate self-contained base-R checks for saved StatCraft analyses."""
import json
import math

from .capability_engine import d2 as _cap_d2, d4 as _cap_d4
from .engine import normalize_numeric
from .subgroup_control import d2 as _sub_d2, d3 as _sub_d3

SUPPORTED = {
    'analyze_factorial',
    'analyze_factorial_terms',
    'multiple_regression',
    'analyze_response_surface',
    'twoway_anova',
    'imr_chart',
    'subgroup_control_chart',
    'attribute_control_chart',
    'time_weighted_control_chart',
    'normal_capability',
    'gage_rr',
    'two_sample_t',
    'oneway_anova',
    'one_sample_t',
    'paired_t',
    'correlation',
    'fitted_line_plot',
    'operating_window_3d',
    'evaluate_confirmation_runs',
}


def _is_twoway_balanced(result):
    if not isinstance(result, dict) or result.get('analysis') != 'twoway_anova':
        return False
    cell_stats = result.get('cell_stats') or []
    counts = {int(c.get('count', 0)) for row in cell_stats for c in row}
    if len(counts) != 1:
        return False
    rep = next(iter(counts))
    min_rep = 2 if result.get('fit_interaction') else 1
    ms_err = result.get('ms_error')
    return rep >= min_rep and ms_err is not None and math.isfinite(float(ms_err)) and float(ms_err) > 0


def supports(entry):
    """Return True when the saved entry can be verified in the R Workbench."""
    if not isinstance(entry, dict):
        return False
    recipe = entry.get('recipe', {})
    action = recipe.get('action')
    if action not in SUPPORTED:
        return False
    params = recipe.get('parameters', {})
    result = entry.get('result', {})
    if action == 'multiple_regression':
        return True
    if action == 'analyze_response_surface':
        return (
            result.get('analysis') == 'response_surface'
            and params.get('block_index') is None
            and result.get('status') != 'exact_fit'
        )
    if action == 'twoway_anova':
        return _is_twoway_balanced(result)
    if action == 'subgroup_control_chart':
        return params.get('chart_type', result.get('chart_type', 'xbar_r')) in ('xbar_r', 'xbar_s')
    if action == 'attribute_control_chart':
        chart_type = str(result.get('chart_type', result.get('chart', params.get('settings', {}).get('chart_type', '')))).upper().strip().replace('′', "'")
        return result.get('analysis') == 'attribute_control' and chart_type in ('P', 'NP', 'C', 'U', "P'", "U'")
    if action == 'normal_capability':
        return result.get('analysis_mode', 'normal') == 'normal'
    if action == 'gage_rr':
        return result.get('analysis') == 'gage_rr'
    if action == 'two_sample_t':
        fmt = result.get('data_format', params.get('settings', {}).get('data_format', 1))
        return isinstance(result.get('sample1'), dict) and isinstance(result.get('sample2'), dict) and fmt != 2
    if action == 'one_sample_t':
        fmt = result.get('data_format', params.get('settings', {}).get('data_format', 0))
        return bool(result.get('samples')) and fmt != 2
    if action == 'paired_t':
        fmt = result.get('data_format', params.get('settings', {}).get('data_format', 1))
        return isinstance(result.get('differences'), dict) and fmt != 2
    if action == 'oneway_anova':
        if result.get('analysis') != 'oneway_anova':
            return False
        at = result.get('anova_table') or {}
        f_val = at.get('f_value')
        if f_val is None or not math.isfinite(float(f_val)):
            return False
        opts = result.get('options') or {}
        if not opts.get('assume_equal_variances', True):
            welch = result.get('welch_anova')
            if not isinstance(welch, dict) or welch.get('f') is None or not math.isfinite(float(welch['f'])):
                return False
        return True
    if action == 'correlation':
        corrs = result.get('correlations') or []
        return any(c.get('correlation') is not None for c in corrs)
    if action == 'fitted_line_plot':
        return result.get('analysis') == 'fitted_line_plot' and result.get('degree') in (1, 2, 3)
    if action == 'time_weighted_control_chart':
        ct = str(result.get('chart_type', '')).upper()
        return result.get('analysis') == 'time_weighted_control' and ct in ('EWMA', 'CUSUM')
    if action == 'operating_window_3d':
        return (
            result.get('analysis') == 'operating_window_3d'
            and isinstance(result.get('predicted_optimum'), dict)
            and isinstance(result.get('robust_setting'), dict)
            and bool(result.get('responses'))
        )
    if action == 'evaluate_confirmation_runs':
        return result.get('analysis') == 'confirmation_evaluation' and bool(result.get('comparisons'))
    return True


def tab_name(entry):
    """Return a clear script tab filename for the supported analysis."""
    action = entry.get('recipe', {}).get('action')
    return {
        'imr_chart': 'Verify_IMR.R',
        'subgroup_control_chart': 'Verify_Subgroup.R',
        'attribute_control_chart': 'Verify_Attribute.R',
        'time_weighted_control_chart': 'Verify_TimeWeighted.R',
        'normal_capability': 'Verify_Capability.R',
        'gage_rr': 'Verify_GageRR.R',
        'two_sample_t': 'Verify_TwoSampleT.R',
        'oneway_anova': 'Verify_OneWayANOVA.R',
        'one_sample_t': 'Verify_OneSampleT.R',
        'paired_t': 'Verify_PairedT.R',
        'analyze_response_surface': 'Verify_RSM.R',
        'twoway_anova': 'Verify_TwoWayANOVA.R',
        'correlation': 'Verify_Correlation.R',
        'fitted_line_plot': 'Verify_FittedLine.R',
        'operating_window_3d': 'Verify_OperatingWindow.R',
        'evaluate_confirmation_runs': 'Verify_Confirmation.R',
    }.get(action, 'Verify_OLS.R')


def _vector(values):
    return 'c(' + ', '.join(repr(float(value)) for value in values) + ')'


def _r_num(value):
    if value is None:
        return 'NA_real_'
    val = float(value)
    return repr(val) if math.isfinite(val) else 'NA_real_'


def _r_num_vector(values):
    return 'c(' + ', '.join(_r_num(v) for v in values) + ')'


def _r_bool(value):
    return 'TRUE' if value else 'FALSE'


def _r_bool_vector(values):
    return 'c(' + ', '.join('TRUE' if v else 'FALSE' for v in values) + ')'


def _r_int_vector(values):
    return 'c(' + ', '.join(f'{int(v)}L' for v in values) + ')'


def _r_str_vector(values):
    return 'c(' + ', '.join(json.dumps(str(v), ensure_ascii=False) for v in values) + ')'


def _build_ols_script(sheet, entry):
    recipe = entry['recipe']
    action = recipe['action']
    params = recipe['parameters']
    result = entry['result']
    rows = result['row_indices']
    response = sheet.columns[params['response_index']].numeric_values(True)
    if action == 'multiple_regression':
        excl = sorted(int(r) for r in (params.get('exclude_rows') or result.get('excluded_rows') or []))
        if params.get('categorical_indices') or params.get('model_terms'):
            import copy
            from .regression import build_general_regression_design
            fit_sheet = sheet
            if excl:
                cols_copy = list(sheet.columns)
                r_col = copy.copy(cols_copy[params['response_index']])
                vals = list(r_col.values)
                for r1 in excl:
                    if 0 <= r1 - 1 < len(vals):
                        vals[r1 - 1] = None
                r_col.values = vals
                cols_copy[params['response_index']] = r_col
                fit_sheet = copy.copy(sheet)
                fit_sheet.columns = cols_copy
            built = build_general_regression_design(
                fit_sheet,
                params['response_index'],
                continuous_indices=params.get('predictor_indices') or (),
                categorical_indices=params.get('categorical_indices') or (),
                terms=params.get('model_terms'),
                categorical_coding=params.get('categorical_coding'),
            )
            columns = built['design_cols']
            rows = built['complete_rows']
            metadata = {
                'categorical coding': result.get('categorical_coding_scheme'),
                'model terms': params.get('model_terms'),
                'excluded rows': excl,
            }
        else:
            raw = [sheet.columns[index].numeric_values(True) for index in params['predictor_indices']]
            columns = [[values[row] for row in rows] for values in raw]
            metadata = {'excluded rows': excl} if excl else {}
    else:
        if result.get('include_blocks') and 'verification_block_columns' not in result:
            raise ValueError('Rerun this blocked factorial model to capture its original block coding.')
        if 'verification_term_columns' in result:
            term_columns = result['verification_term_columns']
        elif str(result.get('method', '')).startswith('General factorial'):
            import itertools
            raw_rows = result['coded_factors']
            factor_contrasts = []
            for pos, fc in enumerate(result['factor_coding']):
                obs = [row[pos] for row in raw_rows]
                levels = fc['levels']
                if len(levels) == 2:
                    factor_contrasts.append([[1.0 if v == levels[1] else -1.0 for v in obs]])
                else:
                    ref = levels[-1]
                    factor_contrasts.append([
                        [1.0 if v == lvl else (-1.0 if v == ref else 0.0) for v in obs]
                        for lvl in levels[:-1]
                    ])
            term_columns = []
            for term in result['selected_terms']:
                for combo in itertools.product(*(factor_contrasts[i] for i in term)):
                    term_columns.append([math.prod(vals[r] for vals in combo) for r in range(len(raw_rows))])
        else:
            codes = result['coded_factors']
            term_columns = [
                [math.prod(row[index] for index in term) for row in codes]
                for term in result['selected_terms']
            ]
        columns = result.get('verification_block_columns', []) + term_columns
        metadata = {
            'factor coding': result['factor_coding'],
            'selected terms': result['selected_terms'],
            'blocks': result['block_terms'],
            'design seed': result.get('design_seed'),
        }
    coefficients = result['coefficients']
    if len(columns) + 1 != len(coefficients):
        raise ValueError('The saved model terms do not match the verification design matrix.')

    terms = [coefficient['name'] for coefficient in coefficients]
    expected = [coefficient['estimate'] for coefficient in coefficients]
    expected += [result['ss_error'], result['df_error'], result['r_squared']]
    labels = ', '.join(json.dumps(term, ensure_ascii=False) for term in terms + ['Residual SS', 'Residual DF', 'R-squared'])
    design_vectors = ',\n  '.join(_vector(column) for column in columns)
    omitted = ', '.join(str(row + 1) for row in sorted(set(range(result['count'] + result['missing'])) - set(rows)))
    settings = json.dumps({'confidence': params.get('confidence', 0.95), **metadata}, ensure_ascii=False)
    return f"""# StatCraft independent base-R OLS verification
# Retained rows are selected jointly across response and predictors.
# Omitted worksheet rows: {omitted or 'none'}
# Saved settings: {settings}

worksheet_row <- c({', '.join(str(row + 1) for row in rows)})
y <- {_vector([response[row] for row in rows])}
x <- cbind(
  {design_vectors}
)
colnames(x) <- paste0("Term", seq_len(ncol(x)))
data <- data.frame(worksheet_row = worksheet_row, y = y, x)
fit <- lm(reformulate(colnames(x), response = "y"), data = data, na.action = na.fail)
print(summary(fit))
cat("\\nRuntime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector(expected)}
actual <- c(unname(coef(fit)), deviance(fit), df.residual(fit), summary(fit)$r.squared)
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = c({labels}), StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")
print(data.frame(WorksheetRow = data$worksheet_row, Fitted = fitted(fit),
                 Residual = residuals(fit)), row.names = FALSE)
old <- par(mfrow = c(1, 2))
plot(fit, which = c(1, 2))
par(old)
"""


def _normalize_imr_values(raw_values, exclude_rows=None):
    from .imr_engine import parse_subgroup_omission
    excl = parse_subgroup_omission(exclude_rows or set())
    observations = []
    for idx, v in enumerate(raw_values, 1):
        if idx in excl:
            observations.append(None)
        elif v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
            observations.append(None)
        else:
            try:
                observations.append(float(v))
            except (ValueError, TypeError):
                observations.append(None)
    return observations


def _build_imr_script(sheet, entry):
    params = entry['recipe']['parameters']['settings']
    var_idx = params['variables'][0]
    if var_idx < 0 or var_idx >= len(sheet.columns):
        raise ValueError('The saved I-MR variable column is unavailable on the worksheet.')
    col = sheet.columns[var_idx]
    if col.kind != 'number':
        raise ValueError('I-MR verification requires a numeric measurement column.')
    result = entry['result']
    opts = result.get('options', {})
    trace = result.get('estimation_trace', {})
    span = int(result.get('span', opts.get('span', 2)))
    est_method = str(result.get('estimation_method', opts.get('estimation_method', 'amr'))).lower()
    unbiasing = bool(result.get('unbiasing', opts.get('unbiasing', True)))
    use_nelson = bool(result.get('use_nelson', opts.get('use_nelson', True)))
    k_sigma = float(trace.get('k_sigma', opts.get('k_sigma', 3.0)))
    hist_mean = trace.get('historical_mean', opts.get('historical_mean'))
    hist_sigma = trace.get('historical_sigma', opts.get('historical_sigma'))
    display_upper = bool(opts.get('display_upper', True))
    display_lower = bool(opts.get('display_lower', True))
    omitted_set = {int(x) for x in result.get('omit_subgroups', [])}

    observations = _normalize_imr_values(col.values, opts.get('exclude_rows'))
    n_total = len(observations)
    rows = list(range(1, n_total + 1))
    omitted_flags = [r in omitted_set for r in rows]

    d2_val = _cap_d2(span)
    d3_val = _sub_d3(span)
    d4_val = _cap_d4(span)

    metrics = [
        ('Observations', float(result['count']), 'as.numeric(obs_count)'),
        ('Mean (I Center)', result['i_center'], 'i_center'),
        ('Within Sigma', result['within_stdev'], 'sigma_within'),
        ('MR Center', result['mr_center'], 'mr_center'),
    ]
    if result.get('i_lcl') is not None:
        metrics.append(('I LCL', result['i_lcl'], 'i_lcl'))
    if result.get('i_ucl') is not None:
        metrics.append(('I UCL', result['i_ucl'], 'i_ucl'))
    if result.get('mr_lcl') is not None:
        metrics.append(('MR LCL', result['mr_lcl'], 'mr_lcl'))
    if result.get('mr_ucl') is not None:
        metrics.append(('MR UCL', result['mr_ucl'], 'mr_ucl'))
    metrics.extend([
        ('I Test 1 Signals', float(len(result.get('i_signals', []))), 'as.numeric(length(i_signals))'),
        ('MR Test 1 Signals', float(len(result.get('mr_signals', []))), 'as.numeric(length(mr_signals))'),
    ])

    metric_labels = _r_str_vector([m[0] for m in metrics])
    ref_vector = _vector([m[1] for m in metrics])
    actual_expr = 'c(' + ', '.join(m[2] for m in metrics) + ')'
    settings_json = json.dumps({
        'variable': col.name,
        'span': span,
        'estimation_method': est_method,
        'unbiasing': unbiasing,
        'use_nelson': use_nelson,
        'k_sigma': k_sigma,
        'historical_mean': hist_mean,
        'historical_sigma': hist_sigma,
        'display_upper': display_upper,
        'display_lower': display_lower,
        'omitted_rows': sorted(omitted_set),
    }, ensure_ascii=False)

    return f"""# StatCraft independent base-R I-MR Control Chart verification
# Missing observations break moving-range spans without bridging.
# Saved settings: {settings_json}

worksheet_row <- {_r_int_vector(rows)}
value <- {_r_num_vector(observations)}
omitted <- {_r_bool_vector(omitted_flags)}
span <- {span}L
est_method <- {json.dumps(est_method)}
unbiasing <- {_r_bool(unbiasing)}
use_nelson <- {_r_bool(use_nelson)}
k_sigma <- {repr(float(k_sigma))}
hist_mean <- {_r_num(hist_mean)}
hist_sigma <- {_r_num(hist_sigma)}
display_upper <- {_r_bool(display_upper)}
display_lower <- {_r_bool(display_lower)}
d2_val <- {repr(float(d2_val))}
d3_val <- {repr(float(d3_val))}
d4_val <- {repr(float(d4_val))}

n_total <- length(value)
obs_count <- sum(!is.na(value))
mr <- rep(NA_real_, n_total)
if (span >= 2L && n_total >= span) {{
  for (i in seq(span, n_total)) {{
    win <- value[(i - span + 1L):i]
    if (!any(is.na(win))) {{
      mr[i] <- max(win) - min(win)
    }}
  }}
}}

est_obs <- value[!is.na(value) & !omitted]
i_center <- if (!is.na(hist_mean)) hist_mean else mean(est_obs)

if (!is.na(hist_sigma)) {{
  sigma_within <- hist_sigma
  mr_center <- d2_val * hist_sigma
}} else {{
  est_mr <- numeric(0)
  if (n_total >= span) {{
    for (i in seq(span, n_total)) {{
      if (!is.na(mr[i]) && !any(omitted[(i - span + 1L):i])) {{
        est_mr <- c(est_mr, mr[i])
      }}
    }}
  }}
  if (length(est_mr) == 0L && est_method %in% c("amr", "mmr")) {{
    sigma_within <- if (length(est_obs) > 1L) sd(est_obs) else 0.0
    mr_center <- d2_val * sigma_within
  }} else if (est_method == "mmr") {{
    med_mr <- median(est_mr)
    d4_eff <- if (unbiasing) d4_val else 1.0
    sigma_within <- if (d4_eff > 0) med_mr / d4_eff else 0.0
    mr_center <- med_mr
  }} else if (est_method == "srmssd") {{
    sq_diffs <- numeric(0)
    if (n_total >= 2L) {{
      for (i in seq(2L, n_total)) {{
        if (!omitted[i] && !omitted[i - 1L] && !is.na(value[i]) && !is.na(value[i - 1L])) {{
          sq_diffs <- c(sq_diffs, (value[i] - value[i - 1L])^2)
        }}
      }}
    }}
    sigma_within <- if (length(sq_diffs) > 0L) sqrt(sum(sq_diffs) / (2.0 * length(sq_diffs))) else if (length(est_obs) > 1L) sd(est_obs) else 0.0
    mr_center <- d2_val * sigma_within
  }} else {{
    avg_mr <- mean(est_mr)
    d2_eff <- if (unbiasing || use_nelson) d2_val else 1.0
    sigma_within <- if (d2_eff > 0) avg_mr / d2_eff else 0.0
    mr_center <- avg_mr
  }}
}}

i_lcl <- if (display_lower) i_center - k_sigma * sigma_within else NA_real_
i_ucl <- if (display_upper) i_center + k_sigma * sigma_within else NA_real_
d3_factor <- if (d2_val > 0) max(0.0, 1.0 - k_sigma * (d3_val / d2_val)) else 0.0
d4_factor <- if (d2_val > 0) 1.0 + k_sigma * (d3_val / d2_val) else 1.0
mr_lcl <- if (display_lower) max(0.0, d3_factor * mr_center) else NA_real_
mr_ucl <- if (display_upper) d4_factor * mr_center else NA_real_

i_signals <- which(!is.na(value) & ((!is.na(i_lcl) & value < i_lcl) | (!is.na(i_ucl) & value > i_ucl)))
mr_signals <- which(!is.na(mr) & ((!is.na(mr_lcl) & mr < mr_lcl) | (!is.na(mr_ucl) & mr > mr_ucl)))

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {ref_vector}
actual <- {actual_expr}
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {metric_labels}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")
print(data.frame(WorksheetRow = worksheet_row, Value = value, MovingRange = mr, Omitted = omitted), row.names = FALSE)

old <- par(mfrow = c(2, 1), mar = c(4, 4, 3, 1))
i_ylim <- range(c(value, i_lcl, i_center, i_ucl), na.rm = TRUE)
if (diff(i_ylim) == 0) i_ylim <- i_ylim + c(-1, 1)
plot(worksheet_row, value, type = "b", pch = 19, ylim = i_ylim,
     main = paste("Individuals Chart:", {json.dumps(col.name, ensure_ascii=False)}),
     xlab = "Observation", ylab = {json.dumps(col.name, ensure_ascii=False)})
abline(h = i_center, col = "darkgreen", lty = 1)
if (!is.na(i_ucl)) abline(h = i_ucl, col = "firebrick", lty = 2)
if (!is.na(i_lcl)) abline(h = i_lcl, col = "firebrick", lty = 2)
if (length(i_signals) > 0L) points(worksheet_row[i_signals], value[i_signals], col = "firebrick", pch = 17, cex = 1.3)

mr_ylim <- range(c(mr, mr_lcl, mr_center, mr_ucl), na.rm = TRUE)
if (diff(mr_ylim) == 0) mr_ylim <- mr_ylim + c(0, 1)
plot(worksheet_row, mr, type = "b", pch = 19, ylim = mr_ylim,
     main = paste("Moving Range Chart (Span =", span, ")"),
     xlab = "Observation", ylab = "Moving Range")
abline(h = mr_center, col = "darkgreen", lty = 1)
if (!is.na(mr_ucl)) abline(h = mr_ucl, col = "firebrick", lty = 2)
if (!is.na(mr_lcl)) abline(h = mr_lcl, col = "firebrick", lty = 2)
if (length(mr_signals) > 0L) points(worksheet_row[mr_signals], mr[mr_signals], col = "firebrick", pch = 17, cex = 1.3)
par(old)
"""


def _extract_subgroup_rows(sheet, params):
    from .subgroup_control import _parse_row_indices

    stacked = bool(params.get('stacked', True))
    exclude_set = set(_parse_row_indices((params.get('options') or {}).get('exclude_rows', [])))
    subgroups_with_rows = []
    if stacked:
        resp_idx = params.get('response_index')
        if resp_idx is None or resp_idx < 0 or resp_idx >= len(sheet.columns):
            raise ValueError('The saved subgroup chart response column is unavailable.')
        resp_col = sheet.columns[resp_idx]
        vals = [normalize_numeric(v) for v in resp_col.values]
        fac_idx = params.get('factor_index')
        if fac_idx is not None:
            if fac_idx < 0 or fac_idx >= len(sheet.columns):
                raise ValueError('The saved subgroup ID column is unavailable.')
            fac_col = sheet.columns[fac_idx]
            group_dict = {}
            for r in range(max(len(resp_col.values), len(fac_col.values))):
                if (r + 1) in exclude_set:
                    continue
                lvl = fac_col.values[r] if r < len(fac_col.values) else None
                if lvl is None or lvl == '':
                    continue
                val = vals[r] if r < len(vals) else None
                group_dict.setdefault(lvl, []).append((r + 1, val))
            for idx, (lvl, items) in enumerate(group_dict.items(), 1):
                subgroups_with_rows.append((idx, str(lvl), items))
        else:
            sz = int(params.get('subgroup_size') or 5)
            for idx, start in enumerate(range(0, len(vals), sz), 1):
                items = [
                    (r + 1, None if (r + 1) in exclude_set else vals[r])
                    for r in range(start, min(start + sz, len(vals)))
                ]
                subgroups_with_rows.append((idx, str(idx), items))
    else:
        indices = params.get('indices') or []
        if not indices or any(i < 0 or i >= len(sheet.columns) for i in indices):
            raise ValueError('The saved subgroup columns are unavailable on the worksheet.')
        cols = [sheet.columns[i] for i in indices]
        n_rows = max(len(c.values) for c in cols)
        sg_idx = 0
        for r in range(n_rows):
            if (r + 1) in exclude_set:
                continue
            sg_idx += 1
            items = [(r + 1, normalize_numeric(c.values[r] if r < len(c.values) else None)) for c in cols]
            subgroups_with_rows.append((sg_idx, str(r + 1), items))
    return subgroups_with_rows


def _build_subgroup_script(sheet, entry):
    params = entry['recipe']['parameters']
    result = entry['result']
    chart_type = params.get('chart_type', result.get('chart_type', 'xbar_r'))
    if chart_type not in ('xbar_r', 'xbar_s'):
        raise ValueError('R verification supports Xbar-R and Xbar-S subgroup control charts.')

    subgroups_with_rows = _extract_subgroup_rows(sheet, params)
    opts = result['options']
    k_sigma = float(opts['k_sigma'])
    method = str(opts['estimation_method']).lower()
    unbiasing = bool(opts['unbiasing'])
    omitted_set = {int(x) for x in opts.get('omit_subgroups', [])}
    hist_mean = opts.get('historical_mean')
    hist_sigma = opts.get('historical_sigma')
    display_upper = bool(opts.get('display_upper', True))
    display_lower = bool(opts.get('display_lower', True))
    t1_cfg = opts.get('tests', {}).get('test1', {})
    t1_enabled = bool(t1_cfg.get('enabled', True))
    t1_k = float(t1_cfg.get('k', 3.0))

    obs_rows = []
    obs_subgroup = []
    obs_values = []
    subgroup_labels = []
    subgroup_omitted = []
    max_n = 2
    for sg_idx, sg_label, items in subgroups_with_rows:
        subgroup_labels.append(sg_label)
        subgroup_omitted.append(sg_idx in omitted_set)
        clean_count = sum(1 for _, v in items if v is not None and math.isfinite(v))
        max_n = max(max_n, clean_count)
        for row_num, val in items:
            obs_rows.append(row_num)
            obs_subgroup.append(sg_idx)
            obs_values.append(val)

    d2_vec = [_sub_d2(n) for n in range(1, max_n + 1)]
    d3_vec = [_sub_d3(n) for n in range(1, max_n + 1)]

    xbar_t1_count = sum(1 for rules in result.get('test_failures', {}).values() if 1 in rules)
    disp_sig_count = len(result.get('disp_signals', []))

    metrics = [
        ('Subgroups (K)', float(result['k_subgroups']), 'as.numeric(k_subgroups)'),
        ('Xbar Center', result['xbar_center'], 'xbar_center'),
        ('Within Sigma', result['within_stdev'], 'sigma_hat'),
        ('Dispersion Center', result['disp_center'], 'disp_center'),
        ('Xbar LCL Max Dev', 0.0, 'max_dev(xbar_lcl, ref_xbar_lcl)'),
        ('Xbar UCL Max Dev', 0.0, 'max_dev(xbar_ucl, ref_xbar_ucl)'),
        ('Disp LCL Max Dev', 0.0, 'max_dev(disp_lcl, ref_disp_lcl)'),
        ('Disp UCL Max Dev', 0.0, 'max_dev(disp_ucl, ref_disp_ucl)'),
        ('Xbar Test 1 Signals', float(xbar_t1_count), 'as.numeric(xbar_t1_signals)'),
        ('Dispersion Signals', float(disp_sig_count), 'as.numeric(disp_signals)'),
    ]

    settings_json = json.dumps({
        'variable': result.get('variable_name', 'Data'),
        'chart_type': chart_type,
        'estimation_method': method,
        'unbiasing': unbiasing,
        'k_sigma': k_sigma,
        'historical_mean': hist_mean,
        'historical_sigma': hist_sigma,
        'display_upper': display_upper,
        'display_lower': display_lower,
        'omitted_subgroups': sorted(omitted_set),
    }, ensure_ascii=False)

    disp_label = 'Range' if chart_type == 'xbar_r' else 'StDev'

    return f"""# StatCraft independent base-R {chart_type.upper()} Control Chart verification
# Saved settings: {settings_json}

worksheet_row <- {_r_int_vector(obs_rows)}
obs_subgroup <- {_r_int_vector(obs_subgroup)}
obs_value <- {_r_num_vector(obs_values)}
subgroup_label <- {_r_str_vector(subgroup_labels)}
subgroup_omitted <- {_r_bool_vector(subgroup_omitted)}
k_subgroups <- length(subgroup_label)

chart_type <- {json.dumps(chart_type)}
est_method <- {json.dumps(method)}
unbiasing <- {_r_bool(unbiasing)}
k_sigma <- {repr(float(k_sigma))}
hist_mean <- {_r_num(hist_mean)}
hist_sigma <- {_r_num(hist_sigma)}
display_upper <- {_r_bool(display_upper)}
display_lower <- {_r_bool(display_lower)}
t1_enabled <- {_r_bool(t1_enabled)}
t1_k <- {repr(float(t1_k))}

d2_table <- {_vector(d2_vec)}
d3_table <- {_vector(d3_vec)}
d2_fn <- function(n) ifelse(n >= 1L & n <= length(d2_table), d2_table[n], 3.0 * sqrt(log(n)))
d3_fn <- function(n) ifelse(n >= 1L & n <= length(d3_table), d3_table[n], 0.65)
c4_fn <- function(n) ifelse(n < 2L, 1.0, sqrt(2.0 / (n - 1.0)) * exp(lgamma(n / 2.0) - lgamma((n - 1.0) / 2.0)))
c5_fn <- function(n) ifelse(n < 2L, 0.0, sqrt(max(0.0, 1.0 - c4_fn(n)^2)))

subgroup_sizes <- integer(k_subgroups)
means <- rep(NA_real_, k_subgroups)
ranges <- rep(NA_real_, k_subgroups)
stdevs <- rep(NA_real_, k_subgroups)

for (i in seq_len(k_subgroups)) {{
  vals <- obs_value[obs_subgroup == i & !is.na(obs_value)]
  n <- length(vals)
  subgroup_sizes[i] <- n
  if (n >= 1L) {{
    means[i] <- mean(vals)
    if (n >= 2L) {{
      ranges[i] <- max(vals) - min(vals)
      stdevs[i] <- sd(vals)
    }}
  }}
}}

est_indices <- which(!subgroup_omitted & subgroup_sizes >= 1L)
xbar_center <- if (!is.na(hist_mean)) hist_mean else sum(subgroup_sizes[est_indices] * means[est_indices]) / sum(subgroup_sizes[est_indices])

disp_indices <- which(!subgroup_omitted & subgroup_sizes >= 2L)
has_unequal_disp <- length(unique(subgroup_sizes[disp_indices])) > 1L

if (!is.na(hist_sigma)) {{
  sigma_hat <- hist_sigma
}} else if (length(disp_indices) == 0L) {{
  sigma_hat <- 0.0
}} else if (est_method == "pooled_stdev") {{
  total_df <- sum(subgroup_sizes[disp_indices] - 1L)
  sum_ss <- sum((subgroup_sizes[disp_indices] - 1L) * (stdevs[disp_indices]^2))
  if (total_df > 0L) {{
    sp <- sqrt(sum_ss / total_df)
    c4_val <- if (unbiasing) c4_fn(total_df + 1L) else 1.0
    sigma_hat <- if (c4_val > 0) sp / c4_val else sp
  }} else {{
    sigma_hat <- 0.0
  }}
}} else if (chart_type == "xbar_r") {{
  if (has_unequal_disp && unbiasing) {{
    ns <- subgroup_sizes[disp_indices]
    rs <- ranges[disp_indices]
    d2s <- sapply(ns, d2_fn)
    d3s <- sapply(ns, d3_fn)
    fs <- ifelse(d3s > 0, (d2s^2) / (d3s^2), 1.0)
    sigma_hat <- sum(fs * ifelse(d2s > 0, rs / d2s, rs)) / sum(fs)
  }} else {{
    rbar <- mean(ranges[disp_indices])
    avg_n <- as.integer(round(mean(subgroup_sizes[disp_indices])))
    d2_val <- if (unbiasing) d2_fn(avg_n) else 1.0
    sigma_hat <- if (d2_val > 0) rbar / d2_val else 0.0
  }}
}} else {{
  if (has_unequal_disp && unbiasing) {{
    ns <- subgroup_sizes[disp_indices]
    ss <- stdevs[disp_indices]
    c4s <- sapply(ns, c4_fn)
    c5sq <- pmax(1e-12, 1.0 - c4s^2)
    fs <- (c4s^2) / c5sq
    sigma_hat <- sum(fs * ifelse(c4s > 0, ss / c4s, ss)) / sum(fs)
  }} else {{
    sbar <- mean(stdevs[disp_indices])
    avg_n <- as.integer(round(mean(subgroup_sizes[disp_indices])))
    c4_val <- if (unbiasing) c4_fn(avg_n) else 1.0
    sigma_hat <- if (c4_val > 0) sbar / c4_val else 0.0
  }}
}}

all_disp_sizes <- unique(subgroup_sizes[subgroup_sizes >= 2L])
varying_disp_sizes <- length(all_disp_sizes) > 1L
if (chart_type == "xbar_r") {{
  if (!is.na(hist_sigma) || varying_disp_sizes) {{
    avg_n <- if (length(all_disp_sizes) > 0L) as.integer(round(mean(subgroup_sizes[subgroup_sizes >= 2L]))) else 2L
    disp_center <- d2_fn(avg_n) * sigma_hat
  }} else {{
    r_valid <- ranges[est_indices]
    r_valid <- r_valid[!is.na(r_valid)]
    disp_center <- if (length(r_valid) > 0L) mean(r_valid) else 0.0
  }}
}} else {{
  if (!is.na(hist_sigma) || varying_disp_sizes) {{
    avg_n <- if (length(all_disp_sizes) > 0L) as.integer(round(mean(subgroup_sizes[subgroup_sizes >= 2L]))) else 2L
    disp_center <- (if (unbiasing) c4_fn(avg_n) else 1.0) * sigma_hat
  }} else {{
    s_valid <- stdevs[est_indices]
    s_valid <- s_valid[!is.na(s_valid)]
    disp_center <- if (length(s_valid) > 0L) mean(s_valid) else 0.0
  }}
}}

xbar_se <- rep(NA_real_, k_subgroups)
xbar_lcl <- rep(NA_real_, k_subgroups)
xbar_ucl <- rep(NA_real_, k_subgroups)
disp_centers <- rep(NA_real_, k_subgroups)
disp_lcl <- rep(NA_real_, k_subgroups)
disp_ucl <- rep(NA_real_, k_subgroups)

for (i in seq_len(k_subgroups)) {{
  n <- subgroup_sizes[i]
  if (n >= 1L) {{
    se <- sigma_hat / sqrt(n)
    xbar_se[i] <- se
    if (display_lower) xbar_lcl[i] <- xbar_center - k_sigma * se
    if (display_upper) xbar_ucl[i] <- xbar_center + k_sigma * se
  }}
  if (n >= 2L) {{
    if (chart_type == "xbar_r") {{
      r_cl <- if (!is.na(hist_sigma) || varying_disp_sizes) d2_fn(n) * sigma_hat else disp_center
      disp_centers[i] <- r_cl
      if (display_lower) disp_lcl[i] <- max(0.0, r_cl - k_sigma * d3_fn(n) * sigma_hat)
      if (display_upper) disp_ucl[i] <- r_cl + k_sigma * d3_fn(n) * sigma_hat
    }} else {{
      s_cl <- if (!is.na(hist_sigma) || varying_disp_sizes) (if (unbiasing) c4_fn(n) else 1.0) * sigma_hat else disp_center
      disp_centers[i] <- s_cl
      if (display_lower) disp_lcl[i] <- max(0.0, s_cl - k_sigma * c5_fn(n) * sigma_hat)
      if (display_upper) disp_ucl[i] <- s_cl + k_sigma * c5_fn(n) * sigma_hat
    }}
  }}
}}

xbar_t1_signals <- if (t1_enabled) sum(!is.na(means) & !is.na(xbar_se) & xbar_se > 0 & abs((means - xbar_center) / xbar_se) > t1_k) else 0L
disp_vals <- if (chart_type == "xbar_r") ranges else stdevs
disp_signals <- sum(!is.na(disp_vals) & ((!is.na(disp_lcl) & disp_vals < disp_lcl) | (!is.na(disp_ucl) & disp_vals > disp_ucl)))

ref_xbar_lcl <- {_r_num_vector(result['xbar_lcl'])}
ref_xbar_ucl <- {_r_num_vector(result['xbar_ucl'])}
ref_disp_lcl <- {_r_num_vector(result['disp_lcl'])}
ref_disp_ucl <- {_r_num_vector(result['disp_ucl'])}
max_dev <- function(a, b) {{
  if (!identical(is.na(a), is.na(b))) return(Inf)
  ok <- !is.na(a)
  if (!any(ok)) 0.0 else max(abs(a[ok] - b[ok]))
}}

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector([m[1] for m in metrics])}
actual <- c({', '.join(m[2] for m in metrics)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector([m[0] for m in metrics])}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")
print(data.frame(Subgroup = seq_len(k_subgroups), Label = subgroup_label, Size = subgroup_sizes,
                 Mean = means, {disp_label} = disp_vals, Xbar_LCL = xbar_lcl, Xbar_UCL = xbar_ucl,
                 Disp_LCL = disp_lcl, Disp_UCL = disp_ucl), row.names = FALSE)

sg_idx <- seq_len(k_subgroups)
step_line <- function(x, y, ...) {{
  for (j in seq_along(x)) {{
    if (!is.na(y[j])) segments(x[j] - 0.5, y[j], x[j] + 0.5, y[j], ...)
    if (j < length(x) && !is.na(y[j]) && !is.na(y[j + 1L])) {{
      segments(x[j] + 0.5, y[j], x[j] + 0.5, y[j + 1L], ...)
    }}
  }}
}}
old <- par(mfrow = c(2, 1), mar = c(4, 4, 3, 1))
x_ylim <- range(c(means, xbar_lcl, xbar_center, xbar_ucl), na.rm = TRUE)
if (diff(x_ylim) == 0) x_ylim <- x_ylim + c(-1, 1)
plot(sg_idx, means, type = "b", pch = 19, xlim = c(0.5, k_subgroups + 0.5), ylim = x_ylim,
     main = paste("Xbar Chart:", {json.dumps(result.get('variable_name', 'Data'), ensure_ascii=False)}),
     xlab = "Subgroup", ylab = "Sample Mean")
abline(h = xbar_center, col = "darkgreen", lty = 1)
step_line(sg_idx, xbar_ucl, col = "firebrick", lty = 2)
step_line(sg_idx, xbar_lcl, col = "firebrick", lty = 2)

d_ylim <- range(c(disp_vals, disp_lcl, disp_centers, disp_ucl), na.rm = TRUE)
if (diff(d_ylim) == 0) d_ylim <- d_ylim + c(0, 1)
plot(sg_idx, disp_vals, type = "b", pch = 19, xlim = c(0.5, k_subgroups + 0.5), ylim = d_ylim,
     main = paste({json.dumps(disp_label)}, "Chart"),
     xlab = "Subgroup", ylab = {json.dumps(disp_label)})
step_line(sg_idx, disp_centers, col = "darkgreen", lty = 1)
step_line(sg_idx, disp_ucl, col = "firebrick", lty = 2)
step_line(sg_idx, disp_lcl, col = "firebrick", lty = 2)
par(old)
"""


def _extract_capability_rows(sheet, params, result):
    if 'settings' not in params:
        col_idx = params['index']
        if col_idx < 0 or col_idx >= len(sheet.columns):
            raise ValueError('The saved capability variable column is unavailable.')
        col = sheet.columns[col_idx]
        rows = []
        sg_id = 0
        for r, raw in enumerate(col.numeric_values(True), 1):
            if raw is None or not math.isfinite(raw):
                continue
            sg_id += 1
            rows.append((r, sg_id, float(raw)))
        return col.name, rows, {}

    settings = params['settings']
    single = settings.get('single_column', True)
    opts = settings.get('options', {})
    if single:
        col_idx = settings.get('column_index')
        col_ref = settings.get('column_name')
        col = None
        if isinstance(col_idx, int) and 0 <= col_idx < len(sheet.columns):
            col = sheet.columns[col_idx]
        elif isinstance(col_ref, int) and 0 <= col_ref < len(sheet.columns):
            col = sheet.columns[col_ref]
        else:
            for c in sheet.columns:
                if c.name == col_ref:
                    col = c
                    break
        if col is None:
            raise ValueError('The saved capability variable column is unavailable.')
        raw_vals = col.numeric_values(True)
        exclude_set = set()
        if settings.get('exclude_rows'):
            from .imr_engine import parse_subgroup_omission
            exclude_set = parse_subgroup_omission(settings.get('exclude_rows'))
        sub_col_idx = settings.get('subgroup_col_index')
        sub_spec = settings.get('subgroup_spec', 1)
        sub_col = None
        if isinstance(sub_col_idx, int) and 0 <= sub_col_idx < len(sheet.columns):
            sub_col = sheet.columns[sub_col_idx]
        elif isinstance(sub_spec, str):
            try:
                sub_size = int(sub_spec)
            except ValueError:
                sub_col = next((c for c in sheet.columns if c.name == sub_spec), None)
                if sub_col is None:
                    raise ValueError(f"Subgroup column '{sub_spec}' is unavailable on the worksheet.")
        else:
            sub_size = 1 if sub_spec is None else int(sub_spec)

        rows = []
        if sub_col is not None:
            sg_id = 0
            current_id = None
            has_started = False
            for r, (v, g) in enumerate(zip(raw_vals, sub_col.values), 1):
                if r in exclude_set or v is None or not math.isfinite(v):
                    continue
                if not has_started or g != current_id:
                    sg_id += 1
                    current_id = g
                    has_started = True
                rows.append((r, sg_id, float(v)))
        else:
            clean = [
                (r, float(v))
                for r, v in enumerate(raw_vals, 1)
                if r not in exclude_set and v is not None and math.isfinite(v)
            ]
            if sub_size <= 1:
                rows = [(r, idx, v) for idx, (r, v) in enumerate(clean, 1)]
            else:
                rows = [(r, (idx // sub_size) + 1, v) for idx, (r, v) in enumerate(clean)]
        return col.name, rows, opts

    ca_indices = settings.get('cols_across_indices')
    if ca_indices is None:
        ca_indices = []
        for name in settings.get('cols_across', []):
            idx = next((i for i, c in enumerate(sheet.columns) if c.name == name), None)
            if idx is None:
                raise ValueError(f"Column '{name}' is unavailable on the worksheet.")
            ca_indices.append(idx)
    if not ca_indices or any(i < 0 or i >= len(sheet.columns) for i in ca_indices):
        raise ValueError('The saved capability subgroup columns are unavailable.')
    cols = [sheet.columns[i] for i in ca_indices]
    n_rows = max((len(c.values) for c in cols), default=0)
    exclude_set = set()
    if settings.get('exclude_rows'):
        from .imr_engine import parse_subgroup_omission
        exclude_set = parse_subgroup_omission(settings.get('exclude_rows'))
    rows = []
    sg_id = 0
    for r in range(n_rows):
        if (r + 1) in exclude_set:
            continue
        row_items = []
        for c in cols:
            v = c.values[r] if r < len(c.values) else None
            nv = normalize_numeric(v)
            if nv is not None and math.isfinite(nv):
                row_items.append(float(nv))
        if row_items:
            sg_id += 1
            for val in row_items:
                rows.append((r + 1, sg_id, val))
    return ', '.join(c.name for c in cols), rows, opts


def _build_capability_script(sheet, entry):
    result = entry['result']
    if result.get('analysis_mode', 'normal') != 'normal':
        raise ValueError('R verification supports standard Normal Capability (not Between/Within mode).')
    params = entry['recipe']['parameters']
    var_name, cap_rows, opts = _extract_capability_rows(sheet, params, result)
    if len(cap_rows) < 2:
        raise ValueError('Capability verification requires at least two numeric observations.')

    ws_rows = [r for r, _, _ in cap_rows]
    sg_ids = [sg for _, sg, _ in cap_rows]
    values = [v for _, _, v in cap_rows]

    sg_sizes = {}
    for sg in sg_ids:
        sg_sizes[sg] = sg_sizes.get(sg, 0) + 1
    max_sg_size = max(sg_sizes.values())
    span = max(2, int(opts.get('moving_range_len', 2)))
    max_d = max(max_sg_size, span, 2)
    d2_vec = [_cap_d2(n) for n in range(1, max_d + 1)]
    d4_vec = [_cap_d4(n) for n in range(1, max_d + 1)]

    lsl = result.get('lsl')
    usl = result.get('usl')
    target = result.get('target')
    tolerance_k = float(result.get('tolerance_k', 6.0))
    display_unit = str(result.get('display_unit', 'ppm')).lower()
    est_gt1 = str(opts.get('estimate_method_gt1', 'pooled')).lower()
    est_eq1 = str(opts.get('estimate_method_eq1', 'amr')).lower()
    unbiased_within = bool(opts.get('unbiased_within', True))
    unbiased_overall = bool(opts.get('unbiased_overall', False))
    settings_dict = params.get('settings', {})
    hist_mean = settings_dict.get('historical_mean')
    hist_stdev = settings_dict.get('historical_stdev')

    metrics = [
        ('Sample N', float(result['sample_n']), 'as.numeric(n_total)'),
        ('Mean', result['mean'], 'proc_mean'),
        ('StDev (Within)', result['stdev_within'], 'stdev_within'),
        ('StDev (Overall)', result['stdev_overall'], 'stdev_overall'),
    ]
    for label, key in [
        ('Cp', 'cp'), ('CPL', 'cpl'), ('CPU', 'cpu'), ('Cpk', 'cpk'), ('Cpm', 'cpm'),
        ('Pp', 'pp'), ('PPL', 'ppl'), ('PPU', 'ppu'), ('Ppk', 'ppk'),
    ]:
        if result.get(key) is not None:
            metrics.append((label, result[key], key))
    unit_tag = '%' if display_unit == 'percent' else 'PPM'
    metrics.extend([
        (f'Observed Total ({unit_tag})', result['within_perf']['observed_total'], 'obs_total_rate'),
        (f'Expected Within Total ({unit_tag})', result['within_perf']['expected_total'], 'exp_within_rate'),
        (f'Expected Overall Total ({unit_tag})', result['overall_perf']['expected_total'], 'exp_overall_rate'),
    ])

    settings_json = json.dumps({
        'variable': var_name,
        'lsl': lsl,
        'usl': usl,
        'target': target,
        'tolerance_k': tolerance_k,
        'display_unit': display_unit,
        'estimate_method_gt1': est_gt1,
        'estimate_method_eq1': est_eq1,
        'moving_range_len': span,
        'unbiased_within': unbiased_within,
        'unbiased_overall': unbiased_overall,
        'historical_mean': hist_mean,
        'historical_stdev': hist_stdev,
    }, ensure_ascii=False)

    return f"""# StatCraft independent base-R Normal Capability verification
# Saved settings: {settings_json}

worksheet_row <- {_r_int_vector(ws_rows)}
subgroup_id <- {_r_int_vector(sg_ids)}
value <- {_r_num_vector(values)}

lsl <- {_r_num(lsl)}
usl <- {_r_num(usl)}
target_val <- {_r_num(target)}
hist_mean <- {_r_num(hist_mean)}
hist_stdev <- {_r_num(hist_stdev)}
est_gt1 <- {json.dumps(est_gt1)}
est_eq1 <- {json.dumps(est_eq1)}
mr_len <- {span}L
unbiased_within <- {_r_bool(unbiased_within)}
unbiased_overall <- {_r_bool(unbiased_overall)}
tolerance_k <- {repr(float(tolerance_k))}
scale_factor <- {100.0 if display_unit == 'percent' else 1_000_000.0}

d2_table <- {_vector(d2_vec)}
d4_table <- {_vector(d4_vec)}
d2_fn <- function(n) if (n >= 1L && n <= length(d2_table)) d2_table[n] else sqrt(2 * log(n)) - (log(log(n)) + log(4 * pi)) / (2 * sqrt(2 * log(n)))
d4_fn <- function(n) if (n >= 1L && n <= length(d4_table)) d4_table[n] else d2_fn(n)
c4_fn <- function(n) ifelse(n <= 1L, 1.0, exp(0.5 * log(2.0 / (n - 1.0)) + lgamma(n / 2.0) - lgamma((n - 1.0) / 2.0)))

n_total <- length(value)
sample_mean <- mean(value)
proc_mean <- if (!is.na(hist_mean)) hist_mean else sample_mean
sample_sd_overall <- sd(value)
stdev_overall <- if (!is.na(hist_stdev)) hist_stdev else if (unbiased_overall && n_total > 1L) sample_sd_overall / c4_fn(n_total) else sample_sd_overall

groups <- split(value, factor(subgroup_id, levels = unique(subgroup_id)))
group_sizes <- vapply(groups, length, integer(1))
max_size <- max(group_sizes)
min_size <- min(group_sizes)

if (max_size == 1L) {{
  span_eff <- max(2L, mr_len)
  if (n_total >= span_eff) {{
    mrs <- vapply(seq(span_eff, n_total), function(i) {{
      win <- value[(i - span_eff + 1L):i]
      max(win) - min(win)
    }}, numeric(1))
  }} else {{
    mrs <- abs(diff(value))
  }}
  if (est_eq1 == "mmr") {{
    d4_val <- d4_fn(span_eff)
    stdev_within <- if (d4_val > 0) median(mrs) / d4_val else sample_sd_overall
  }} else if (est_eq1 == "srmssd") {{
    stdev_within <- sqrt(sum(diff(value)^2) / (2.0 * (n_total - 1L)))
  }} else {{
    d2_val <- d2_fn(span_eff)
    stdev_within <- if (d2_val > 0) mean(mrs) / d2_val else sample_sd_overall
  }}
}} else if (est_gt1 == "rbar") {{
  gt1 <- groups[group_sizes > 1L]
  if (length(gt1) > 0L) {{
    ranges <- vapply(gt1, function(g) max(g) - min(g), numeric(1))
    if (min_size == max_size) {{
      stdev_within <- mean(ranges) / d2_fn(max_size)
    }} else {{
      d2_sum <- sum(vapply(gt1, function(g) d2_fn(length(g)), numeric(1)))
      stdev_within <- if (d2_sum > 0) sum(ranges) / d2_sum else sample_sd_overall
    }}
  }} else {{
    stdev_within <- sample_sd_overall
  }}
}} else if (est_gt1 == "sbar") {{
  gt1 <- groups[group_sizes > 1L]
  if (length(gt1) > 0L) {{
    stdevs <- vapply(gt1, sd, numeric(1))
    if (min_size == max_size) {{
      c4_val <- if (unbiased_within) c4_fn(max_size) else 1.0
      stdev_within <- if (c4_val > 0) mean(stdevs) / c4_val else sample_sd_overall
    }} else {{
      c4_sum <- sum(vapply(gt1, function(g) c4_fn(length(g)), numeric(1)))
      stdev_within <- if (c4_sum > 0) sum(stdevs) / c4_sum else sample_sd_overall
    }}
  }} else {{
    stdev_within <- sample_sd_overall
  }}
}} else {{
  gt1 <- groups[group_sizes > 1L]
  df_total <- sum(group_sizes - 1L)
  if (df_total > 0L) {{
    sum_ss <- sum(vapply(gt1, function(g) (length(g) - 1L) * var(g), numeric(1)))
    s_pooled <- sqrt(sum_ss / df_total)
    c4_pool <- if (unbiased_within) c4_fn(df_total + 1L) else 1.0
    stdev_within <- if (c4_pool > 0) s_pooled / c4_pool else s_pooled
  }} else {{
    stdev_within <- sample_sd_overall
  }}
}}

if (stdev_within <= 0) stdev_within <- 1e-9
if (stdev_overall <= 0) stdev_overall <- 1e-9

half_k <- tolerance_k / 2.0
cap_indices <- function(sd_val) {{
  p <- if (!is.na(lsl) && !is.na(usl)) (usl - lsl) / (tolerance_k * sd_val) else NA_real_
  pl <- if (!is.na(lsl)) (proc_mean - lsl) / (half_k * sd_val) else NA_real_
  pu <- if (!is.na(usl)) (usl - proc_mean) / (half_k * sd_val) else NA_real_
  pk <- min(c(pl, pu), na.rm = TRUE)
  pm <- NA_real_
  if (!is.na(target_val)) {{
    denom <- 3.0 * sqrt(sd_val^2 + (proc_mean - target_val)^2)
    if (denom > 0) {{
      if (!is.na(lsl) && !is.na(usl)) pm <- (usl - lsl) / (2.0 * denom)
      else if (!is.na(lsl)) pm <- (proc_mean - lsl) / denom
      else if (!is.na(usl)) pm <- (usl - proc_mean) / denom
    }}
  }}
  list(p = p, pl = pl, pu = pu, pk = pk, pm = pm)
}}

w_idx <- cap_indices(stdev_within)
o_idx <- cap_indices(stdev_overall)
cp <- w_idx$p; cpl <- w_idx$pl; cpu <- w_idx$pu; cpk <- w_idx$pk; cpm <- w_idx$pm
pp <- o_idx$p; ppl <- o_idx$pl; ppu <- o_idx$pu; ppk <- o_idx$pk

obs_below <- if (!is.na(lsl)) sum(value < lsl) else 0L
obs_above <- if (!is.na(usl)) sum(value > usl) else 0L
obs_total_rate <- ((obs_below + obs_above) / n_total) * scale_factor

exp_rate <- function(sd_val) {{
  pb <- if (!is.na(lsl)) pnorm((lsl - proc_mean) / sd_val) else 0.0
  pa <- if (!is.na(usl)) pnorm((usl - proc_mean) / sd_val, lower.tail = FALSE) else 0.0
  (pb + pa) * scale_factor
}}
exp_within_rate <- exp_rate(stdev_within)
exp_overall_rate <- exp_rate(stdev_overall)

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector([m[1] for m in metrics])}
actual <- c({', '.join(m[2] for m in metrics)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector([m[0] for m in metrics])}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")
print(data.frame(WorksheetRow = worksheet_row, Subgroup = subgroup_id, Value = value), row.names = FALSE)

x_span <- range(c(value, lsl, target_val, usl), na.rm = TRUE)
pad <- 0.5 * max(stdev_overall, stdev_within, diff(x_span) * 0.1, 1e-3)
xlim_vals <- c(x_span[1] - pad, x_span[2] + pad)
h <- hist(value, plot = FALSE)
y_peak <- max(h$density, dnorm(proc_mean, proc_mean, stdev_within), dnorm(proc_mean, proc_mean, stdev_overall), na.rm = TRUE)
hist(value, prob = TRUE, xlim = xlim_vals, ylim = c(0, y_peak * 1.18), col = "#DCE8F2", border = "#25729C",
     main = paste("Normal Capability:", {json.dumps(var_name, ensure_ascii=False)}),
     xlab = {json.dumps(var_name, ensure_ascii=False)})
xs <- seq(xlim_vals[1], xlim_vals[2], length.out = 200)
lines(xs, dnorm(xs, proc_mean, stdev_within), col = "#193354", lwd = 2)
lines(xs, dnorm(xs, proc_mean, stdev_overall), col = "#B45309", lwd = 2, lty = 2)
if (!is.na(lsl)) abline(v = lsl, col = "firebrick", lty = 2, lwd = 1.5)
if (!is.na(usl)) abline(v = usl, col = "firebrick", lty = 2, lwd = 1.5)
if (!is.na(target_val)) abline(v = target_val, col = "darkgreen", lty = 3, lwd = 1.5)
legend("topright", legend = c("Within", "Overall"), col = c("#193354", "#B45309"), lty = c(1, 2), lwd = 2, bty = "n")
"""


def _extract_attribute_rows(sheet, params, result):
    from .imr_engine import parse_subgroup_omission

    settings = params.get('settings', {})
    chart_type = str(
        result.get('chart_type', result.get('chart', settings.get('chart_type', 'P')))
    ).upper().strip().replace('′', "'")
    if chart_type not in ('P', 'NP', 'C', 'U', "P'", "U'"):
        raise ValueError("R verification supports P, NP, C, U, P', and U' attribute charts.")

    vars_list = settings.get('variables') or []
    if not vars_list or vars_list[0] < 0 or vars_list[0] >= len(sheet.columns):
        raise ValueError('The saved attribute count column is unavailable.')
    count_col = sheet.columns[vars_list[0]]
    if count_col.kind != 'number':
        raise ValueError('The saved attribute count column must be numeric.')
    raw_counts = count_col.numeric_values(True)
    n_rows = len(raw_counts)

    opts = result.get('options') or settings.get('options') or {}
    omit_set = parse_subgroup_omission(opts.get('omit_subgroups'))
    exclude_set = parse_subgroup_omission(opts.get('exclude_rows'))

    is_sub_col = bool(settings.get('is_subgroup_col', False))
    sub_col_idx = settings.get('subgroup_col_idx')
    const_size = settings.get('subgroup_size')
    if chart_type == 'C':
        raw_sizes = [1.0] * n_rows
        size_name = 'Constant (1)'
    elif is_sub_col and sub_col_idx is not None:
        if sub_col_idx < 0 or sub_col_idx >= len(sheet.columns):
            raise ValueError('The saved attribute subgroup size column is unavailable.')
        size_col = sheet.columns[sub_col_idx]
        raw_sizes = size_col.numeric_values(True)
        if len(raw_sizes) != n_rows:
            raise ValueError('Attribute count and subgroup size columns must have the same length.')
        size_name = size_col.name
    elif const_size is not None:
        raw_sizes = [float(const_size)] * n_rows
        size_name = f'Constant ({float(const_size):g})'
    else:
        raise ValueError(f'{chart_type} Chart verification requires subgroup sizes.')

    rows = []
    for r, (c_raw, s_raw) in enumerate(zip(raw_counts, raw_sizes), 1):
        if r in exclude_set:
            rows.append((r, None, None, False))
            continue
        c_val = None if c_raw is None or not math.isfinite(float(c_raw)) else float(c_raw)
        s_val = None if s_raw is None or not math.isfinite(float(s_raw)) else float(s_raw)
        if c_val is not None and c_val < 0:
            raise ValueError(f'Row {r}: attribute counts cannot be negative.')
        if s_val is not None and s_val <= 0:
            raise ValueError(f'Row {r}: subgroup sizes must be positive.')
        if chart_type in ('P', "P'", 'NP') and c_val is not None and s_val is not None and c_val > s_val:
            raise ValueError(f'Row {r}: defective count ({c_val}) cannot exceed subgroup size ({s_val}).')
        rows.append((r, c_val, s_val, r not in omit_set))
    return chart_type, count_col.name, size_name, rows, opts


def _build_attribute_script(sheet, entry):
    params = entry['recipe']['parameters']
    result = entry['result']
    chart_type, var_name, size_name, attr_rows, opts = _extract_attribute_rows(sheet, params, result)
    k_sigma = float(result.get('k_sigma', opts.get('k_sigma', 3.0)))
    display_upper = bool(result.get('display_upper', opts.get('display_upper', True)))
    display_lower = bool(result.get('display_lower', opts.get('display_lower', True)))
    hist_p = opts.get('historical_p')
    hist_mean = opts.get('historical_mean')
    tests_cfg = result.get('tests_cfg') or opts.get('tests') or {}
    t1_cfg = tests_cfg.get('test1', {})
    t1_enabled = bool(t1_cfg.get('enabled', True))
    t1_k = float(t1_cfg.get('k', 3.0))

    ws_rows = [r for r, _, _, _ in attr_rows]
    counts = [c for _, c, _, _ in attr_rows]
    sizes = [s for _, _, s, _ in attr_rows]
    in_est = [e for _, _, _, e in attr_rows]

    metrics = [
        ('Complete Subgroups', float(result['n_subgroups']), 'as.numeric(n_complete)'),
        ('Center', float(result['center']), 'param_value'),
    ]
    if chart_type in ("P'", "U'"):
        metrics.append(('Sigma Z', float(result.get('sigma_z', 1.0)), 'sigma_z'))
    metrics.extend([
        ('CL Max Dev', 0.0, 'max_dev(cl_vals, ref_cl)'),
        ('LCL Max Dev', 0.0, 'max_dev(lcl_vals, ref_lcl)'),
        ('UCL Max Dev', 0.0, 'max_dev(ucl_vals, ref_ucl)'),
        ('Test 1 Signals', float(len(result.get('signals', []))), 'as.numeric(t1_signals)'),
    ])

    settings_json = json.dumps({
        'chart_type': chart_type,
        'variable': var_name,
        'subgroup_size': size_name,
        'k_sigma': k_sigma,
        'display_upper': display_upper,
        'display_lower': display_lower,
        'historical_p': hist_p,
        'historical_mean': hist_mean,
        'omitted_subgroups': result.get('omitted_subgroups', []),
    }, ensure_ascii=False)

    y_label = 'Proportion' if chart_type in ('P', "P'") else ('Defective Count' if chart_type == 'NP' else ('Defects' if chart_type == 'C' else 'Defects per Unit'))

    return f"""# StatCraft independent base-R {chart_type} Attribute Control Chart verification
# Saved settings: {settings_json}

worksheet_row <- {_r_int_vector(ws_rows)}
counts <- {_r_num_vector(counts)}
sizes <- {_r_num_vector(sizes)}
in_est <- {_r_bool_vector(in_est)}

chart_type <- {json.dumps(chart_type)}
k_sigma <- {repr(float(k_sigma))}
display_upper <- {_r_bool(display_upper)}
display_lower <- {_r_bool(display_lower)}
hist_p <- {_r_num(hist_p)}
hist_mean <- {_r_num(hist_mean)}
t1_enabled <- {_r_bool(t1_enabled)}
t1_k <- {repr(float(t1_k))}
d2_2 <- 1.128

complete <- !is.na(counts) & !is.na(sizes) & sizes > 0
est_mask <- complete & in_est
n_complete <- sum(complete)

if (chart_type %in% c("P", "P'", "NP")) {{
  param_value <- if (!is.na(hist_p)) hist_p else sum(counts[est_mask]) / sum(sizes[est_mask])
}} else {{
  param_value <- if (!is.na(hist_mean)) hist_mean else sum(counts[est_mask]) / sum(sizes[est_mask])
}}

sigma_z <- 1.0
if (chart_type %in% c("P'", "U'")) {{
  z_vals <- numeric(0)
  for (i in which(est_mask)) {{
    obs_k <- counts[i] / sizes[i]
    se_k <- if (chart_type == "P'") {{
      if (param_value * (1.0 - param_value) > 0) sqrt(param_value * (1.0 - param_value) / sizes[i]) else 0.0
    }} else {{
      if (param_value > 0) sqrt(param_value / sizes[i]) else 0.0
    }}
    if (se_k > 0) z_vals <- c(z_vals, (obs_k - param_value) / se_k)
  }}
  if (length(z_vals) >= 2L) {{
    sigma_z <- mean(abs(diff(z_vals))) / d2_2
    if (!is.finite(sigma_z) || sigma_z <= 0) sigma_z <- 1.0
  }}
}}

n_pts <- length(counts)
obs <- rep(NA_real_, n_pts)
cl_vals <- rep(NA_real_, n_pts)
sig_vals <- rep(NA_real_, n_pts)
lcl_vals <- rep(NA_real_, n_pts)
ucl_vals <- rep(NA_real_, n_pts)

for (i in which(complete)) {{
  c_i <- counts[i]
  s_i <- sizes[i]
  if (chart_type %in% c("P", "P'")) {{
    obs[i] <- c_i / s_i
    cl_vals[i] <- param_value
    sig_base <- if (param_value * (1.0 - param_value) > 0) sqrt(param_value * (1.0 - param_value) / s_i) else 0.0
    sig_vals[i] <- if (chart_type == "P'") sig_base * sigma_z else sig_base
    if (display_upper) ucl_vals[i] <- min(1.0, cl_vals[i] + k_sigma * sig_vals[i])
    if (display_lower) lcl_vals[i] <- max(0.0, cl_vals[i] - k_sigma * sig_vals[i])
  }} else if (chart_type == "NP") {{
    obs[i] <- c_i
    cl_vals[i] <- s_i * param_value
    sig_vals[i] <- if (param_value * (1.0 - param_value) > 0) sqrt(s_i * param_value * (1.0 - param_value)) else 0.0
    if (display_upper) ucl_vals[i] <- min(s_i, cl_vals[i] + k_sigma * sig_vals[i])
    if (display_lower) lcl_vals[i] <- max(0.0, cl_vals[i] - k_sigma * sig_vals[i])
  }} else if (chart_type == "C") {{
    obs[i] <- c_i
    cl_vals[i] <- param_value
    sig_vals[i] <- if (param_value > 0) sqrt(param_value) else 0.0
    if (display_upper) ucl_vals[i] <- cl_vals[i] + k_sigma * sig_vals[i]
    if (display_lower) lcl_vals[i] <- max(0.0, cl_vals[i] - k_sigma * sig_vals[i])
  }} else {{
    obs[i] <- c_i / s_i
    cl_vals[i] <- param_value
    sig_base <- if (param_value > 0) sqrt(param_value / s_i) else 0.0
    sig_vals[i] <- if (chart_type == "U'") sig_base * sigma_z else sig_base
    if (display_upper) ucl_vals[i] <- cl_vals[i] + k_sigma * sig_vals[i]
    if (display_lower) lcl_vals[i] <- max(0.0, cl_vals[i] - k_sigma * sig_vals[i])
  }}
}}

sig_mask <- !is.na(obs) & !is.na(cl_vals) & !is.na(sig_vals) & sig_vals > 0
t1_failed <- if (t1_enabled) sig_mask & (abs(obs - cl_vals) > t1_k * sig_vals) else rep(FALSE, n_pts)
t1_signals <- sum(t1_failed)

ref_cl <- {_r_num_vector(result['center_lines'])}
ref_lcl <- {_r_num_vector(result['lcl'])}
ref_ucl <- {_r_num_vector(result['ucl'])}
max_dev <- function(a, b) {{
  if (!identical(is.na(a), is.na(b))) return(Inf)
  ok <- !is.na(a)
  if (!any(ok)) 0.0 else max(abs(a[ok] - b[ok]))
}}

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector([m[1] for m in metrics])}
actual <- c({', '.join(m[2] for m in metrics)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector([m[0] for m in metrics])}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")
print(data.frame(Row = worksheet_row, Count = counts, Size = sizes, Value = obs, CL = cl_vals, LCL = lcl_vals, UCL = ucl_vals, Signal = t1_failed), row.names = FALSE)

step_line <- function(x, y, ...) {{
  for (j in seq_along(x)) {{
    if (!is.na(y[j])) segments(x[j] - 0.5, y[j], x[j] + 0.5, y[j], ...)
    if (j < length(x) && !is.na(y[j]) && !is.na(y[j + 1L])) {{
      segments(x[j] + 0.5, y[j], x[j] + 0.5, y[j + 1L], ...)
    }}
  }}
}}
x_idx <- seq_len(n_pts)
ylim_vals <- range(c(obs, cl_vals, lcl_vals, ucl_vals), na.rm = TRUE)
if (diff(ylim_vals) == 0) ylim_vals <- ylim_vals + c(0, 1)
plot(x_idx, obs, type = "b", pch = 19, col = ifelse(t1_failed, "firebrick", "#193354"),
     xlim = c(0.5, n_pts + 0.5), ylim = ylim_vals,
     main = paste({json.dumps(f'{chart_type} Chart: {var_name}', ensure_ascii=False)}),
     xlab = "Subgroup", ylab = {json.dumps(y_label)})
step_line(x_idx, cl_vals, col = "darkgreen", lty = 1)
step_line(x_idx, ucl_vals, col = "firebrick", lty = 2)
step_line(x_idx, lcl_vals, col = "firebrick", lty = 2)
"""


def _build_gage_rr_script(sheet, entry):
    params = entry['recipe']['parameters']
    result = entry['result']
    indices = [params['measurement_index'], params['part_index'], params['operator_index']]
    if any(not isinstance(i, int) or i < 0 or i >= len(sheet.columns) for i in indices) or len(set(indices)) != 3:
        raise ValueError('The saved Gage R&R measurement, part, or operator column is unavailable.')
    m_col, p_col, o_col = [sheet.columns[i] for i in indices]
    if m_col.kind != 'number' or any(c.kind not in ('number', 'text') for c in (p_col, o_col)):
        raise ValueError('Gage R&R measurement must be numeric; parts and operators must be numeric or text.')

    rows = list(result['row_indices'])
    meas_vals = []
    part_vals = []
    op_vals = []
    for r in rows:
        if r >= len(m_col.values) or r >= len(p_col.values) or r >= len(o_col.values):
            raise ValueError('The worksheet no longer contains all analyzed Gage R&R rows.')
        mv = normalize_numeric(m_col.values[r])
        pv = p_col.values[r]
        ov = o_col.values[r]
        if mv is None or not math.isfinite(float(mv)) or pv is None or ov is None:
            raise ValueError('Analyzed Gage R&R rows contain missing values; rerun first.')
        meas_vals.append(float(mv))
        part_vals.append(str(pv))
        op_vals.append(str(ov))

    part_levels = [str(v) for v in result['parts']]
    op_levels = [str(v) for v in result['operators']]
    opts = result.get('options', result.get('settings', {}))
    study_mult = float(opts.get('study_multiplier', 6.0))
    tolerance = opts.get('tolerance')
    process_stdev = opts.get('process_stdev')
    interaction_alpha = float(opts.get('interaction_alpha', 0.05))
    remove_interaction = bool(opts.get('remove_interaction', True))

    anova_full = {row['source']: row for row in result['anova_with_interaction']}
    vc_map = {row['source']: row for row in result['variance_components']}

    metrics = [
        ('SS Part', anova_full['Part']['ss'], 'ss_part'),
        ('SS Operator', anova_full['Operator']['ss'], 'ss_op'),
        ('SS Interaction', anova_full['Part * Operator']['ss'], 'ss_int'),
        ('SS Repeatability', anova_full['Repeatability']['ss'], 'ss_err'),
        ('SS Total', anova_full['Total']['ss'], 'ss_total'),
    ]
    for src, r_var_expr, r_sd_expr, r_sv_expr in [
        ('Total Gage R&R', 'grr_var', 'sqrt(grr_var)', 'grr_sv'),
        ('Repeatability', 'repeat_var', 'sqrt(repeat_var)', 'repeat_sv'),
        ('Reproducibility', 'repro_var', 'sqrt(repro_var)', 'repro_sv'),
        ('Operator', 'op_var', 'sqrt(op_var)', 'op_sv'),
        ('Part * Operator', 'int_var', 'sqrt(int_var)', 'int_sv'),
        ('Part-To-Part', 'part_var', 'sqrt(part_var)', 'part_sv'),
        ('Total Variation', 'total_var', 'sqrt(total_var)', 'total_sv'),
    ]:
        if src not in vc_map:
            continue
        row = vc_map[src]
        metrics.append((f'{src} Var', float(row['variance']), r_var_expr))
        metrics.append((f'{src} StudyVar', float(row['study_variation']), r_sv_expr))
        if row.get('percent_study_variation') is not None:
            pct_sv_expr = f'100.0 * {r_sd_expr} / sqrt(total_var)'
            metrics.append((f'{src} %StudyVar', float(row['percent_study_variation']), pct_sv_expr))
        if tolerance is not None and row.get('percent_tolerance') is not None:
            metrics.append((f'{src} %Tol', float(row['percent_tolerance']), f'100.0 * {r_sv_expr} / tol'))
        if process_stdev is not None and row.get('percent_process') is not None:
            metrics.append((f'{src} %Process', float(row['percent_process']), f'100.0 * {r_sd_expr} / proc_sd'))
    if result.get('ndc') is not None:
        metrics.append(('ndc', float(result['ndc']), 'as.numeric(ndc)'))

    settings_json = json.dumps({
        'measurement': m_col.name,
        'part': p_col.name,
        'operator': o_col.name,
        'parts': len(part_levels),
        'operators': len(op_levels),
        'replicates': result['repeats'],
        'study_multiplier': study_mult,
        'interaction_alpha': interaction_alpha,
        'remove_interaction': remove_interaction,
        'tolerance': tolerance,
        'process_stdev': process_stdev,
    }, ensure_ascii=False)

    return f"""# StatCraft independent base-R Balanced Crossed Gage R&R verification
# Saved settings: {settings_json}

worksheet_row <- {_r_int_vector([r + 1 for r in rows])}
part_f <- factor({_r_str_vector(part_vals)}, levels = {_r_str_vector(part_levels)})
op_f <- factor({_r_str_vector(op_vals)}, levels = {_r_str_vector(op_levels)})
measurement <- {_vector(meas_vals)}

study_mult <- {repr(float(study_mult))}
interaction_alpha <- {repr(float(interaction_alpha))}
remove_interaction <- {_r_bool(remove_interaction)}
tol <- {_r_num(tolerance)}
proc_sd <- {_r_num(process_stdev)}

n_parts <- nlevels(part_f)
n_ops <- nlevels(op_f)
cell_counts <- table(part_f, op_f)
repeats <- as.integer(cell_counts[1L, 1L])
if (any(cell_counts != repeats) || repeats < 2L) {{
  stop("Balanced crossed Gage R&R requires at least 2 equal replicates per cell.")
}}

# Center measurements before squaring sums of squares
centered <- measurement - measurement[1L]
grand <- mean(centered)
part_means <- as.numeric(tapply(centered, part_f, mean))
op_means <- as.numeric(tapply(centered, op_f, mean))
cell_means <- matrix(as.numeric(tapply(centered, list(part_f, op_f), mean)), nrow = n_parts, ncol = n_ops)

pm_mat <- matrix(part_means, nrow = n_parts, ncol = n_ops)
om_mat <- matrix(op_means, nrow = n_parts, ncol = n_ops, byrow = TRUE)

ss_part <- n_ops * repeats * sum((part_means - grand)^2)
ss_op <- n_parts * repeats * sum((op_means - grand)^2)
ss_int <- repeats * sum((cell_means - pm_mat - om_mat + grand)^2)
cell_vals <- cell_means[cbind(as.integer(part_f), as.integer(op_f))]
ss_err <- sum((centered - cell_vals)^2)
ss_total <- sum((centered - grand)^2)

df_part <- n_parts - 1L
df_op <- n_ops - 1L
df_int <- (n_parts - 1L) * (n_ops - 1L)
df_err <- n_parts * n_ops * (repeats - 1L)

ms_part <- ss_part / df_part
ms_op <- ss_op / df_op
ms_int <- ss_int / df_int
ms_err <- ss_err / df_err

p_int <- if (ms_err == 0) {{ if (ms_int > 0) 0.0 else NA_real_ }} else pf(ms_int / ms_err, df_int, df_err, lower.tail = FALSE)
pooled <- isTRUE(remove_interaction) && !is.na(p_int) && (p_int >= interaction_alpha)

if (pooled) {{
  denom <- (ss_int + ss_err) / (df_int + df_err)
  repeat_var <- denom
  int_var <- 0.0
}} else {{
  denom <- ms_int
  repeat_var <- ms_err
  int_var <- max(0.0, (ms_int - ms_err) / repeats)
}}
op_var <- max(0.0, (ms_op - denom) / (n_parts * repeats))
part_var <- max(0.0, (ms_part - denom) / (n_ops * repeats))
repro_var <- op_var + int_var
grr_var <- repeat_var + repro_var
total_var <- grr_var + part_var

grr_sv <- study_mult * sqrt(grr_var)
repeat_sv <- study_mult * sqrt(repeat_var)
repro_sv <- study_mult * sqrt(repro_var)
op_sv <- study_mult * sqrt(op_var)
int_sv <- study_mult * sqrt(int_var)
part_sv <- study_mult * sqrt(part_var)
total_sv <- study_mult * sqrt(total_var)

ndc <- if (grr_var > 0) max(1L, as.integer(floor(1.41 * sqrt(part_var) / sqrt(grr_var)))) else if (part_var == 0) 1L else NA_integer_

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector([m[1] for m in metrics])}
actual <- c({', '.join(m[2] for m in metrics)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector([m[0] for m in metrics])}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

old <- par(mfrow = c(2, 1), mar = c(4, 4, 3, 1))
if (total_var > 0) {{
  comp_vars <- c(grr_var, repeat_var, repro_var, part_var)
  pct_contrib <- 100.0 * comp_vars / total_var
  pct_sv <- 100.0 * sqrt(comp_vars) / sqrt(total_var)
  bar_mat <- rbind(pct_contrib, pct_sv)
  colnames(bar_mat) <- c("Total GRR", "Repeat", "Reprod", "Part-to-Part")
  barplot(bar_mat, beside = TRUE, col = c("#25729C", "#B45309"),
          main = paste("Components of Variation:", {json.dumps(m_col.name, ensure_ascii=False)}),
          ylab = "Percent (%)", ylim = c(0, max(100, max(bar_mat) * 1.15)))
  legend("topright", legend = c("%Contribution", "%Study Var"), fill = c("#25729C", "#B45309"), bty = "n")
}} else {{
  plot.new(); title(main = "Components of Variation (Zero Variation)")
}}
interaction.plot(part_f, op_f, measurement, type = "b", pch = 19,
                 col = seq_len(n_ops), xlab = {json.dumps(p_col.name, ensure_ascii=False)},
                 ylab = paste("Mean of", {json.dumps(m_col.name, ensure_ascii=False)}),
                 trace.label = {json.dumps(o_col.name, ensure_ascii=False)},
                 main = "Part * Operator Interaction")
par(old)
"""


def _alt_to_r(alt):
    return {
        'less_than': 'less',
        'greater_than': 'greater',
        'not_equal': 'two.sided',
    }.get(str(alt), 'two.sided')


def _resolve_ws_col(sheet, spec):
    if isinstance(spec, int):
        if 0 <= spec < len(sheet.columns):
            return sheet.columns[spec]
        raise ValueError(f'Column index {spec} is out of range for verification.')
    target = str(spec).strip().upper()
    for idx, col in enumerate(sheet.columns):
        if col.name.strip().upper() == target or f'C{idx + 1}' == target:
            return col
    raise ValueError(f'Column {spec!r} could not be resolved for verification.')


def _extract_two_sample_t_data(sheet, entry):
    params = entry.get('recipe', {}).get('parameters', {})
    st = params.get('settings', {})
    result = entry.get('result', {})
    fmt = int(result.get('data_format', st.get('data_format', 1)))
    if fmt == 2:
        raise ValueError('Verification requires raw sample data (not summarized statistics).')
    if fmt == 0:
        col_samples = _resolve_ws_col(sheet, st['samples_col'])
        col_ids = _resolve_ws_col(sheet, st['sample_ids_col'])
        groups = {}
        order = []
        for raw_v, raw_g in zip(col_samples.values, col_ids.values):
            nv = normalize_numeric(raw_v)
            if nv is not None and raw_g is not None and str(raw_g).strip() != '':
                g = str(raw_g).strip()
                if g not in groups:
                    order.append(g)
                    groups[g] = []
                groups[g].append(nv)
        if len(order) != 2:
            raise ValueError(f'Stacked Two-Sample t requires exactly 2 groups; found {len(order)}.')
        s1_name, s2_name = order[0], order[1]
        if len(groups[s1_name]) < 2 or len(groups[s2_name]) < 2:
            raise ValueError('Each group must contain at least 2 observations.')
        return s1_name, groups[s1_name], s2_name, groups[s2_name]
    col1 = _resolve_ws_col(sheet, st['sample1_col'])
    col2 = _resolve_ws_col(sheet, st['sample2_col'])
    vals1 = [nv for v in col1.values if (nv := normalize_numeric(v)) is not None]
    vals2 = [nv for v in col2.values if (nv := normalize_numeric(v)) is not None]
    if len(vals1) < 2 or len(vals2) < 2:
        raise ValueError('Each sample column must contain at least 2 valid numeric observations.')
    return col1.name, vals1, col2.name, vals2


def _extract_oneway_data(sheet, entry):
    params = entry.get('recipe', {}).get('parameters', {})
    result = entry.get('result', {})
    src = result.get('source_info') or {}
    opts = result.get('options') or params.get('options') or {}
    excl_rows = {int(r) for r in (opts.get('exclude_rows') or [])}
    excl_levels = {str(lv).strip() for lv in (opts.get('exclude_levels') or [])}
    stacked = bool(src.get('stacked', params.get('stacked', True)))
    if stacked:
        r_idx = src.get('response_index', params.get('response_index'))
        f_idx = src.get('factor_index', params.get('factor_index'))
        resp_col = sheet.columns[int(r_idx)]
        factor_col = sheet.columns[int(f_idx)]
        resp_name = resp_col.name or f'C{int(r_idx) + 1}'
        factor_name = factor_col.name or f'C{int(f_idx) + 1}'
        rows = []
        level_order = []
        seen = set()
        for row_idx in range(sheet.row_count):
            if (row_idx + 1) in excl_rows:
                continue
            y_val = normalize_numeric(resp_col.values[row_idx] if row_idx < len(resp_col.values) else None)
            x_val = factor_col.values[row_idx] if row_idx < len(factor_col.values) else None
            if y_val is not None and x_val is not None and str(x_val).strip() != '':
                grp = str(x_val).strip()
                if grp in excl_levels:
                    continue
                if grp not in seen:
                    seen.add(grp)
                    level_order.append(grp)
                rows.append((row_idx + 1, grp, y_val))
        return resp_name, factor_name, level_order, rows

    r_indices = list(src.get('response_indices', params.get('response_indices') or []))
    rows = []
    level_order = []
    for idx in r_indices:
        col = sheet.columns[int(idx)]
        lvl = col.name or f'C{int(idx) + 1}'
        level_order.append(lvl)
        for row_idx, raw_v in enumerate(col.values):
            nv = normalize_numeric(raw_v)
            if nv is not None:
                rows.append((row_idx + 1, lvl, nv))
    return 'Responses', 'Factor', level_order, rows


def _extract_one_sample_t_data(sheet, entry):
    params = entry.get('recipe', {}).get('parameters', {})
    st = params.get('settings', {})
    result = entry.get('result', {})
    fmt = int(result.get('data_format', st.get('data_format', 0)))
    if fmt == 2:
        raise ValueError('Verification requires raw sample data (not summarized statistics).')
    samples = []
    for col_spec in st.get('sample_cols') or []:
        col = _resolve_ws_col(sheet, col_spec)
        vals = [nv for v in col.values if (nv := normalize_numeric(v)) is not None]
        if len(vals) < 2:
            raise ValueError(f"Column '{col.name}' must contain at least 2 valid numeric observations.")
        samples.append((col.name, vals))
    if not samples:
        raise ValueError('One-Sample t verification requires at least one sample column.')
    return samples


def _extract_paired_t_data(sheet, entry):
    params = entry.get('recipe', {}).get('parameters', {})
    st = params.get('settings', {})
    result = entry.get('result', {})
    fmt = int(result.get('data_format', st.get('data_format', 1)))
    if fmt == 2:
        raise ValueError('Verification requires raw paired data (not summarized statistics).')
    col1 = _resolve_ws_col(sheet, st['sample1_col'])
    col2 = _resolve_ws_col(sheet, st['sample2_col'])
    vals1 = []
    vals2 = []
    n_rows = max(len(col1.values), len(col2.values))
    for i in range(n_rows):
        v1 = normalize_numeric(col1.values[i] if i < len(col1.values) else None)
        v2 = normalize_numeric(col2.values[i] if i < len(col2.values) else None)
        if v1 is not None and v2 is not None:
            vals1.append(v1)
            vals2.append(v2)
    if len(vals1) < 2:
        raise ValueError('Paired t verification requires at least 2 complete numeric pairs.')
    return col1.name, vals1, col2.name, vals2


def _build_two_sample_t_script(sheet, entry):
    result = entry['result']
    s1_name, vals1, s2_name, vals2 = _extract_two_sample_t_data(sheet, entry)
    assume_equal = bool(result.get('assume_equal_variances', False))
    conf_level = float(result.get('confidence_level', 95.0))
    hyp_diff = float(result.get('hypothesized_difference', 0.0))
    alt = result.get('alternative', 'not_equal')
    r_alt = _alt_to_r(alt)
    s1 = result['sample1']
    s2 = result['sample2']

    metrics = [
        ('Sample 1 N', s1['n'], 'n1'),
        ('Sample 1 Mean', s1['mean'], 'm1'),
        ('Sample 1 StDev', s1['stdev'], 'sd1'),
        ('Sample 1 SE Mean', s1['se_mean'], 'se1'),
        ('Sample 2 N', s2['n'], 'n2'),
        ('Sample 2 Mean', s2['mean'], 'm2'),
        ('Sample 2 StDev', s2['stdev'], 'sd2'),
        ('Sample 2 SE Mean', s2['se_mean'], 'se2'),
        ('Difference', result['difference'], 'diff_est'),
        ('SE Difference', result['se_difference'], 'se_diff'),
    ]
    if assume_equal and result.get('pooled_stdev') is not None:
        metrics.append(('Pooled StDev', result['pooled_stdev'], 'pooled_sd'))
    metrics.extend([
        ('DF', result['df'], 'df_val'),
        ('T-Value', result['t_statistic'], 't_val'),
        ('P-Value', result['p_value'], 'p_val'),
    ])
    if result.get('ci_lower') is not None:
        metrics.append(('CI Lower', result['ci_lower'], 'ci_low'))
    if result.get('ci_upper') is not None:
        metrics.append(('CI Upper', result['ci_upper'], 'ci_high'))

    return f"""# Self-contained base-R verification for StatCraft Two-Sample t-Test
# Requires base R only (no external CRAN packages).

s1_name <- {json.dumps(s1_name, ensure_ascii=False)}
s2_name <- {json.dumps(s2_name, ensure_ascii=False)}
x1 <- {_vector(vals1)}
x2 <- {_vector(vals2)}
conf_level <- {repr(conf_level / 100.0)}
hyp_diff <- {repr(hyp_diff)}
assume_equal <- {_r_bool(assume_equal)}
r_alt <- {json.dumps(r_alt)}

n1 <- length(x1); m1 <- mean(x1); sd1 <- sd(x1); se1 <- sd1 / sqrt(n1)
n2 <- length(x2); m2 <- mean(x2); sd2 <- sd(x2); se2 <- sd2 / sqrt(n2)
diff_est <- m1 - m2
pooled_sd <- sqrt(((n1 - 1) * sd1^2 + (n2 - 1) * sd2^2) / (n1 + n2 - 2))

tt <- t.test(x1, x2, alternative = r_alt, mu = hyp_diff, var.equal = assume_equal, conf.level = conf_level)
print(tt)
df_val <- as.numeric(tt$parameter)
t_val <- as.numeric(tt$statistic)
p_val <- as.numeric(tt$p.value)
se_diff <- as.numeric(tt$stderr)
ci_low <- as.numeric(tt$conf.int[1L])
ci_high <- as.numeric(tt$conf.int[2L])

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector([m[1] for m in metrics])}
actual <- c({', '.join(m[2] for m in metrics)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector([m[0] for m in metrics])}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

boxplot(list(x1, x2), names = c(s1_name, s2_name), col = c("#DCEBF5", "#FDE6CC"),
        border = c("#25729C", "#B45309"), ylab = "Value",
        main = paste("Two-Sample t Comparison:", s1_name, "vs", s2_name))
stripchart(list(x1, x2), vertical = TRUE, method = "jitter", add = TRUE, pch = 19, col = "#193354")
"""


def _build_one_sample_t_script(sheet, entry):
    result = entry['result']
    raw_samples = _extract_one_sample_t_data(sheet, entry)
    res_samples = result.get('samples') or []
    if len(res_samples) != len(raw_samples):
        raise ValueError('One-Sample t column count mismatch against saved result.')

    conf_level = float(result.get('confidence_level', 95.0))
    perform_test = bool(result.get('perform_test', True))
    hyp_mean = float(result.get('hypothesized_mean', 0.0))
    r_alt = _alt_to_r(result.get('alternative', 'not_equal'))

    r_blocks = []
    metric_labels = []
    metric_refs = []
    metric_exprs = []
    for idx, ((col_name, vals), s_res) in enumerate(zip(raw_samples, res_samples), 1):
        prefix = '' if len(raw_samples) == 1 else f'{col_name}: '
        r_blocks.append(f"""x_{idx} <- {_vector(vals)}
n_{idx} <- length(x_{idx}); m_{idx} <- mean(x_{idx}); sd_{idx} <- sd(x_{idx}); se_{idx} <- sd_{idx} / sqrt(n_{idx})
tt_{idx} <- t.test(x_{idx}, alternative = r_alt, mu = hyp_mean, conf.level = conf_level)
print(tt_{idx})
df_{idx} <- as.numeric(tt_{idx}$parameter)
t_{idx} <- as.numeric(tt_{idx}$statistic)
p_{idx} <- as.numeric(tt_{idx}$p.value)
ci_low_{idx} <- as.numeric(tt_{idx}$conf.int[1L])
ci_high_{idx} <- as.numeric(tt_{idx}$conf.int[2L])""")
        metric_labels.extend([f'{prefix}N', f'{prefix}Mean', f'{prefix}StDev', f'{prefix}SE Mean', f'{prefix}DF'])
        metric_refs.extend([s_res['n'], s_res['mean'], s_res['sd'], s_res['se_mean'], s_res['df']])
        metric_exprs.extend([f'n_{idx}', f'm_{idx}', f'sd_{idx}', f'se_{idx}', f'df_{idx}'])
        if s_res.get('ci_lower') is not None:
            metric_labels.append(f'{prefix}CI Lower')
            metric_refs.append(s_res['ci_lower'])
            metric_exprs.append(f'ci_low_{idx}')
        if s_res.get('ci_upper') is not None:
            metric_labels.append(f'{prefix}CI Upper')
            metric_refs.append(s_res['ci_upper'])
            metric_exprs.append(f'ci_high_{idx}')
        if perform_test and s_res.get('t_statistic') is not None:
            metric_labels.extend([f'{prefix}T-Value', f'{prefix}P-Value'])
            metric_refs.extend([s_res['t_statistic'], s_res['p_value']])
            metric_exprs.extend([f't_{idx}', f'p_{idx}'])

    plot_block = f"""old <- par(mfrow = c(length(samples_list), 1), mar = c(4, 4, 3, 1))
for (nm in names(samples_list)) {{
  vals <- samples_list[[nm]]
  hist(vals, main = paste("One-Sample t Distribution:", nm), xlab = nm, col = "#DCEBF5", border = "#25729C")
  abline(v = mean(vals), col = "#193354", lwd = 2)
  if ({_r_bool(perform_test)}) abline(v = hyp_mean, col = "#B45309", lwd = 2, lty = 2)
}}
par(old)"""

    sample_list_expr = 'list(' + ', '.join(
        f'{json.dumps(col_name, ensure_ascii=False)} = x_{idx}'
        for idx, (col_name, _) in enumerate(raw_samples, 1)
    ) + ')'

    return f"""# Self-contained base-R verification for StatCraft One-Sample t-Test
# Requires base R only (no external CRAN packages).

conf_level <- {repr(conf_level / 100.0)}
hyp_mean <- {repr(hyp_mean)}
r_alt <- {json.dumps(r_alt)}

{chr(10).join(r_blocks)}
samples_list <- {sample_list_expr}

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector(metric_refs)}
actual <- c({', '.join(metric_exprs)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector(metric_labels)}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

{plot_block}
"""


def _build_paired_t_script(sheet, entry):
    result = entry['result']
    s1_name, vals1, s2_name, vals2 = _extract_paired_t_data(sheet, entry)
    conf_level = float(result.get('confidence_level', 95.0))
    hyp_diff = float(result.get('hypothesized_difference', 0.0))
    r_alt = _alt_to_r(result.get('alternative', 'not_equal'))
    s1 = result['sample1']
    s2 = result['sample2']
    diff_res = result['differences']

    metrics = [
        ('Sample 1 N', s1['n'], 'n_pairs'),
        ('Sample 1 Mean', s1['mean'], 'm1'),
        ('Sample 1 StDev', s1['sd'], 'sd1'),
        ('Sample 2 N', s2['n'], 'n_pairs'),
        ('Sample 2 Mean', s2['mean'], 'm2'),
        ('Sample 2 StDev', s2['sd'], 'sd2'),
        ('Mean Difference', diff_res['mean'], 'md'),
        ('StDev Difference', diff_res['sd'], 'sdd'),
        ('SE Mean Diff', diff_res['se_mean'], 'sed'),
        ('DF', result['df'], 'df_val'),
        ('T-Value', result['t_statistic'], 't_val'),
        ('P-Value', result['p_value'], 'p_val'),
    ]
    if diff_res.get('ci_lower') is not None:
        metrics.append(('CI Lower', diff_res['ci_lower'], 'ci_low'))
    if diff_res.get('ci_upper') is not None:
        metrics.append(('CI Upper', diff_res['ci_upper'], 'ci_high'))

    return f"""# Self-contained base-R verification for StatCraft Paired t-Test
# Requires base R only (no external CRAN packages).

s1_name <- {json.dumps(s1_name, ensure_ascii=False)}
s2_name <- {json.dumps(s2_name, ensure_ascii=False)}
x1 <- {_vector(vals1)}
x2 <- {_vector(vals2)}
conf_level <- {repr(conf_level / 100.0)}
hyp_diff <- {repr(hyp_diff)}
r_alt <- {json.dumps(r_alt)}

n_pairs <- length(x1)
m1 <- mean(x1); sd1 <- sd(x1)
m2 <- mean(x2); sd2 <- sd(x2)
diffs <- x1 - x2
md <- mean(diffs); sdd <- sd(diffs); sed <- sdd / sqrt(n_pairs)

tt <- t.test(x1, x2, paired = TRUE, alternative = r_alt, mu = hyp_diff, conf.level = conf_level)
print(tt)
df_val <- as.numeric(tt$parameter)
t_val <- as.numeric(tt$statistic)
p_val <- as.numeric(tt$p.value)
ci_low <- as.numeric(tt$conf.int[1L])
ci_high <- as.numeric(tt$conf.int[2L])

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector([m[1] for m in metrics])}
actual <- c({', '.join(m[2] for m in metrics)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector([m[0] for m in metrics])}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

old <- par(mfrow = c(2, 1), mar = c(4, 4, 3, 1))
hist(diffs, col = "#DCEBF5", border = "#25729C",
     main = paste("Paired Differences:", s1_name, "-", s2_name), xlab = "Difference")
abline(v = md, col = "#193354", lwd = 2)
abline(v = hyp_diff, col = "#B45309", lwd = 2, lty = 2)
matplot(rbind(x1, x2), type = "b", pch = 19, col = "#25729C", lty = 1, xaxt = "n",
        ylab = "Measurement", main = "Paired Before / After Profile")
axis(1, at = c(1, 2), labels = c(s1_name, s2_name))
par(old)
"""


def _build_oneway_anova_script(sheet, entry):
    result = entry['result']
    resp_name, factor_name, level_order, rows = _extract_oneway_data(sheet, entry)
    opts = result.get('options') or {}
    equal_var = bool(opts.get('assume_equal_variances', True))
    at = result['anova_table']
    ms = result['model_summary']
    welch = result.get('welch_anova')

    y_vals = [r[2] for r in rows]
    grp_vals = [r[1] for r in rows]

    metrics = [
        ('Factor DF', at['df_factor'], 'df_factor'),
        ('Factor SS', at['ss_factor'], 'ss_factor'),
        ('Factor MS', at['ms_factor'], 'ms_factor'),
        ('Error DF', at['df_error'], 'df_error'),
        ('Error SS', at['ss_error'], 'ss_error'),
        ('Error MS', at['ms_error'], 'ms_error'),
        ('Total DF', at['df_total'], 'df_total'),
        ('Total SS', at['ss_total'], 'ss_total'),
        ('F-Value', at['f_value'], 'f_val'),
        ('P-Value', at['p_value'], 'p_val'),
        ('Pooled StDev', ms['s'], 's_pooled'),
        ('R-sq (%)', ms['r_sq'], 'r_sq'),
        ('R-sq(adj) (%)', ms['r_sq_adj'], 'r_sq_adj'),
    ]

    for idx, m_row in enumerate(result.get('means') or [], 1):
        lv = m_row['level']
        metrics.extend([
            (f'Group {lv} N', m_row['n'], f'grp_n[{idx}L]'),
            (f'Group {lv} Mean', m_row['mean'], f'grp_mean[{idx}L]'),
            (f'Group {lv} StDev', m_row['stdev'], f'grp_sd[{idx}L]'),
        ])

    welch_code = ''
    if not equal_var and isinstance(welch, dict):
        welch_code = """w_res <- oneway.test(y ~ grp, var.equal = FALSE)
print(w_res)
welch_f <- as.numeric(w_res$statistic)
welch_df1 <- as.numeric(w_res$parameter[1L])
welch_df2 <- as.numeric(w_res$parameter[2L])
welch_p <- as.numeric(w_res$p.value)"""
        metrics.extend([
            ('Welch F-Value', welch['f'], 'welch_f'),
            ('Welch DF Num', welch['df_num'], 'welch_df1'),
            ('Welch DF Den', welch['df_den'], 'welch_df2'),
            ('Welch P-Value', welch['p_value'], 'welch_p'),
        ])

    tukey_data = (result.get('comparisons') or {}).get('tukey')
    tukey_code = ''
    if isinstance(tukey_data, dict) and tukey_data.get('tests'):
        conf_tukey = float(tukey_data.get('simultaneous_confidence', 95.0)) / 100.0
        idx_map = {lv: i + 1 for i, lv in enumerate(level_order)}
        pair_checks = []
        for t_idx, item in enumerate(tukey_data['tests'], 1):
            i1 = idx_map[item['level_i']]
            i2 = idx_map[item['level_j']]
            lbl = item.get('pair_label', f"{item['level_i']} - {item['level_j']}")
            pair_checks.append(
                f"tk_diff_{t_idx} <- grp_mean[{i1}L] - grp_mean[{i2}L]\n"
                f"tk_se_{t_idx} <- s_pooled * sqrt(0.5 * (1.0 / grp_n[{i1}L] + 1.0 / grp_n[{i2}L]))\n"
                f"tk_p_{t_idx} <- ptukey(abs(tk_diff_{t_idx}) / tk_se_{t_idx}, k_levels, df_error, lower.tail = FALSE)"
            )
            metrics.extend([
                (f'Tukey Diff ({lbl})', item['difference'], f'tk_diff_{t_idx}'),
                (f'Tukey Adj P ({lbl})', item['adjusted_p'], f'tk_p_{t_idx}'),
            ])
        tukey_code = (
            f"print(TukeyHSD(fit, conf.level = {repr(conf_tukey)}))\n"
            + '\n'.join(pair_checks)
        )

    return f"""# Self-contained base-R verification for StatCraft One-Way ANOVA
# Requires base R only (no external CRAN packages).

level_order <- {_r_str_vector(level_order)}
y <- {_vector(y_vals)}
grp <- factor({_r_str_vector(grp_vals)}, levels = level_order)
k_levels <- nlevels(grp)

fit <- aov(y ~ grp)
tbl <- anova(fit)
print(tbl)

df_factor <- as.numeric(tbl[1L, "Df"])
ss_factor <- as.numeric(tbl[1L, "Sum Sq"])
ms_factor <- as.numeric(tbl[1L, "Mean Sq"])
df_error <- as.numeric(tbl[2L, "Df"])
ss_error <- as.numeric(tbl[2L, "Sum Sq"])
ms_error <- as.numeric(tbl[2L, "Mean Sq"])
df_total <- df_factor + df_error
ss_total <- ss_factor + ss_error
f_val <- as.numeric(tbl[1L, "F value"])
p_val <- as.numeric(tbl[1L, "Pr(>F)"])
s_pooled <- sqrt(ms_error)
r_sq <- 100.0 * ss_factor / ss_total
r_sq_adj <- 100.0 * (1.0 - ms_error / (ss_total / df_total))

grp_n <- as.numeric(tapply(y, grp, length))
grp_mean <- as.numeric(tapply(y, grp, mean))
grp_sd <- as.numeric(tapply(y, grp, sd))
{welch_code}
{tukey_code}

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector([m[1] for m in metrics])}
actual <- c({', '.join(m[2] for m in metrics)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector([m[0] for m in metrics])}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

old <- par(mfrow = c(2, 1), mar = c(4, 4, 3, 1))
boxplot(y ~ grp, col = "#DCEBF5", border = "#25729C",
        xlab = {json.dumps(factor_name, ensure_ascii=False)},
        ylab = {json.dumps(resp_name, ensure_ascii=False)},
        main = paste("One-Way ANOVA:", {json.dumps(resp_name, ensure_ascii=False)}, "by", {json.dumps(factor_name, ensure_ascii=False)}))
plot(seq_along(level_order), grp_mean, type = "b", pch = 19, col = "#193354", xaxt = "n",
     xlab = {json.dumps(factor_name, ensure_ascii=False)}, ylab = "Group Mean",
     main = "Group Means Interval Overview")
axis(1, at = seq_along(level_order), labels = level_order)
par(old)
"""


def _extract_twoway_data(sheet, entry):
    params = entry.get('recipe', {}).get('parameters', {})
    result = entry.get('result', {})
    if not _is_twoway_balanced(result):
        raise ValueError('Verification supports balanced Two-Way ANOVA designs with positive residual variance.')
    r_idx = int(params['response_index'])
    fa_idx = int(params['factor_a_index'])
    fb_idx = int(params['factor_b_index'])
    resp_col = sheet.columns[r_idx]
    fa_col = sheet.columns[fa_idx]
    fb_col = sheet.columns[fb_idx]
    n_raw = min(len(resp_col.values), len(fa_col.values), len(fb_col.values))
    rows = []
    for r in range(n_raw):
        yv = normalize_numeric(resp_col.values[r])
        av = fa_col.values[r]
        bv = fb_col.values[r]
        if yv is None or av is None or bv is None:
            continue
        a_s = str(av).strip()
        b_s = str(bv).strip()
        if not a_s or not b_s:
            continue
        rows.append((r + 1, a_s, b_s, float(yv)))
    return resp_col.name, fa_col.name, fb_col.name, result['levels_a'], result['levels_b'], rows


def _build_rsm_script(sheet, entry):
    params = entry.get('recipe', {}).get('parameters', {})
    result = entry.get('result', {})
    if params.get('block_index') is not None:
        raise ValueError('R verification supports unblocked Response Surface designs.')
    if result.get('status') == 'exact_fit':
        raise ValueError('Response Surface verification requires positive residual degrees of freedom and variance.')

    resp_idx = int(params['response_index'])
    factor_indices = list(params['factor_indices'])
    codes = result['coding_information']
    terms = result['terms']
    rows = list(result['row_indices'])
    resp_col = sheet.columns[resp_idx]
    f_cols = [sheet.columns[i] for i in factor_indices]
    y_vals = [float(normalize_numeric(resp_col.values[r])) for r in rows]

    encoded = [
        [(float(normalize_numeric(col.values[r])) - code['center']) / code['half_range'] for r in rows]
        for col, code in zip(f_cols, codes)
    ]
    design_cols = []
    for term in terms:
        vec = [1.0] * len(rows)
        for idx in term:
            vec = [a * b for a, b in zip(vec, encoded[idx])]
        design_cols.append(vec)

    coefficients = result['coefficients']
    if len(design_cols) + 1 != len(coefficients):
        raise ValueError('Saved Response Surface terms do not match verification design matrix.')

    cell_labels = [
        '|'.join(repr(float(normalize_numeric(col.values[r]))) for col in f_cols)
        for r in rows
    ]

    metrics = [(c['name'], c['estimate']) for c in coefficients]
    actual_exprs = [f'unname(coef(fit))[{i + 1}L]' for i in range(len(coefficients))]

    metrics.extend([
        ('Residual SS', result['ss_error']),
        ('Residual DF', result['df_error']),
        ('Residual StDev (S)', result['residual_stdev']),
        ('R-squared', result['r_squared']),
        ('Adjusted R-squared', result['adjusted_r_squared']),
        ('Model F-Value', result['f']),
    ])
    actual_exprs.extend([
        'deviance(fit)',
        'df.residual(fit)',
        'summary(fit)$sigma',
        'summary(fit)$r.squared',
        'summary(fit)$adj.r.squared',
        'unname(summary(fit)$fstatistic["value"])',
    ])

    lof = result.get('lack_of_fit') or {}
    pe = result.get('pure_error') or {}
    has_lof = (
        (lof.get('df') or 0) > 0
        and (pe.get('df') or 0) > 0
        and (pe.get('ms') or 0) > 0
        and lof.get('f') is not None
    )
    lof_code = ''
    if has_lof:
        lof_code = f"""cell_grp <- factor({_r_str_vector(cell_labels)})
fit_full <- lm(y ~ cell_grp)
pe_df <- df.residual(fit_full)
pe_ss <- deviance(fit_full)
lof_df <- df.residual(fit) - pe_df
lof_ss <- deviance(fit) - pe_ss
lof_f <- (lof_ss / lof_df) / (pe_ss / pe_df)
lof_p <- pf(lof_f, lof_df, pe_df, lower.tail = FALSE)"""
        metrics.extend([
            ('Pure Error DF', pe['df']),
            ('Pure Error SS', pe['ss']),
            ('Lack-of-Fit DF', lof['df']),
            ('Lack-of-Fit SS', lof['ss']),
            ('Lack-of-Fit F', lof['f']),
            ('Lack-of-Fit P', lof['p_value']),
        ])
        actual_exprs.extend(['pe_df', 'pe_ss', 'lof_df', 'lof_ss', 'lof_f', 'lof_p'])

    design_vectors = ',\n  '.join(_vector(col) for col in design_cols)
    term_names = [c['name'] for c in coefficients[1:]]

    return f"""# Self-contained base-R verification for StatCraft Response Surface Regression
# Requires base R only (no external CRAN packages).

worksheet_row <- {_r_int_vector([r + 1 for r in rows])}
y <- {_vector(y_vals)}
x <- cbind(
  {design_vectors}
)
colnames(x) <- paste0("Term", seq_len(ncol(x)))
data <- data.frame(worksheet_row = worksheet_row, y = y, x)
fit <- lm(reformulate(colnames(x), response = "y"), data = data, na.action = na.fail)
print(summary(fit))
{lof_code}

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R (terms: {', '.join(term_names)})\\n")
reference <- {_vector([m[1] for m in metrics])}
actual <- c({', '.join(actual_exprs)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector([m[0] for m in metrics])}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

old <- par(mfrow = c(1, 2))
plot(fit, which = c(1, 2))
par(old)
"""


def _build_twoway_anova_script(sheet, entry):
    result = entry['result']
    resp_name, fa_name, fb_name, levels_a, levels_b, rows = _extract_twoway_data(sheet, entry)
    fit_int = bool(result.get('fit_interaction', True))

    fa_vals = [r[1] for r in rows]
    fb_vals = [r[2] for r in rows]
    y_vals = [r[3] for r in rows]
    err_idx = 4 if fit_int else 3

    metrics = [
        (f'{fa_name} DF', result['df_a'], 'as.numeric(tbl[1L, "Df"])'),
        (f'{fa_name} SS', result['ss_a'], 'as.numeric(tbl[1L, "Sum Sq"])'),
        (f'{fa_name} MS', result['ms_a'], 'as.numeric(tbl[1L, "Mean Sq"])'),
        (f'{fa_name} F', result['f_a'], 'as.numeric(tbl[1L, "F value"])'),
        (f'{fa_name} P', result['p_a'], 'as.numeric(tbl[1L, "Pr(>F)"])'),
        (f'{fb_name} DF', result['df_b'], 'as.numeric(tbl[2L, "Df"])'),
        (f'{fb_name} SS', result['ss_b'], 'as.numeric(tbl[2L, "Sum Sq"])'),
        (f'{fb_name} MS', result['ms_b'], 'as.numeric(tbl[2L, "Mean Sq"])'),
        (f'{fb_name} F', result['f_b'], 'as.numeric(tbl[2L, "F value"])'),
        (f'{fb_name} P', result['p_b'], 'as.numeric(tbl[2L, "Pr(>F)"])'),
    ]
    if fit_int and result.get('df_ab', 0) > 0:
        metrics.extend([
            ('Interaction DF', result['df_ab'], 'as.numeric(tbl[3L, "Df"])'),
            ('Interaction SS', result['ss_ab'], 'as.numeric(tbl[3L, "Sum Sq"])'),
            ('Interaction MS', result['ms_ab'], 'as.numeric(tbl[3L, "Mean Sq"])'),
            ('Interaction F', result['f_ab'], 'as.numeric(tbl[3L, "F value"])'),
            ('Interaction P', result['p_ab'], 'as.numeric(tbl[3L, "Pr(>F)"])'),
        ])
    metrics.extend([
        ('Error DF', result['df_error'], f'as.numeric(tbl[{err_idx}L, "Df"])'),
        ('Error SS', result['ss_error'], f'as.numeric(tbl[{err_idx}L, "Sum Sq"])'),
        ('Error MS', result['ms_error'], f'as.numeric(tbl[{err_idx}L, "Mean Sq"])'),
        ('Total DF', result['df_total'], 'df_total'),
        ('Total SS', result['ss_total'], 'ss_total'),
        ('S', result['s'], 's_val'),
        ('R-squared', result['r_squared'], 'r_sq'),
        ('Adjusted R-squared', result['adjusted_r_squared'], 'r_sq_adj'),
    ])

    formula_str = 'y ~ fa * fb' if fit_int else 'y ~ fa + fb'
    return f"""# Self-contained base-R verification for StatCraft Balanced Two-Way ANOVA
# Requires base R only (no external CRAN packages).

y <- {_vector(y_vals)}
fa <- factor({_r_str_vector(fa_vals)}, levels = {_r_str_vector(levels_a)})
fb <- factor({_r_str_vector(fb_vals)}, levels = {_r_str_vector(levels_b)})

fit <- aov({formula_str})
tbl <- anova(fit)
print(tbl)

ss_err <- as.numeric(tbl[{err_idx}L, "Sum Sq"])
ms_err <- as.numeric(tbl[{err_idx}L, "Mean Sq"])
df_total <- sum(as.numeric(tbl[, "Df"]))
ss_total <- sum(as.numeric(tbl[, "Sum Sq"]))
s_val <- sqrt(ms_err)
r_sq <- (ss_total - ss_err) / ss_total
r_sq_adj <- 1.0 - (ms_err / (ss_total / df_total))

cat("Runtime\\n")
print(sessionInfo())

cat("\\nStatCraft versus R\\n")
reference <- {_vector([m[1] for m in metrics])}
actual <- c({', '.join(m[2] for m in metrics)})
difference <- actual - reference
limit <- 1e-7 + 1e-6 * abs(reference)
matches <- is.finite(difference) & abs(difference) <= limit
comparison <- data.frame(Metric = {_r_str_vector([m[0] for m in metrics])}, StatCraft = reference,
                         R = actual, Difference = difference, WithinTolerance = matches)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

old <- par(mfrow = c(2, 1), mar = c(4, 4, 3, 1))
interaction.plot(fa, fb, y, type = "b", pch = 19, col = seq_along(levels(fb)),
                 xlab = {json.dumps(fa_name, ensure_ascii=False)},
                 ylab = {json.dumps(resp_name, ensure_ascii=False)},
                 trace.label = {json.dumps(fb_name, ensure_ascii=False)},
                 main = paste("Interaction Plot:", {json.dumps(resp_name, ensure_ascii=False)}))
boxplot(y ~ interaction(fa, fb), col = "#DCEBF5", border = "#25729C",
        ylab = {json.dumps(resp_name, ensure_ascii=False)},
        main = paste("Cell Distributions:", {json.dumps(fa_name, ensure_ascii=False)}, "x", {json.dumps(fb_name, ensure_ascii=False)}))
par(old)
"""


def _num_vector(values):
    return 'c(' + ', '.join(_r_num(v) for v in values) + ')'


def _build_correlation_script(sheet, entry):
    params = entry.get('recipe', {}).get('parameters', {})
    result = entry.get('result', {})
    indices = list(params.get('indices') or [])
    method = str(result.get('method', params.get('method', 'Pearson')))
    missing = str(params.get('missing', 'Pairwise'))
    confidence = float(result.get('confidence', params.get('confidence', 0.95)))

    cols = [sheet.columns[i] for i in indices]
    col_names = [c.name for c in cols]
    raw_cols = [[normalize_numeric(v) for v in c.numeric_values(True)] for c in cols]
    max_len = max((len(c) for c in raw_cols), default=0)
    padded = [c + [None] * (max_len - len(c)) for c in raw_cols]

    col_defs = '\n'.join(f'x_{i + 1} <- {_num_vector(vals)}' for i, vals in enumerate(padded))
    df_cols = ', '.join(f'x_{i + 1}' for i in range(len(padded)))

    name_to_idx = {name: i + 1 for i, name in enumerate(col_names)}
    valid_records = [rec for rec in (result.get('correlations') or []) if rec.get('correlation') is not None]
    if not valid_records:
        raise ValueError('Correlation verification requires at least one valid pair.')

    lines = [
        f'# Self-contained base-R verification for StatCraft {method} Correlation',
        '# Requires base R only (no external CRAN packages).',
        '',
        col_defs,
        f'df_all <- data.frame({df_cols})',
        f'colnames(df_all) <- {_r_str_vector(col_names)}',
    ]
    if missing == 'Listwise':
        lines.append('df_use <- df_all[complete.cases(df_all), , drop = FALSE]')
    else:
        lines.append('df_use <- df_all')

    metrics = []
    actual_exprs = []
    lines.append('')
    for idx, rec in enumerate(valid_records, 1):
        v1, v2 = rec['variable_1'], rec['variable_2']
        i1, i2 = name_to_idx[v1], name_to_idx[v2]
        pair_label = f'{v1} vs {v2}'
        lines.append(f'ok_{idx} <- complete.cases(df_use[, c({i1}L, {i2}L)])')
        lines.append(f'x1_{idx} <- df_use[ok_{idx}, {i1}L]')
        lines.append(f'x2_{idx} <- df_use[ok_{idx}, {i2}L]')
        if method == 'Pearson':
            lines.append(f'ct_{idx} <- cor.test(x1_{idx}, x2_{idx}, method = "pearson", conf.level = {repr(confidence)})')
            lines.append(f'r_{idx} <- unname(ct_{idx}$estimate)')
            lines.append(f'p_{idx} <- ct_{idx}$p.value')
            lines.append(f'ci_lo_{idx} <- ct_{idx}$conf.int[1L]')
            lines.append(f'ci_hi_{idx} <- ct_{idx}$conf.int[2L]')
            metrics.extend([
                (f'{pair_label} (r)', rec['correlation']),
                (f'{pair_label} (P-Value)', rec['p_value']),
                (f'{pair_label} (CI Low)', rec['ci_low']),
                (f'{pair_label} (CI High)', rec['ci_high']),
            ])
            actual_exprs.extend([f'r_{idx}', f'p_{idx}', f'ci_lo_{idx}', f'ci_hi_{idx}'])
        else:
            lines.append(f'ct_{idx} <- cor.test(x1_{idx}, x2_{idx}, method = "spearman", exact = FALSE)')
            lines.append(f'r_{idx} <- unname(ct_{idx}$estimate)')
            lines.append(f'n_{idx} <- length(x1_{idx})')
            # Match SciPy spearmanr two-sided t-approximation p-value
            lines.append(f't_{idx} <- r_{idx} * sqrt((n_{idx} - 2) / (1 - r_{idx}^2))')
            lines.append(f'p_{idx} <- if (abs(r_{idx}) >= 1) 0.0 else 2 * pt(-abs(t_{idx}), df = n_{idx} - 2)')
            metrics.extend([
                (f'{pair_label} (rho)', rec['correlation']),
                (f'{pair_label} (P-Value)', rec['p_value']),
            ])
            actual_exprs.extend([f'r_{idx}', f'p_{idx}'])

    lines.extend([
        '',
        'expected <- ' + _vector([val for _, val in metrics]),
        'actual <- c(' + ', '.join(actual_exprs) + ')',
        'difference <- abs(actual - expected)',
        'matches <- difference <= 1e-6',
        'comparison <- data.frame(',
        '  Metric = ' + _r_str_vector([label for label, _ in metrics]) + ',',
        '  StatCraft = expected, R = actual, Difference = difference, WithinTolerance = matches',
        ')',
        'print(comparison, row.names = FALSE, digits = 10)',
        'cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")',
        '',
        f'pairs(df_use, main = {json.dumps(f"{method} Correlation Matrix", ensure_ascii=False)}, pch = 19, col = "#25729C")',
    ])
    return '\n'.join(lines) + '\n'


def _build_fitted_line_script(sheet, entry):
    params = entry.get('recipe', {}).get('parameters', {})
    result = entry.get('result', {})
    resp_idx = int(params['response_index'])
    pred_idx = int(params['predictor_index'])
    degree = int(result['degree'])
    confidence = float(result.get('confidence', params.get('confidence', 0.95)))

    resp_col = sheet.columns[resp_idx]
    pred_col = sheet.columns[pred_idx]
    x_vals, y_vals = [], []
    for xv, yv in zip(pred_col.values, resp_col.values):
        nx = normalize_numeric(xv)
        ny = normalize_numeric(yv)
        if nx is not None and ny is not None:
            x_vals.append(float(nx))
            y_vals.append(float(ny))

    coefs = result['coefficients']
    anova_reg = result['anova']['regression']
    metrics = []
    actual_exprs = []
    for i, c in enumerate(coefs):
        metrics.append((f"{c['term']} (Coef)", c['coef']))
        metrics.append((f"{c['term']} (SE)", c['se_coef']))
        actual_exprs.append(f'unname(coef(fit))[{i + 1}L]')
        actual_exprs.append(f'unname(coef(sm)[{i + 1}L, 2L])')

    metrics.extend([
        ('S', result['s']),
        ('R-sq', result['r_squared']),
        ('R-sq(adj)', result['r_squared_adj']),
        ('Regression SS', anova_reg['ss']),
        ('Regression F', anova_reg['f']),
        ('Regression P', anova_reg['p']),
        ('Error SS', result['anova']['error']['ss']),
    ])
    actual_exprs.extend([
        'sm$sigma',
        'sm$r.squared',
        'sm$adj.r.squared',
        'reg_ss',
        'reg_f',
        'reg_p',
        'deviance(fit)',
    ])

    return f"""# Self-contained base-R verification for StatCraft Fitted Line Plot (degree = {degree})
# Requires base R only (no external CRAN packages).

x <- {_vector(x_vals)}
y <- {_vector(y_vals)}
fit <- lm(y ~ poly(x, {degree}L, raw = TRUE))
sm <- summary(fit)
av <- anova(fit)
reg_ss <- av[1L, "Sum Sq"]
reg_ms <- reg_ss / {degree}L
reg_f <- reg_ms / (sm$sigma^2)
reg_p <- pf(reg_f, {degree}L, df.residual(fit), lower.tail = FALSE)
print(sm)

expected <- {_vector([val for _, val in metrics])}
actual <- c({', '.join(actual_exprs)})
difference <- abs(actual - expected)
matches <- difference <= 1e-6
comparison <- data.frame(
  Metric = {_r_str_vector([label for label, _ in metrics])},
  StatCraft = expected, R = actual, Difference = difference, WithinTolerance = matches
)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

grid_x <- seq(min(x), max(x), length.out = 120L)
pred_ci <- predict(fit, newdata = data.frame(x = grid_x), interval = "confidence", level = {repr(confidence)})
pred_pi <- predict(fit, newdata = data.frame(x = grid_x), interval = "prediction", level = {repr(confidence)})
ylim <- range(c(y, pred_pi[, "lwr"], pred_pi[, "upr"]), finite = TRUE)
plot(x, y, pch = 19, col = "#25729C", ylim = ylim,
     xlab = {json.dumps(pred_col.name, ensure_ascii=False)},
     ylab = {json.dumps(resp_col.name, ensure_ascii=False)},
     main = paste("Fitted Line Plot:", {json.dumps(resp_col.name, ensure_ascii=False)}, "vs", {json.dumps(pred_col.name, ensure_ascii=False)}))
lines(grid_x, pred_ci[, "fit"], col = "#C0392B", lwd = 2)
lines(grid_x, pred_ci[, "lwr"], col = "#2E8B57", lty = 2)
lines(grid_x, pred_ci[, "upr"], col = "#2E8B57", lty = 2)
lines(grid_x, pred_pi[, "lwr"], col = "#7F8C8D", lty = 3)
lines(grid_x, pred_pi[, "upr"], col = "#7F8C8D", lty = 3)
"""


def _build_time_weighted_script(sheet, entry):
    from .time_weighted_control_engine import organize_subgroups

    params = entry.get('recipe', {}).get('parameters', {})
    result = entry.get('result', {})
    settings = params.get('settings') or {}
    chart_type = str(result.get('chart_type', 'EWMA')).upper()
    cols = settings.get('columns') or []
    arranged_mode = int(settings.get('arranged_mode', 0))
    subgroup_spec = settings.get('subgroup_spec', 1)

    def _get_vals(name_or_idx):
        if isinstance(name_or_idx, int) and 0 <= name_or_idx < len(sheet.columns):
            return sheet.columns[name_or_idx].values
        for col in sheet.columns:
            if col.name == name_or_idx:
                return col.values
        return []

    if arranged_mode == 1:
        subgroups, sizes = organize_subgroups(
            data=[],
            rows_are_subgroups=True,
            data_columns=[_get_vals(c) for c in cols],
        )
    else:
        subgroups, sizes = organize_subgroups(
            data=_get_vals(cols[0]),
            subgroup_size=subgroup_spec,
        )

    omit = set(int(x) for x in (result.get('omit_subgroups') or []))
    method = str(result.get('estimation_method', 'pooled_stdev')).lower()
    hist_mean = result.get('historical_mean') if chart_type == 'EWMA' else None
    hist_sigma = result.get('historical_sigma')
    tgt_opt = (settings.get('options') or {}).get('target', settings.get('target'))

    subgroup_r = ',\n  '.join(_vector(g) for g in subgroups)
    omit_r = 'c(' + ', '.join(f'{i}L' for i in sorted(omit)) + ')' if omit else 'integer(0)'
    d2_2 = float(_sub_d2(2))
    disp_sizes = [len(g) for i, g in enumerate(subgroups) if (i + 1) not in omit and len(g) >= 2]
    avg_n = max(2, min(50, int(round(sum(disp_sizes) / len(disp_sizes))))) if disp_sizes else 2
    d2_avg = float(_sub_d2(avg_n))

    sigma_block = f"""c4_fn <- function(m) sqrt(2 / (m - 1)) * exp(lgamma(m / 2) - lgamma((m - 1) / 2))
included <- which(!(seq_along(subgroups) %in% omit_idx) & sizes >= 1L)
if (length(included) == 0L) included <- seq_along(subgroups)
if (all(sizes[included] == 1L)) {{
  vals1 <- vapply(subgroups[included], function(g) g[1L], numeric(1))
  sigma_est <- if (length(vals1) < 2L) 1.0 else mean(abs(diff(vals1))) / {repr(d2_2)}
}} else {{
  disp_idx <- included[sizes[included] >= 2L]
  if (length(disp_idx) == 0L) {{
    sigma_est <- if (length(included) > 1L) sd(means[included]) else 1.0
  }} else if ({json.dumps(method)} == "rbar") {{
    rbar <- mean(vapply(subgroups[disp_idx], function(g) diff(range(g)), numeric(1)))
    sigma_est <- rbar / {repr(d2_avg)}
  }} else if ({json.dumps(method)} == "sbar") {{
    sbar <- mean(vapply(subgroups[disp_idx], sd, numeric(1)))
    sigma_est <- sbar / c4_fn({avg_n}L)
  }} else {{
    sum_ss <- sum(vapply(subgroups[disp_idx], function(g) (length(g) - 1L) * var(g), numeric(1)))
    total_df <- sum(sizes[disp_idx] - 1L)
    sigma_est <- if (total_df > 0L) sqrt(sum_ss / total_df) / c4_fn(total_df + 1L) else 1.0
  }}
}}
if (!is.finite(sigma_est) || sigma_est <= 0) sigma_est <- 1.0"""

    if hist_sigma is not None and float(hist_sigma) > 0:
        sigma_init = f'sigma_est <- {repr(float(hist_sigma))}'
    else:
        sigma_init = sigma_block

    if chart_type == 'EWMA':
        lam = float(result['weight'])
        k_sig = float(result['k_sigma'])
        cl_init = (
            f'cl <- {repr(float(hist_mean))}'
            if hist_mean is not None
            else 'cl <- sum(sizes[included] * means[included]) / sum(sizes[included])'
        )
        metrics = [
            ('Center Line', result['center_line']),
            ('Sigma', result['sigma']),
        ]
        actual_exprs = ['cl', 'sigma_est']
        for i, (zv, uv, lv) in enumerate(zip(result['values'], result['ucl'], result['lcl']), 1):
            metrics.extend([
                (f'EWMA[{i}]', zv),
                (f'UCL[{i}]', uv),
                (f'LCL[{i}]', lv),
            ])
            actual_exprs.extend([f'z_vals[{i}L]', f'ucl_vals[{i}L]', f'lcl_vals[{i}L]'])

        return f"""# Self-contained base-R verification for StatCraft EWMA Control Chart
# Requires base R only (no external CRAN packages).

subgroups <- list(
  {subgroup_r}
)
sizes <- lengths(subgroups)
means <- vapply(subgroups, mean, numeric(1))
omit_idx <- {omit_r}
included <- which(!(seq_along(subgroups) %in% omit_idx) & sizes >= 1L)
if (length(included) == 0L) included <- seq_along(subgroups)
{cl_init}
{sigma_init}

lam <- {repr(lam)}
k_sigma <- {repr(k_sig)}
m <- length(subgroups)
z_vals <- numeric(m)
ucl_vals <- numeric(m)
lcl_vals <- numeric(m)
prev_z <- cl
cum_term <- 0.0
for (i in seq_len(m)) {{
  ni <- max(1L, sizes[i])
  prev_z <- lam * means[i] + (1.0 - lam) * prev_z
  z_vals[i] <- prev_z
  cum_term <- (1.0 - lam)^2 * cum_term + (lam^2) / ni
  se_z <- sqrt(max(0.0, (sigma_est^2) * cum_term))
  ucl_vals[i] <- cl + k_sigma * se_z
  lcl_vals[i] <- cl - k_sigma * se_z
}}

expected <- {_vector([v for _, v in metrics])}
actual <- c({', '.join(actual_exprs)})
difference <- abs(actual - expected)
matches <- difference <= 1e-6
comparison <- data.frame(
  Metric = {_r_str_vector([k for k, _ in metrics])},
  StatCraft = expected, R = actual, Difference = difference, WithinTolerance = matches
)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

ylim <- range(c(z_vals, ucl_vals, lcl_vals), finite = TRUE)
plot(seq_len(m), z_vals, type = "o", pch = 19, col = "#25729C", ylim = ylim,
     xlab = "Subgroup", ylab = "EWMA", main = "EWMA Control Chart")
abline(h = cl, col = "#2E8B57", lwd = 1.5)
lines(seq_len(m), ucl_vals, col = "#C0392B", lty = 2, type = "s")
lines(seq_len(m), lcl_vals, col = "#C0392B", lty = 2, type = "s")
"""

    # CUSUM
    h_val = float(result['h'])
    k_val = float(result['k'])
    use_fir = bool(result.get('use_fir', False))
    fir_val = float(result.get('fir', 0.0))
    reset_ooc = bool(result.get('reset', False))
    target_init = (
        f'target_val <- {repr(float(tgt_opt))}'
        if tgt_opt is not None
        else 'target_val <- sum(sizes[included] * means[included]) / sum(sizes[included])'
    )
    metrics = [
        ('Target', result['target']),
        ('Sigma', result['sigma']),
    ]
    actual_exprs = ['target_val', 'sigma_est']
    for i, (cp, cm) in enumerate(zip(result['c_plus'], result['c_minus']), 1):
        metrics.extend([(f'C+[{i}]', cp), (f'C-[{i}]', cm)])
        actual_exprs.extend([f'c_plus[{i}L]', f'c_minus[{i}L]'])

    return f"""# Self-contained base-R verification for StatCraft Tabular CUSUM Control Chart
# Requires base R only (no external CRAN packages).

subgroups <- list(
  {subgroup_r}
)
sizes <- lengths(subgroups)
means <- vapply(subgroups, mean, numeric(1))
omit_idx <- {omit_r}
included <- which(!(seq_along(subgroups) %in% omit_idx) & sizes >= 1L)
if (length(included) == 0L) included <- seq_along(subgroups)
{target_init}
{sigma_init}

h_val <- {repr(h_val)}
k_val <- {repr(k_val)}
use_fir <- {'TRUE' if use_fir else 'FALSE'}
fir_val <- {repr(fir_val)}
reset_ooc <- {'TRUE' if reset_ooc else 'FALSE'}

m <- length(subgroups)
c_plus <- numeric(m)
c_minus <- numeric(m)
prev_cp <- if (use_fir) fir_val else 0.0
prev_cm <- if (use_fir) fir_val else 0.0
for (i in seq_len(m)) {{
  ni <- max(1L, sizes[i])
  se_i <- sigma_est / sqrt(ni)
  yi <- (means[i] - target_val) / se_i
  cp <- max(0.0, yi - k_val + prev_cp)
  cm <- max(0.0, -yi - k_val + prev_cm)
  c_plus[i] <- cp
  c_minus[i] <- cm
  if ((cp > h_val || cm > h_val) && reset_ooc) {{
    prev_cp <- if (use_fir) fir_val else 0.0
    prev_cm <- if (use_fir) fir_val else 0.0
  }} else {{
    prev_cp <- cp
    prev_cm <- cm
  }}
}}

expected <- {_vector([v for _, v in metrics])}
actual <- c({', '.join(actual_exprs)})
difference <- abs(actual - expected)
matches <- difference <= 1e-6
comparison <- data.frame(
  Metric = {_r_str_vector([k for k, _ in metrics])},
  StatCraft = expected, R = actual, Difference = difference, WithinTolerance = matches
)
print(comparison, row.names = FALSE, digits = 10)
cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")

ylim <- range(c(c_plus, -c_minus, h_val, -h_val), finite = TRUE)
plot(seq_len(m), c_plus, type = "o", pch = 19, col = "#25729C", ylim = ylim,
     xlab = "Subgroup", ylab = "CUSUM", main = "Tabular CUSUM Chart")
lines(seq_len(m), -c_minus, type = "o", pch = 17, col = "#8E44AD")
abline(h = c(h_val, -h_val), col = "#C0392B", lty = 2)
abline(h = 0, col = "#2E8B57")
"""


def _build_operating_window_script(sheet, entry):
    from .optimizer import _fit_model_bundle

    result = entry.get('result', {})
    responses = result.get('responses') or []
    drifts_map = {
        str(d['name']): float(d.get('delta', 0.0))
        for d in (result.get('drifts') or [])
    }

    lines = [
        '# Self-contained base-R verification for StatCraft 3D Operating Window',
        '# Requires base R only (no external CRAN packages).',
        '',
        'raw_margin <- function(val, lo, hi) {',
        '  m <- numeric(0)',
        '  if (!is.na(lo)) m <- c(m, val - lo)',
        '  if (!is.na(hi)) m <- c(m, hi - val)',
        '  if (length(m) == 0L) Inf else min(m)',
        '}',
        '',
    ]

    metrics = []
    actual_exprs = []

    for r_k, r_spec in enumerate(responses, 1):
        bundle = _fit_model_bundle(sheet, r_spec['model_recipe'])
        m_res = bundle['result']
        if bundle['action'] not in ('analyze_response_surface', 'analyze_factorial', 'analyze_factorial_terms', 'multiple_regression'):
            raise ValueError(f"R verification for Operating Window supports continuous RSM, factorial, and OLS models (got {bundle['action']!r}).")
        if any(p.get('kind') != 'number' for p in bundle['predictors']):
            raise ValueError('R verification for Operating Window supports continuous numeric predictors.')
        if m_res.get('block_index') is not None or m_res.get('include_blocks'):
            raise ValueError('R verification for Operating Window supports unblocked source models.')

        rows = list(m_res['row_indices'])
        y_col = sheet.columns[int(bundle['response_index'])]
        y_vals = [float(normalize_numeric(y_col.values[r])) for r in rows]
        preds = bundle['predictors']
        pred_names = [p['name'] for p in preds]

        if bundle['action'] == 'multiple_regression':
            codes = [{'center': 0.0, 'half_range': 1.0} for _ in preds]
            terms = [(i,) for i in range(len(preds))]
        else:
            codes = m_res['coding_information']
            terms = m_res['terms']

        encoded = [
            [(float(normalize_numeric(sheet.columns[int(p['index'])].values[r])) - float(c['center'])) / float(c['half_range']) for r in rows]
            for p, c in zip(preds, codes)
        ]
        design_cols = []
        for term in terms:
            vec = [1.0] * len(rows)
            for idx in term:
                vec = [a * b for a, b in zip(vec, encoded[idx])]
            design_cols.append(vec)

        centers_r = _vector([float(c['center']) for c in codes])
        halves_r = _vector([float(c['half_range']) for c in codes])
        deltas_r = _vector([drifts_map.get(name, 0.0) for name in pred_names])
        terms_r = 'list(' + ', '.join('c(' + ', '.join(f'{i + 1}L' for i in t) + ')' for t in terms) + ')'
        design_vectors = ',\n  '.join(_vector(col) for col in design_cols)

        lines.extend([
            f'# --- Response {r_k}: {r_spec["response_name"]} ---',
            f'y_{r_k} <- {_vector(y_vals)}',
            f'xmat_{r_k} <- cbind(\n  {design_vectors}\n)',
            f'colnames(xmat_{r_k}) <- paste0("Term", seq_len(ncol(xmat_{r_k})))',
            f'df_{r_k} <- data.frame(y = y_{r_k}, xmat_{r_k})',
            f'fit_{r_k} <- lm(reformulate(colnames(xmat_{r_k}), response = "y"), data = df_{r_k})',
            f'centers_{r_k} <- {centers_r}',
            f'halves_{r_k} <- {halves_r}',
            f'deltas_{r_k} <- {deltas_r}',
            f'terms_{r_k} <- {terms_r}',
            f'design_df_{r_k} <- function(mat_nat) {{',
            f'  z <- sweep(sweep(as.matrix(mat_nat), 2L, centers_{r_k}, "-"), 2L, halves_{r_k}, "/")',
            f'  out <- matrix(1.0, nrow = nrow(z), ncol = length(terms_{r_k}))',
            f'  for (j in seq_along(terms_{r_k})) {{',
            f'    for (idx in terms_{r_k}[[j]]) out[, j] <- out[, j] * z[, idx]',
            '  }',
            f'  colnames(out) <- paste0("Term", seq_along(terms_{r_k}))',
            '  as.data.frame(out)',
            '}',
        ])

        lo_r = _r_num(r_spec.get('lower'))
        hi_r = _r_num(r_spec.get('upper'))
        for cand_key in ('predicted_optimum', 'robust_setting'):
            cand = result[cand_key]
            cand_resp = next(rr for rr in cand['responses'] if rr['response_name'] == r_spec['response_name'])
            pt_vals = [float(cand['factors'][name]) for name in pred_names]
            pt_r = _vector(pt_vals)
            pfx = f'{cand_key}_{r_k}'
            lines.extend([
                f'{pfx}_pt <- matrix({pt_r}, nrow = 1L)',
                f'{pfx}_pred <- predict(fit_{r_k}, newdata = design_df_{r_k}({pfx}_pt), se.fit = TRUE)',
                f'{pfx}_fit <- unname({pfx}_pred$fit[1L])',
                f'{pfx}_se <- unname({pfx}_pred$se.fit[1L])',
                f'{pfx}_grid_list <- lapply(seq_along(deltas_{r_k}), function(j) {{',
                f'  if (deltas_{r_k}[j] > 0) c({pfx}_pt[1L, j] - deltas_{r_k}[j], {pfx}_pt[1L, j], {pfx}_pt[1L, j] + deltas_{r_k}[j]) else {pfx}_pt[1L, j]',
                '})',
                f'{pfx}_corners <- as.matrix(expand.grid({pfx}_grid_list))',
                f'{pfx}_cpreds <- unname(predict(fit_{r_k}, newdata = design_df_{r_k}({pfx}_corners)))',
                f'{pfx}_dmin <- min({pfx}_cpreds)',
                f'{pfx}_dmax <- max({pfx}_cpreds)',
                f'{pfx}_nom_m <- raw_margin({pfx}_fit, {lo_r}, {hi_r})',
                f'{pfx}_wst_m <- min(vapply({pfx}_cpreds, function(v) raw_margin(v, {lo_r}, {hi_r}), numeric(1)))',
            ])
            lbl = f"{cand['label']} / {r_spec['response_name']}"
            metrics.extend([
                (f'{lbl} (Fit)', cand_resp['fit']),
                (f'{lbl} (SE Fit)', cand_resp['se_fit']),
                (f'{lbl} (Drift Min)', cand_resp['drift_min']),
                (f'{lbl} (Drift Max)', cand_resp['drift_max']),
                (f'{lbl} (Nominal Margin)', cand_resp['nominal_margin']),
                (f'{lbl} (Worst Drift Margin)', cand_resp['worst_drift_margin']),
            ])
            actual_exprs.extend([
                f'{pfx}_fit', f'{pfx}_se', f'{pfx}_dmin', f'{pfx}_dmax', f'{pfx}_nom_m', f'{pfx}_wst_m',
            ])

    lines.extend([
        '',
        'expected <- ' + _vector([v for _, v in metrics]),
        'actual <- c(' + ', '.join(actual_exprs) + ')',
        'difference <- abs(actual - expected)',
        'matches <- difference <= 1e-5',
        'comparison <- data.frame(',
        '  Metric = ' + _r_str_vector([k for k, _ in metrics]) + ',',
        '  StatCraft = expected, R = actual, Difference = difference, WithinTolerance = matches',
        ')',
        'print(comparison, row.names = FALSE, digits = 10)',
        'cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")',
    ])
    return '\n'.join(lines) + '\n'


def _build_confirmation_script(sheet, entry):
    result = entry.get('result', {})
    comparisons = result.get('comparisons') or []
    lines = [
        '# Self-contained base-R verification for StatCraft Confirmation Run Evaluation',
        '# Requires base R only (no external CRAN packages).',
        '',
    ]
    metrics = []
    actual_exprs = []
    plot_items = []
    for idx, row in enumerate(comparisons, 1):
        obs = [float(v) for v in (row.get('observed_values') or [])]
        fit = float(row['fit'])
        pi_lo = float(row['confirm_pi_low'])
        pi_hi = float(row['confirm_pi_high'])
        lo = row.get('lower')
        hi = row.get('upper')
        lbl = f"{row['setting_label']} / {row['response_name']}"
        lines.extend([
            f'obs_{idx} <- {_vector(obs)}',
            f'mean_{idx} <- mean(obs_{idx})',
            f'sd_{idx} <- if (length(obs_{idx}) >= 2L) sd(obs_{idx}) else NA_real_',
            f'resid_{idx} <- mean_{idx} - {repr(fit)}',
            f'in_pi_{idx} <- as.numeric((mean_{idx} >= {repr(pi_lo)} - 1e-12) && (mean_{idx} <= {repr(pi_hi)} + 1e-12))',
            f'lo_{idx} <- {_r_num(lo)}',
            f'hi_{idx} <- {_r_num(hi)}',
            f'in_spec_{idx} <- as.numeric((is.na(lo_{idx}) || mean_{idx} >= lo_{idx} - 1e-12) && (is.na(hi_{idx}) || mean_{idx} <= hi_{idx} + 1e-12))',
            f'confirmed_{idx} <- as.numeric((in_pi_{idx} == 1) && (in_spec_{idx} == 1))',
        ])
        metrics.extend([
            (f'{lbl} (Obs Mean)', row['observed_mean']),
            (f'{lbl} (Residual)', row['residual']),
            (f'{lbl} (In Confirm PI)', 1.0 if row['mean_in_confirm_pi'] else 0.0),
            (f'{lbl} (In Spec)', 1.0 if row['mean_in_spec'] else 0.0),
            (f'{lbl} (Confirmed)', 1.0 if row['confirmed'] else 0.0),
        ])
        actual_exprs.extend([
            f'mean_{idx}', f'resid_{idx}', f'in_pi_{idx}', f'in_spec_{idx}', f'confirmed_{idx}',
        ])
        if row.get('observed_sd') is not None:
            metrics.append((f'{lbl} (Obs StDev)', row['observed_sd']))
            actual_exprs.append(f'sd_{idx}')
        plot_items.append((lbl, f'mean_{idx}', pi_lo, pi_hi))

    lines.extend([
        '',
        'expected <- ' + _vector([v for _, v in metrics]),
        'actual <- c(' + ', '.join(actual_exprs) + ')',
        'difference <- abs(actual - expected)',
        'matches <- difference <= 1e-6',
        'comparison <- data.frame(',
        '  Metric = ' + _r_str_vector([k for k, _ in metrics]) + ',',
        '  StatCraft = expected, R = actual, Difference = difference, WithinTolerance = matches',
        ')',
        'print(comparison, row.names = FALSE, digits = 10)',
        'cat(if (all(matches)) "Verification: PASS\\n" else "Verification: DIFFERENCES FOUND\\n")',
    ])
    if plot_items:
        lbl0, m0, p0_lo, p0_hi = plot_items[0]
        lines.extend([
            f'ylim <- range(c(obs_1, {repr(p0_lo)}, {repr(p0_hi)}), finite = TRUE)',
            f'plot(seq_along(obs_1), obs_1, pch = 19, col = "#25729C", ylim = ylim,',
            f'     xlab = "Confirmation Run", ylab = {json.dumps(lbl0, ensure_ascii=False)}, main = "Confirmation Runs vs Prediction Interval")',
            f'abline(h = c({repr(p0_lo)}, {repr(p0_hi)}), col = "#C0392B", lty = 2)',
            f'abline(h = {m0}, col = "#2E8B57", lwd = 2)',
        ])
    return '\n'.join(lines) + '\n'


def build_script(presenter, entry):
    recipe = entry.get('recipe', {})
    action = recipe.get('action')
    if action not in SUPPORTED:
        raise ValueError(
            'R verification supports OLS regression, factorial DOE, Response Surface Regression, '
            'Fitted Line Plot, Correlation, EWMA/CUSUM, I-MR, Xbar-R/S, Attribute charts (P/NP/C/U/P\'/U\'), '
            'Normal Capability, Crossed Gage R&R, One-Sample t, Two-Sample t, Paired t, One-Way ANOVA, and balanced Two-Way ANOVA.'
        )
    if presenter.result_stale(entry) is not False:
        raise ValueError('Rerun the result on its source worksheet before exporting verification inputs.')
    sheet = presenter.result_worksheet(entry)
    if action == 'imr_chart':
        return _build_imr_script(sheet, entry)
    if action == 'subgroup_control_chart':
        return _build_subgroup_script(sheet, entry)
    if action == 'attribute_control_chart':
        return _build_attribute_script(sheet, entry)
    if action == 'time_weighted_control_chart':
        return _build_time_weighted_script(sheet, entry)
    if action == 'normal_capability':
        return _build_capability_script(sheet, entry)
    if action == 'gage_rr':
        return _build_gage_rr_script(sheet, entry)
    if action == 'two_sample_t':
        return _build_two_sample_t_script(sheet, entry)
    if action == 'oneway_anova':
        return _build_oneway_anova_script(sheet, entry)
    if action == 'one_sample_t':
        return _build_one_sample_t_script(sheet, entry)
    if action == 'paired_t':
        return _build_paired_t_script(sheet, entry)
    if action == 'analyze_response_surface':
        return _build_rsm_script(sheet, entry)
    if action == 'twoway_anova':
        return _build_twoway_anova_script(sheet, entry)
    if action == 'correlation':
        return _build_correlation_script(sheet, entry)
    if action == 'fitted_line_plot':
        return _build_fitted_line_script(sheet, entry)
    if action == 'operating_window_3d':
        return _build_operating_window_script(sheet, entry)
    if action == 'evaluate_confirmation_runs':
        return _build_confirmation_script(sheet, entry)
    return _build_ols_script(sheet, entry)
