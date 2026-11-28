"""Automated 'Plain English' Executive Summary Generator for StatCraft.

Translates complex statistical outputs (ANOVA, Regression, Capability, Hypothesis Tests, SPC)
into deterministic, 2-to-3 sentence executive bullet points suitable for plant managers,
auditors, and non-statistical stakeholders.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from .model import Worksheet


def _finite_num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def generate_executive_summary(entry: Dict[str, Any], worksheet: Optional[Worksheet] = None) -> List[str]:
    """Generate 2-3 concise, plain-English executive summary bullet points."""
    title = entry.get("title", "Statistical Analysis")
    result = entry.get("result", {})
    recipe = entry.get("recipe", {})
    action = recipe.get("action", "")
    analysis = result.get("analysis", action)
    if analysis == "native_saved_output":
        return [f"Imported saved output: {title}. StatCraft has not recalculated this result."]
    params = recipe.get("parameters", {})

    bullets: List[str] = []

    # 1. REGRESSION & LINEAR MODELS
    if "regression" in analysis or action in ("multiple_regression", "linear_regression", "orthogonal_regression"):
        r2 = result.get("r_squared") or result.get("r2")
        r2_pred = result.get("predicted_r_squared")
        p_val = result.get("p_value") or result.get("overall_p")
        sig_text = "statistically significant" if (p_val is not None and p_val < 0.05) else "not statistically significant"

        if r2 is not None:
            bullets.append(f"The fitted model is {sig_text} and explains {r2*100:.1f}% of total observed process variation.")
        else:
            bullets.append(f"The fitted regression relationship is {sig_text}.")

        # Significant predictors
        coeffs = result.get("coefficients", [])
        if coeffs:
            sig_preds = [
                c.get("term") or c.get("name")
                for c in coeffs
                if (c.get("term") or c.get("name")) != "Constant"
                and isinstance(c.get("p_value"), (int, float))
                and c["p_value"] < 0.05
            ]
            if sig_preds:
                bullets.append(f"Key driving factor(s) with confirmed impact: {', '.join(sig_preds[:3])}.")
            else:
                bullets.append("None of the individual predictor terms demonstrated an effect distinct from random noise at α = 0.05.")

        # Unusual observations risk check
        unusual = result.get("unusual_observations", [])
        if unusual:
            bullets.append(f"Caution: {len(unusual)} unusual observation(s) exhibit high leverage or large residual error; review for data entry anomalies.")
        elif r2_pred is not None and r2 is not None and (r2 - r2_pred) > 0.20:
            bullets.append(f"Notice: Model exhibits potential over-fitting (Predicted R² = {r2_pred*100:.1f}% vs Fit R² = {r2*100:.1f}%).")

    # 2. PROCESS CAPABILITY (Cp, Cpk)
    elif "capability" in analysis or action in ("capability_analysis", "normal_capability"):
        cp = result.get("cp")
        cpk = result.get("cpk")
        ppm = result.get("ppm_total") or result.get("expected_ppm")
        target_cpk = 1.33

        if cpk is not None:
            if cpk >= target_cpk:
                bullets.append(f"Process is fully capable (Cpk = {cpk:.2f} ≥ {target_cpk}), meeting industrial 4-sigma quality standards.")
            elif cpk >= 1.0:
                bullets.append(f"Process is marginally capable (Cpk = {cpk:.2f} < {target_cpk}); process drift poses risk of out-of-spec parts.")
            else:
                bullets.append(f"Warning: Process is NOT capable (Cpk = {cpk:.2f} < 1.00); immediate centering or variance reduction required.")

        if isinstance(ppm, dict):
            overall = ppm.get("expected_overall") if isinstance(ppm.get("expected_overall"), dict) else ppm
            ppm = overall.get("total")
        if isinstance(ppm, (int, float)):
            bullets.append(f"Estimated defect rate is {ppm:,.0f} PPM ({ppm/10000:.3f}% out-of-specification risk).")

        if cp is not None and cpk is not None and (cp - cpk) > 0.25:
            bullets.append(f"Process centering opportunity: Cp ({cp:.2f}) exceeds Cpk ({cpk:.2f}), indicating significant gain from shifting the process mean toward target.")

    # 3. ONE-WAY & TWO-WAY ANOVA
    elif "anova" in analysis or action in ("oneway_anova", "twoway_anova"):
        p_val = result.get("p_value")
        if p_val is not None:
            if p_val < 0.05:
                bullets.append(f"Statistically significant difference detected between factor groups (p = {p_val:.4f} < 0.05).")
                bullets.append("Group means are not uniform; post-hoc comparisons (e.g. Tukey HSD) should be inspected to isolate specific differing levels.")
            else:
                bullets.append(f"No statistically significant difference found between factor groups (p = {p_val:.4f} ≥ 0.05).")
                bullets.append("Observed group variations are consistent with expected random experimental noise.")

    # 4. TWO-SAMPLE T-TEST & HYPOTHESIS TESTS
    elif "two_sample_t" in analysis or action == "two_sample_t":
        p_val = result.get("p_value")
        diff = result.get("difference") or result.get("mean_diff")
        ci = result.get("ci_95") or result.get("confidence_interval")

        if p_val is not None:
            if p_val < 0.05:
                bullets.append(f"Statistically significant difference confirmed between samples (p = {p_val:.4f}).")
                if diff is not None:
                    bullets.append(f"Estimated difference in means is {diff:+.3f} units.")
            else:
                bullets.append(f"No significant difference detected between the two samples (p = {p_val:.4f} ≥ 0.05).")

    # 5. STATISTICAL PROCESS CONTROL (SPC)
    elif "control_chart" in analysis or "spc" in analysis or action in ("imr", "xbar_r", "subgroup_spc"):
        alarms = result.get("rule_violations", []) or result.get("out_of_control_points", [])
        if alarms:
            bullets.append(f"Special cause variation detected: {len(alarms)} out-of-control alarm(s) triggered.")
            bullets.append("Process is not in statistical control; investigate machine, tooling, or operator changes corresponding to flagged runs.")
        else:
            bullets.append("Process demonstrates stable statistical control with zero Nelson rule alarms triggered.")
            bullets.append("All observed variations are attributable to common-cause noise within 3-sigma control limits.")

    # 6. PREDICTIVE ML & DISCOVER BEST MODEL
    elif analysis in ("random_forest", "treenet_gbm", "mars_regression", "discover_best_model"):
        if analysis == "discover_best_model":
            bullets.append(f"AutoML Champion Model: {result.get('champion_model')} ranked #1 across {len(result.get('leaderboard', []))} candidate architectures.")
            top = (result.get("leaderboard") or [{}])[0]
            if result.get("task") == "regression" and "val_r2" in top:
                bullets.append(f"Champion holdout validation performance: R² = {top['val_r2']*100:.1f}%, RMSE = {top['val_rmse']:.4g}.")
            elif "val_accuracy" in top:
                bullets.append(f"Champion holdout validation accuracy: {top['val_accuracy']*100:.1f}%.")
        else:
            top_imp = (result.get("variable_importance") or [{}])[0].get("predictor")
            if analysis == "random_forest":
                om = result.get("oob_metrics", {})
                stat_txt = f"OOB R² = {om['r2']*100:.1f}%" if result.get("task") == "regression" and "r2" in om else f"OOB Accuracy = {om.get('accuracy', 0)*100:.1f}%"
                bullets.append(f"Random Forests ({result.get('n_trees')} trees) achieved {stat_txt}.")
            elif analysis == "treenet_gbm":
                vm = result.get("val_metrics", {})
                stat_txt = f"Validation R² = {vm['r2']*100:.1f}%" if result.get("task") == "regression" and "r2" in vm else f"Validation Accuracy = {vm.get('accuracy', 0)*100:.1f}%"
                bullets.append(f"TreeNet reached {stat_txt} at optimal tree count {result.get('optimal_trees')}.")
            else:
                mm = result.get("metrics", {})
                stat_txt = f"GCV R² = {mm.get('gcv_r2', 0)*100:.1f}%" if result.get("task") == "regression" else f"Accuracy = {mm.get('accuracy', 0)*100:.1f}%"
                bullets.append(f"MARS selected {result.get('n_basis_terms')} spline basis terms with {stat_txt}.")
            if top_imp:
                bullets.append(f"Strongest predictive driver in the model: '{top_imp}' (100% relative importance).")

    # 7. SIX SIGMA, REML, SURVIVAL & MONTE CARLO
    elif analysis == "six_sigma_process_report":
        bullets.append(f"Estimated short-term Sigma Level is {result.get('sigma_level_est', 0):.2f}σ (Z-bench LT = {result.get('z_bench_lt', 0):.2f}, Expected LT DPMO = {result.get('dpmo_expected_lt', 0):,.0f}).")
        cpk = result.get("cpk")
        if cpk is not None:
            bullets.append(f"Process Cpk = {cpk:.2f} ({'meets >= 1.33 benchmark' if cpk >= 1.33 else 'below 1.33 target; centering or variation reduction advised'}).")
    elif analysis == "six_sigma_product_report":
        bullets.append(f"Rolled Throughput Yield (RTY) across {result.get('steps')} steps is {result.get('rty_pct', 0):.2f}% ({result.get('dpmo_total', 0):,.0f} DPMO, {result.get('equivalent_sigma_level', 0):.2f}σ equivalent).")
    elif analysis == "mixed_reml":
        vcs = result.get("variance_components") or []
        top_vc = max(vcs, key=lambda v: v.get("pct_total", 0), default={})
        bullets.append(f"REML Mixed Model fitted ({result.get('n')} observations); dominant variance source is '{top_vc.get('source', 'Error')}' ({top_vc.get('pct_total', 0):.1f}% of total variance).")
    elif analysis == "cox_ph_regression":
        bullets.append(f"Cox PH fitted ({result.get('events')} events / {result.get('n')} subjects) with Harrell's Concordance = {result.get('concordance', 0):.3f} and LR test p = {result.get('lr_p_value', 1):.4f}.")
    elif analysis == "warranty_analysis":
        fc = (result.get("forecasts") or [{}])[-1]
        bullets.append(f"Weibull warranty fit shape β = {result.get('weibull_shape', 0):.2f}; projected total cumulative claims at horizon = {fc.get('expected_total_claims', 0):.1f}.")
    elif analysis == "monte_carlo_simulation":
        cap = result.get("capability", {})
        s = result.get("summary", {})
        bullets.append(f"Monte Carlo ({result.get('n_sims', 0):,} runs) projected Mean = {s.get('mean', 0):.4g}, SD = {s.get('stdev', 0):.4g}, Out-of-Spec = {cap.get('pct_out_of_spec', 0):.2f}% ({cap.get('dpmo', 0):,.0f} DPMO).")
        sens = result.get("sensitivity") or []
        if sens:
            bullets.append(f"Primary variance driver: '{sens[0]['input']}' accounts for {sens[0]['variance_contribution_pct']:.1f}% of simulated output sensitivity.")
    elif analysis == "operating_window_3d":
        ws = result.get("window_summary", {})
        rob = result.get("robust_setting") or {}
        bullets.append(
            f"3D Operating Window identified {ws.get('drift_feasible_pct', 0):.1f}% of the evaluated factor grid as drift-feasible inside the design hull."
        )
        if rob:
            setting_label = "Best compromise (no feasible window)" if result.get("empty_window") else "Recommended Robust Setting"
            bullets.append(
                f"{setting_label} has min drift std margin = {rob.get('min_drift_std_margin', 0):.3f} (limiting spec: {rob.get('limiting_response', '')})."
            )
    elif analysis == "confirmation_plan":
        bullets.append(
            f"Confirmation Run Plan generated {result.get('n_runs', 0)} randomized runs (m = {result.get('replicates', 1)} replicates/setting, {result.get('confidence', 0.95)*100:.0f}% PI) in '{result.get('worksheet_name', '')}'."
        )
    elif analysis == "confirmation_evaluation":
        verdict = "CONFIRMED" if result.get("confirmed") else "NOT CONFIRMED"
        bullets.append(
            f"Confirmation Experiments verdict: {verdict} across {len(result.get('comparisons', []))} response-setting check(s) aligned by RunID."
        )

    elif result.get("one_sample_t") or action == "one_sample_t":
        samples = result.get("samples") or []
        s0 = samples[0] if isinstance(samples, list) and samples and isinstance(samples[0], dict) else {}
        s_name = s0.get("name") or result.get("variable") or "Sample"
        n_val = s0.get("n")
        mean_v = _finite_num(s0.get("mean"))
        ci_l = _finite_num(s0.get("ci_lower"))
        ci_u = _finite_num(s0.get("ci_upper"))
        conf = _finite_num(result.get("confidence_level")) or 95.0
        if mean_v is not None and ci_l is not None and ci_u is not None:
            n_prefix = f" (N = {int(n_val)})" if n_val is not None else ""
            bullets.append(
                f"{s_name}{n_prefix} has Mean = {mean_v:.4g} ({conf:g}% CI: {ci_l:.4g} to {ci_u:.4g})."
            )
        p_val = _finite_num(s0.get("p_value"))
        t_val = _finite_num(s0.get("t_statistic"))
        hyp_v = _finite_num(result.get("hypothesized_mean"))
        if result.get("perform_test") and p_val is not None:
            verdict = "statistically different from" if p_val < 0.05 else "not significantly different from"
            hyp_txt = f"μ₀ = {hyp_v:g}" if hyp_v is not None else "hypothesized mean"
            t_txt = f"t = {t_val:.3f}, " if t_val is not None else ""
            bullets.append(f"Sample mean is {verdict} {hyp_txt} at α = 0.05 ({t_txt}p = {p_val:.4f}).")
    elif result.get("paired_t") or action == "paired_t":
        s1 = result.get("sample1_name") or (result.get("sample1") or {}).get("name") or "Sample 1"
        s2 = result.get("sample2_name") or (result.get("sample2") or {}).get("name") or "Sample 2"
        diff = result.get("differences") if isinstance(result.get("differences"), dict) else {}
        n_val = diff.get("n")
        mean_d = _finite_num(diff.get("mean"))
        ci_l = _finite_num(diff.get("ci_lower"))
        ci_u = _finite_num(diff.get("ci_upper"))
        p_val = _finite_num(result.get("p_value"))
        t_val = _finite_num(result.get("t_statistic"))
        if mean_d is not None and ci_l is not None and ci_u is not None:
            n_prefix = f" (N = {int(n_val)})" if n_val is not None else ""
            bullets.append(
                f"Mean paired difference ({s1} - {s2}){n_prefix} is {mean_d:+.4g} (CI: {ci_l:.4g} to {ci_u:.4g})."
            )
        if p_val is not None:
            verdict = "Statistically significant" if p_val < 0.05 else "No statistically significant"
            t_txt = f"t = {t_val:.3f}, " if t_val is not None else ""
            bullets.append(f"{verdict} paired difference at α = 0.05 ({t_txt}p = {p_val:.4f}).")
    elif action == "correlation" or isinstance(result.get("correlations"), list):
        corrs = [c for c in (result.get("correlations") or []) if isinstance(c, dict)]
        method = result.get("method") or "Pearson"
        if corrs:
            valid_corrs = [(abs(_finite_num(c.get("correlation")) or -1.0), c) for c in corrs if _finite_num(c.get("correlation")) is not None]
            if valid_corrs:
                _, top = max(valid_corrs, key=lambda item: item[0])
                r_val = _finite_num(top.get("correlation"))
                p_val = _finite_num(top.get("p_value"))
                p_txt = f", p = {p_val:.4g}" if p_val is not None else ""
                bullets.append(
                    f"Strongest {method} correlation across {len(corrs)} pair(s): {top.get('variable_1')} vs {top.get('variable_2')} (r = {r_val:.4f}{p_txt})."
                )
            else:
                bullets.append(f"{method} correlation evaluated across {len(corrs)} variable pair(s).")
        else:
            bullets.append(f"{method} correlation analysis completed.")
    elif action == "normality" or "reject_at_5_percent" in result:
        var_name = result.get("variable") or "Variable"
        stat_name = result.get("statistic_name") or "AD"
        stat_val = _finite_num(result.get("statistic"))
        p_val = _finite_num(result.get("p_value"))
        rejected = bool(result.get("reject_at_5_percent"))
        stat_txt = f"{stat_name} = {stat_val:.4g}" if stat_val is not None else stat_name
        p_txt = f", p = {p_val:.4g}" if p_val is not None else ""
        verdict = "Normality rejected at α = 0.05 (nonnormal distribution)" if rejected else "Data consistent with normality at α = 0.05"
        bullets.append(f"{var_name} ({stat_txt}{p_txt}): {verdict}.")
    elif analysis == "fitted_line_plot" or action == "fitted_line_plot":
        m_type = str(result.get("model_type") or "linear").capitalize()
        r2 = _finite_num(result.get("r_squared"))
        s_val = _finite_num(result.get("s"))
        eq = result.get("equation")
        r2_txt = f"R² = {r2 * 100:.1f}%" if r2 is not None else "fit complete"
        s_txt = f", S = {s_val:.4g}" if s_val is not None else ""
        bullets.append(f"{m_type} fitted line explains {r2_txt}{s_txt}.")
        if eq:
            bullets.append(f"Equation: {eq}.")
    elif analysis == "general_linear_model" or action == "general_linear_model":
        r2 = _finite_num(result.get("r_squared"))
        r2_adj = _finite_num(result.get("adjusted_r_squared"))
        p_val = _finite_num(result.get("p_value"))
        r2_txt = f"R² = {r2 * 100:.1f}%" if r2 is not None else "GLM fit complete"
        adj_txt = f" (Adj R² = {r2_adj * 100:.1f}%)" if r2_adj is not None else ""
        p_txt = f", overall p = {p_val:.4g}" if p_val is not None else ""
        bullets.append(f"General Linear Model explains {r2_txt}{adj_txt}{p_txt}.")
        terms = result.get("anova_terms") or []
        sig_terms = [
            str(t.get("source"))
            for t in terms
            if isinstance(t, dict) and t.get("source") and _finite_num(t.get("p_value")) is not None and _finite_num(t.get("p_value")) < 0.05
        ]
        if sig_terms:
            bullets.append(f"Statistically significant model terms (α = 0.05): {', '.join(sig_terms[:4])}.")
    elif analysis == "attribute_control" or action == "attribute_control_chart":
        c_type = result.get("chart_type") or result.get("chart") or "P"
        var_name = result.get("variable_name") or result.get("variable") or "Attribute"
        n_sub = result.get("n_subgroups")
        center = _finite_num(result.get("center"))
        sig_count = len(result.get("signals") or []) or len(result.get("test_failures") or {})
        sub_txt = f" across {int(n_sub)} subgroup(s)" if n_sub is not None else ""
        ctr_txt = f", center = {center:.4g}" if center is not None else ""
        ctrl_txt = f"{sig_count} out-of-control subgroup(s)" if sig_count else "in statistical control (0 signals)"
        bullets.append(f"{c_type} Chart for {var_name}{sub_txt}: {ctrl_txt}{ctr_txt}.")
    elif analysis == "gage_rr" or action == "gage_rr":
        meas = result.get("measurement") or "Measurement"
        sv_rows = [r for r in (result.get("study_variation") or []) if isinstance(r, dict) and r.get("key") == "total_grr"]
        grr = sv_rows[0] if sv_rows else {}
        pct_sv = _finite_num(grr.get("percent_study_variation"))
        pct_tol = _finite_num(grr.get("percent_tolerance"))
        ndc = result.get("ndc")
        parts = []
        if pct_sv is not None:
            parts.append(f"%Study Var = {pct_sv:.2f}%")
        if pct_tol is not None:
            parts.append(f"%Tolerance = {pct_tol:.2f}%")
        if ndc is not None:
            parts.append(f"ndc = {ndc}")
        summary_metrics = ", ".join(parts) if parts else "variance components computed"
        bullets.append(f"Crossed Gage R&R for {meas}: Total Gage R&R {summary_metrics}.")

    # 8. UNIVERSAL FALLBACK FOR OTHER OUTPUTS
    else:
        bullets.append(f"StatCraft completed evaluation for '{title}'.")
        if "sample_size" in result or "n" in result:
            n = result.get("sample_size") or result.get("n")
            bullets.append(f"Analysis evaluated {n} verified observations from the active worksheet.")
        p = result.get("p_value")
        if p is not None:
            bullets.append(f"Hypothesis test result: p-value = {p:.4f} ({'Significant at α = 0.05' if p < 0.05 else 'Not significant'}).")

    return bullets[:3]
