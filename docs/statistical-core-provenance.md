# StatCraft Statistical Core Provenance and Rewrite

**Retrieval / verification date:** `2026-12-01`  
**Audited baseline commit:** `3e289e4908e5ea3a8c47d18e778e1e12c1eecfd4` (matching local `dbdf7ff`)  
**Rewrite branch base:** `5da22d3` (`main`; no changes occurred to `statcraft/engine.py` or `tests/test_engine.py` between `dbdf7ff` and `5da22d3`)  
**Supported dependency versions (`pyproject.toml` / verified runtime):** Python `>=3.10` (`3.12.14`), NumPy `>=1.24.0` (`2.5.4`), SciPy `>=1.10.0` (`1.18.1`)

## Scope and historical distinction

At commit `3e289e4908e5ea3a8c47d18e778e1e12c1eecfd4`, `statcraft/engine.py` described its numerical primitives as implementing "decoded contracts" and "static interpretations" and defined nine `EVIDENCE_IDS` whose backing research records were unavailable. Comments in that revision also reported an observed public `SetData`/`GetData` path for `normalize_numeric`. Whether a decompiler was used during creation of the earlier code remains unconfirmed.

With the maintainer's authorization, the numerical primitives in `statcraft/engine.py` were rewritten from scratch using public mathematical references, documented Python/NumPy/SciPy library APIs, and explicit StatCraft application policies. Legacy unexplained constants (`ADAPTER_LOG_BOUND`, `MIN_NORMAL`) and the `EVIDENCE_IDS` lookup table were removed from `statcraft/engine.py`.

**Scope boundaries:** This document records the documented public sources, data-format compatibility decisions, and test verification for the replacement implementation. It does not claim that historical commits were cleared, that a formal clean-room process was used, or that the entire release has legal clearance.

---

## Historical evidence ID mapping

All nine entries below are **historical** identifiers carried in `statcraft/engine.py` at commit `3e289e4908e5ea3a8c47d18e778e1e12c1eecfd4`. Their original backing records remain unavailable and unverified.

| Historical key | Historical evidence ID | Historical backing status | Mapped symbol / disposition |
| --- | --- | --- | --- |
| `weibull_initializer` | `ev_b4ec01c4d7c5df5ef231dccc369af47464289228f12b10a682e56000bd77c6bf` | Unavailable / unverified | `statcraft/engine.py:_weibull_parameters` (replaced with explicit finite positivity validation) |
| `weibull_pdf` | `ev_c7488b5363d3923176fb313a5e2b9ee702d591f2422d64aa4ba8e80731ef7628` | Unavailable / unverified | `statcraft/engine.py:weibull_pdf` (replaced with `scipy.stats.weibull_min.pdf`/`logpdf` + NIST boundary rules) |
| `weibull_mean` | `ev_e1ae605693b8da47515fff1a5c44ff15ac0c57427f8ae0f82ab4d26d5e5ac16c` | Unavailable / unverified | `statcraft/engine.py:weibull_mean` (replaced with `scipy.stats.weibull_min.mean`) |
| `weibull_cdf` | `ev_d4a3177f23b347ebb7e8b0fa578020bdc163cef9f3a6f17464dde027e5b84089` | Unavailable / unverified | `statcraft/engine.py:weibull_cdf` (replaced with `scipy.stats.weibull_min.cdf` / `.sf`) |
| `power_adapter` | `ev_1a803e63c0531defc1fe80ca6da4b4a4c6fb7dbb0a59ee4d367761ed1d13f92f` | Unavailable / unverified | `statcraft/engine.py:power_adapter` (replaced with `math.pow` + finite validation) |
| `exp_adapter` | `ev_f5764b7954a139bb919e3ca09b9ebd27315b344f3b30a14cb36b8403508834da` | Unavailable / unverified | `statcraft/engine.py:exp_adapter` (replaced with `math.exp` + finite validation) |
| `exponential_cdf` | `ev_0b337cb70c89e53efc1a2f1f7b5e8bd7bf4c60e01c988c0bea0335506c6cf2ae` | Unavailable / unverified | **Historical entry only** — no `exponential_cdf` routine exists in `statcraft/engine.py` at `3e289e4` or on `main`; the exponential special case is served by `weibull_cdf(..., shape=1.0)` in `statcraft/engine.py` and by `scipy.stats.expon(scale=...)` in `statcraft/probability.py`. |
| `givens` | `ev_7167ae8179c290c60a78c80b5881e5f6cbc007017914f2d7123d310e703f36a1` | Unavailable / unverified | `statcraft/engine.py:givens_rotation` (replaced with `scipy.linalg.blas.drotg` + BLAS `DROTG` `r`/`z` translation) |
| `triangular_solve` | `ev_56ed0c9049428e0f66ccc6a65f8a6a5c4aefa80339da4e9fdce9f0d526e42856` | Unavailable / unverified | `statcraft/engine.py:packed_triangular_solve` (replaced with validated column-major unpacking + `scipy.linalg.solve_triangular`) |

---

## Dependency and notice attribution

No third-party source code was copied or adapted directly into `statcraft/engine.py`. All numerical library calls invoke the runtime dependencies listed in `pyproject.toml`, whose upstream copyright and license notices are distributed in `notices/`:

- Python Software Foundation License (`math`, `numbers`, `typing`): `notices/Python-LICENSE.txt`
- NumPy BSD 3-Clause License (`numpy`): `notices/NumPy-LICENSE.txt`
- SciPy BSD 3-Clause License (`scipy.stats`, `scipy.linalg`, `scipy.linalg.blas`, including bundled Netlib LAPACK/BLAS routines): `notices/SciPy-LICENSE.txt`
- Additional runtime third-party notices: `notices/Additional-runtime-notices.txt`

---

## Routine-by-routine provenance

### 1. Numeric normalization and worksheet missing-value compatibility

- **Symbols & paths:**
  - `statcraft/engine.py`: `MISSING_SENTINEL`, `_canonical_zero`, `normalize_numeric`, `normalize_numbers`, `_finite`
  - `statcraft/io.py`: `MISSING_SENTINEL` (format importer/exporter alias)
- **Source classification:**
  - `MISSING_SENTINEL = 1.23456e30`: **Observed data format** (format compatibility only)
  - `normalize_numeric`, `normalize_numbers`, `_canonical_zero`, `_finite`: **Independently implemented formula / StatCraft policy** using Python `numbers.Real` and `math.isfinite`
- **Source references (retrieved `2026-12-01`):**
  - Tracked fixture provenance: `tests/fixtures/reference-wsave-numeric.provenance.json` (`reference-wsave-numeric.mwx`, `2169` bytes, SHA-256 `0e3398ab9f1febbb309af043de11496b5fb51dc8d2e7189c45ed4ea71c6374e9`)
  - Python `math` / IEEE 754 finiteness: <https://docs.python.org/3/library/math.html> (Python `3.12.14`)
- **What the sources supplied:**
  - The tracked MWX provenance record documents that `1.23456e+30` is stored in numeric MWX/MPX columns to encode missing worksheet cells (`C2`–`C5` in `reference-wsave-numeric.mwx`).
  - StatCraft's internal missing-value and signed-zero policy maps `None`, `NaN`, `±inf`, and exact `MISSING_SENTINEL` to `None`, rejects `bool`, `str`, and complex inputs with `TypeError`, rejects integers outside IEEE 754 binary64 conversion range with `ValueError`, and canonicalizes `-0.0` to `+0.0`.
- **Callers verified:** Direct callers across 26 modules in `statcraft/` (including `statcraft/app.py`, `analyses.py`, `basic_stats.py`, `doe.py`, `inference.py`, `normality.py`, `regression.py`, `subgroup_quality.py`, `attribute_quality.py`, `variance_tests.py`, `r_verification.py`, `xlsx_verification.py`, and `statcraft/io.py` for MWX/MPX persistence).
- **Test evidence:**
  - `tests/test_engine.py`: `NumericStorageContract` (`test_missing_edge_cases`, `test_signed_zero_and_finite_values`, `test_invalid_types_are_not_silently_coerced`, `test_tracked_mwx_fixture_hash_and_sentinel_mapping`)
  - `tests/test_io.py`: `MwxImportTests.test_durable_normal_ui_wsave_numeric_fixture` (verifies SHA-256, `load_mwx`, and `MISSING_SENTINEL -> None` mapping)
  - `tests/test_mpx*.py`, `tests/test_analyses.py`, `tests/test_inference.py`, `tests/test_regression.py`, `tests/test_subgroup_quality.py`, `tests/test_attribute_quality.py`, `tests/test_variance_tests.py`
- **Compatibility decisions & remaining uncertainty:** Behavior of `normalize_numeric`, `normalize_numbers`, and `MISSING_SENTINEL` is unchanged. Only the single synthetic MWX schema in `tests/fixtures/` is covered by a tracked binary hash; broader external MWX schema variants remain outside the verified scope.

### 2. Exponential and power adapters

- **Symbols & paths:** `statcraft/engine.py`: `exp_adapter`, `power_adapter`
- **Source classification:** **Library call** (`math.exp`, `math.pow`) + **Independently implemented formula** (`_finite` input checks and `_canonical_zero`)
- **Source reference (retrieved `2026-12-01`):**
  - Python `math` module (`math.exp`, `math.pow`): <https://docs.python.org/3/library/math.html> (Python `>=3.10`, verified `3.12.14`)
- **What the source supplied:** Standard IEEE 754 binary64 exponential and power semantics, including valid subnormal outputs, overflow (`OverflowError`), underflow to `0.0`, `0**0 == 1.0`, negative bases with exact integer exponents, and `ValueError` domain errors for `0**negative` and `negative**non_integer`.
- **Callers & compatibility decisions:**
  - Removed the unexplained `ADAPTER_LOG_BOUND = 709.7827128933839` cutoff constant. `exp_adapter` no longer truncates IEEE 754 subnormal magnitudes below `-709.7827...` to `0.0` (e.g., `exp_adapter(-710.0)` now returns `math.exp(-710.0) > 0.0`, underflowing naturally to `+0.0` past `-745.133...`).
  - `power_adapter` now raises `ValueError` via `math.pow` for `0**negative` and `negative**non_integer` rather than returning `NaN`, and canonicalizes `-0.0` underflows such as `(-2.0)**(-2001)` to `+0.0`.
  - Input policy unchanged: missing, non-finite, or `MISSING_SENTINEL` inputs raise `ValueError`; `bool` / `str` / `complex` inputs raise `TypeError`.
  - No other production callers import `exp_adapter` or `power_adapter` outside `statcraft/engine.py` and `tests/test_engine.py`.
- **Test evidence:** `tests/test_engine.py`: `AdapterContracts`
- **Remaining uncertainty:** None for `statcraft/engine.py` callers; `math.exp`/`math.pow` rely on platform C `libm` IEEE 754 behavior documented by Python.

### 3. Weibull parameterization, PDF, CDF/SF, and mean (including exponential special case)

- **Symbols & paths:**
  - `statcraft/engine.py`: `_weibull_parameters`, `weibull_pdf`, `weibull_cdf`, `weibull_mean`
  - `statcraft/app.py`: `Presenter.weibull` (lines 7722–7735), `format_entry` (line 8838), `StatCraftApp.weibull` (line 9949)
  - `statcraft/modern_app.py`: `ModernWindow.weibull_mean` (line 8005)
- **Source classification:**
  - **Library call:** `scipy.stats.weibull_min` (`.pdf`, `.logpdf`, `.cdf`, `.sf`, `.mean`)
  - **Independently implemented formula:** explicit finite positivity validation, NIST right-hand limit at `value == location` (`0.0` for `shape > 1`, `1 / scale` for `shape == 1`, `math.inf` for `0 < shape < 1`), standardized overflow precheck, and `logpdf` fallback when direct `pdf` evaluation yields `inf * 0 = NaN` in extreme right tails
- **Source references (retrieved `2026-12-01`):**
  - SciPy `scipy.stats.weibull_min` (`SciPy >= 1.10.0`, verified `1.18.1`): <https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.weibull_min.html>
  - NIST/SEMATECH e-Handbook of Statistical Methods, Section 1.3.6.6.8 (Weibull Distribution): <https://www.itl.nist.gov/div898/handbook/eda/section3/eda3668.htm>
- **What the sources supplied:**
  - 3-parameter Weibull parameterization with shape $\gamma > 0$ (`c`), scale $\alpha > 0$ (`scale`), and location $\mu$ (`loc`):
    - PDF for $x > \mu$: $f(x) = \frac{\gamma}{\alpha}\left(\frac{x-\mu}{\alpha}\right)^{\gamma - 1}\exp\!\left(-\left(\frac{x-\mu}{\alpha}\right)^\gamma\right)$, and $0$ for $x < \mu$.
    - CDF for $x > \mu$: $F(x) = 1 - \exp\!\left(-\left(\frac{x-\mu}{\alpha}\right)^\gamma\right)$; survival function $S(x) = \exp\!\left(-\left(\frac{x-\mu}{\alpha}\right)^\gamma\right)$.
    - Exponential special case when $\gamma = 1$: $f(x) = \frac{1}{\alpha}\exp(-(x-\mu)/\alpha)$ for $x \ge \mu$, $F(x) = 1 - \exp(-(x-\mu)/\alpha)$.
    - Mean: $\mu + \alpha\,\Gamma(1 + 1/\gamma)$.
- **Compatibility decisions & caller impact:**
  - **Location boundary (`value == location`):** Changed from the previous unverified kernel (which returned `0.0` at `value == location` for all shapes) to the published NIST / `scipy.stats.weibull_min` right-hand limit: `0.0` for `shape > 1`, `1.0 / scale` for `shape == 1`, and `math.inf` for `0 < shape < 1` (computed explicitly without emitting NumPy `RuntimeWarning`s). Below `location`, both PDF and lower CDF return `0.0` (`1.0` for `upper_tail=True`).
  - **Subnormal right tails:** `weibull_cdf(..., upper_tail=True)` uses `scipy.stats.weibull_min.sf`, preserving subnormal survival probabilities (e.g., `weibull_cdf(710, 1, 1, upper_tail=True) == math.exp(-710) > 0` instead of premature clamping at `ADAPTER_LOG_BOUND`).
  - **Extreme-tail PDF & overflow:** Extreme right-tail `inf * 0 -> NaN` from direct `pdf` evaluation falls back to `exp(logpdf)` -> `0.0` (e.g., `weibull_pdf(1e308, 2, 1) == 0.0`). Non-finite `z = (x - loc) / scale`, non-finite density, or non-finite mean (e.g., `weibull_mean(1e-4, 1.0)`) raise `OverflowError`.
  - **Presenter & UI caller fixes (`statcraft/app.py`):**
    1. `Presenter.weibull` now raises `ValueError("Weibull PDF is unbounded at the location boundary when shape < 1.")` when `weibull_pdf` returns `math.inf`, matching `statcraft/probability.py` and preserving `statcraft/session.py`'s finite-JSON (`allow_nan=False`) invariant for `.mpx` project saves.
    2. Fixed a pre-existing bug in `statcraft/app.py:format_entry` (line 8838, previously line 8836) that evaluated `"individual_confidence_level" in (result.get("result") or {})`, which raised `TypeError: argument of type 'float' is not iterable` whenever `Presenter.weibull` formatted a nonzero numeric `result` (blocking `ModernWindow.show_result`, `ModernWindow.weibull_mean`, and `StatCraftApp.weibull`).
- **Test evidence:**
  - `tests/test_engine.py`: `WeibullAnalyticalChecks`
  - `tests/test_app_contract.py`: `test_weibull_supported_methods_and_no_history_on_bad_inputs`, `test_weibull_and_solve_history_persist_to_mpx`
  - Offscreen `ModernWindow.show_result` verification for `weibull("mean", ...)` and `weibull("pdf", ...)`
  - `tests/test_reliability_distribution.py`
- **Remaining uncertainty:** `statcraft/app.py:StatCraftApp.weibull` is a legacy Tkinter method not wired into `StatCraftApp._menus`; `ModernWindow` exposes `weibull_mean` via `ModernWindow.weibull_mean` (and general probability calculations via `statcraft/probability.py`).

### 4. Givens plane rotation

- **Symbols & paths:** `statcraft/engine.py`: `GivensResult`, `givens_rotation`
- **Source classification:** **Library call** (`scipy.linalg.blas.drotg`) + **Independently implemented formula** (explicit calculation of `r = c*a + s*b`, BLAS `DROTG` compact scalar `z` translation, finite/overflow validation, canonical `+0.0`)
- **Source references (retrieved `2026-12-01`):**
  - SciPy BLAS documentation (`scipy.linalg.blas.drotg`, `SciPy >= 1.10.0`, verified `1.18.1`): <https://docs.scipy.org/doc/scipy/reference/linalg.blas.html>
  - Netlib LAPACK/BLAS documentation (`DROTG` / `DLARTG`): <https://www.netlib.org/lapack/explore-html/>
- **What the sources supplied:**
  - Standard BLAS Level 1 `DROTG` plane rotation convention satisfying:
    $$\begin{bmatrix} c & s \\ -s & c \end{bmatrix} \begin{bmatrix} a \\ b \end{bmatrix} = \begin{bmatrix} r \\ 0 \end{bmatrix}, \quad c^2 + s^2 = 1$$
    where `r = c*a + s*b` takes the sign of `a` when `|a| > |b|` and the sign of `b` when `|b| >= |a|`, and `z` encodes `(c, s)` recovery (`z = 0` when `a = b = 0`; `z = s` when `|a| > |b|`; `z = 1/c` when `|b| >= |a|` and `1/c` is finite; else `z = 1`).
- **Compatibility decisions & caller impact:**
  - **Sign and zero convention changes:** Adopted the standard BLAS `DROTG` convention, replacing the previous unverified `b < abs(a)` sign selector, raw `-0.0` sign dependence, `(0, 0) -> z=1` output, and `MIN_NORMAL` subnormal collapse:
    - Example mixed-sign pair `(3, -4)`: now returns `(-5.0, -0.6, 0.8, -1.6666666666666667)` (BLAS `DROTG`) instead of `(5.0, 0.6, -0.8, 1.6666666666666667)`.
    - `(0, -4)` and `(-0.0, -4)`: now both return `(-4.0, 0.0, 1.0, 1.0)` with canonical `+0.0` normalization.
    - `(0, 0)`: now returns `(0.0, 1.0, 0.0, 0.0)` instead of `(0.0, 1.0, 0.0, 1.0)`.
    - Subnormal pairs (e.g., `(1e-310, -1e-310)` and `(MIN_NORMAL, 0)`): `drotg` computes scaled rotations accurately rather than collapsing values at `<= sys.float_info.min` to `(0, 1, 0, ...)`.
  - No production callers in `statcraft/` call `givens_rotation` outside `statcraft/engine.py` and `tests/test_engine.py`.
- **Test evidence:** `tests/test_engine.py`: `GivensAnalyticalChecks` (verifies exact octant/axis cases, rotation identities `c^2 + s^2 = 1`, `c*b - s*a = 0`, `c*a + s*b = r`, `|r| = hypot(a, b)`, BLAS `z` reconstruction of `(c, s)`, subnormal/large pairs, invalid inputs, and radius overflow).
- **Remaining uncertainty:** `scipy.linalg.blas.drotg` wraps the linked BLAS backend; if a future caller assumes `(0, 0)` yields `z = 1`, it must update to BLAS `DROTG` (`z = 0`, `c = 1`, `s = 0`).

### 5. Packed upper-triangular linear solve

- **Symbols & paths:**
  - `statcraft/engine.py`: `TriangularResult`, `packed_triangular_solve`
  - `statcraft/app.py`: `Presenter.solve` (lines 7737–7742), `StatCraftApp.solve` (line 9963)
  - `statcraft/modern_app.py`: `ModernWindow.triangular` (lines 1634, 8008)
- **Source classification:**
  - **Application interface / independently implemented unpacking & validation:** column-major upper packed layout `U[i, j]` at `j * (j + 1) // 2 + i` (`0 <= i <= j < n`, length `n * (n + 1) // 2`, `n >= 1`), finite validation, and exact zero-diagonal short-circuit returning `TriangularResult(j, rhs_copy)`
  - **Library call:** `scipy.linalg.solve_triangular` (`trans="T" if transpose else "N"`, `lower=False`, `check_finite=False`)
- **Source reference (retrieved `2026-12-01`):**
  - SciPy `scipy.linalg.solve_triangular` (`SciPy >= 1.10.0`, verified `1.18.1`): <https://docs.scipy.org/doc/scipy/reference/generated/scipy.linalg.solve_triangular.html>
- **What the source supplied:** Forward/backward triangular substitution via LAPACK `TRTRS` for dense upper-triangular `U * x = b` (`trans='N'`) and `U^T * x = b` (`trans='T'`).
- **Compatibility decisions & caller impact:**
  - Preserved exact StatCraft interface: column-major packed upper layout documented in `ModernWindow.triangular` (`"Upper triangle is stored by columns: U00, U01, U11, U02, U12, U22, …"`), `TriangularResult(-1, solution)` on success, `TriangularResult(j, rhs_copy)` on first zero diagonal `j`, non-mutation of inputs, canonical `+0.0`, and `OverflowError` if computed solution entries exceed binary64 range.
  - Unpacking to an $n \times n$ dense `float64` array trades $O(n^2)$ temporary memory for direct use of SciPy's LAPACK-backed triangular solver; suitable for all interactive worksheet/dialog matrix sizes supported by StatCraft.
- **Test evidence:**
  - `tests/test_engine.py`: `TriangularAnalyticalChecks` (1x1, 2x2, 3x3 hand-solved systems, 5x5 independent residual checks $\|U x - b\|_\infty < 10^{-13}$ and $\|U^T x - b\|_\infty < 10^{-13}$, zero-diagonal short-circuits, overflow, and invalid sizes/inputs)
  - `tests/test_app_contract.py`: `test_packed_solver_and_singular_system`, `test_weibull_and_solve_history_persist_to_mpx`
  - Offscreen `ModernWindow.show_result` verification for `Presenter.solve`
- **Remaining uncertainty:** Very large packed systems near memory limits would allocate an $n \times n$ dense array; `io.MAX_CELLS` (`1_000_000`) bounds interactive worksheet sizes well within memory.

---

## Verification summary (`2026-12-01`)

Commands executed from `work/statcraft` under `../statcraft-build-env/Scripts/python.exe` with `QT_QPA_PLATFORM=offscreen` and `STATCRAFT_TESTING=1`:

- Targeted core, caller, I/O, normality, regression, reliability, quality, and variance suites:
  `python -m unittest tests.test_engine tests.test_app_contract tests.test_io tests.test_normality tests.test_regression tests.test_reliability_distribution tests.test_analyses tests.test_inference tests.test_subgroup_quality tests.test_attribute_quality tests.test_variance_tests tests.test_equal_variances -v`
  (`135` tests `OK`, `1` optional external-fixture skip `test_saved_research_samples_if_present`).
- Checklist required unit command:
  `python -m unittest tests.test_engine tests.test_io tests.test_normality tests.test_regression tests.test_reliability_distribution`
  (`59` tests `OK`, `1` optional external-fixture skip).
- Offscreen `ModernWindow.show_result` check for `Presenter.weibull` (`mean`, `pdf`) and `Presenter.solve`.
- MWX fixture `tests/fixtures/reference-wsave-numeric.mwx` SHA-256 verified as `0e3398ab9f1febbb309af043de11496b5fb51dc8d2e7189c45ed4ea71c6374e9`.
- Full repository CI test suite (`python scripts/run_ci_tests.py`): `3037` tests in `1186.124s` `OK` (`6` skips).
- Version metadata alignment (`python scripts/bump_version.py --check`): `122.0.0` aligned across all 6 metadata files.
- Source smoke verification (`python scripts/verify_built_executable.py --python-module --timeout 120`): `PASSED` (`rows=5, mpx_bytes=5600, xlsx_bytes=2311`).
