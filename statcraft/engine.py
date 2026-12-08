"""Numerical primitives and normalization helpers for StatCraft.

Implemented from public mathematical references and documented standard-library,
NumPy, and SciPy APIs (see ``docs/statistical-core-provenance.md``):

- Numeric normalization and missing-value policy: StatCraft represents missing
  numeric values internally as ``None`` and canonicalizes ``-0.0`` to ``+0.0``.
  ``MISSING_SENTINEL`` (``1.23456e30``) is retained solely for worksheet format
  compatibility with observed external MWX/MPX numeric columns.
- Exponential and power adapters: Python ``math.exp`` and ``math.pow``.
- Weibull PDF, CDF/SF, and mean: NIST/SEMATECH e-Handbook Section 1.3.6.6.8
  parameterization via ``scipy.stats.weibull_min``.
- Givens plane rotation: BLAS Level 1 ``DROTG`` convention with scaled
  coefficients and a radius computed by ``math.hypot``.
- Packed upper-triangular solve: column-major packed interface solved via
  ``scipy.linalg.solve_triangular`` after validated unpacking.
"""

import math
import numbers
from typing import Iterable, List, NamedTuple, Optional, Sequence

import numpy as np
from scipy import linalg as scipy_linalg, stats as scipy_stats


# Observed external MWX/MPX numeric missing-value sentinel (format compatibility only).
MISSING_SENTINEL = 1.23456e30


def _canonical_zero(value: float) -> float:
    """Map negative zero to positive zero while leaving nonzero floats unchanged."""
    return 0.0 if value == 0.0 else value


def normalize_numeric(value: Optional[float]) -> Optional[float]:
    """Return a finite float, canonical +0.0, or None for numeric missing.

    ``None``, ``NaN``, either infinity, and the format-compatibility sentinel
    ``MISSING_SENTINEL`` become ``None``. Text, bool, and complex inputs are
    rejected with ``TypeError``; integers outside IEEE 754 binary64 range raise
    ``ValueError``.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise TypeError("A real numeric scalar or None is required.")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError("Numeric input exceeds binary64 conversion range.") from exc
    if not math.isfinite(result) or result == MISSING_SENTINEL:
        return None
    return _canonical_zero(result)


def normalize_numbers(values: Iterable[Optional[float]]) -> List[Optional[float]]:
    """Normalize an iterable of scalar observations via ``normalize_numeric``."""
    return [normalize_numeric(value) for value in values]


def _finite(value: float, label: str) -> float:
    """Validate a scalar input as finite, non-missing, and real; canonicalize -0.0."""
    result = normalize_numeric(value)
    if result is None:
        raise ValueError(f"{label} must be finite and nonmissing.")
    return result


def exp_adapter(value: float) -> float:
    """Evaluate ``math.exp(value)`` for finite real inputs with canonical +0.0.

    Subnormal outputs and underflow to ``0.0`` follow Python ``math.exp`` /
    IEEE 754 binary64 semantics; positive overflow raises ``OverflowError``.
    Missing, non-finite, or sentinel inputs raise ``ValueError``.
    """
    finite_value = _finite(value, "Exponential argument")
    return _canonical_zero(math.exp(finite_value))


def power_adapter(base: float, exponent: float) -> float:
    """Evaluate ``math.pow(base, exponent)`` for finite real inputs.

    Domain errors (negative zero power or negative base with a non-integer
    exponent) raise ``ValueError`` per Python's ``math.pow`` specification,
    overflow raises ``OverflowError``, and zero outputs are canonicalized to
    ``+0.0``. Missing, non-finite, or sentinel inputs raise ``ValueError``.
    """
    finite_base = _finite(base, "Power base")
    finite_exponent = _finite(exponent, "Power exponent")
    return _canonical_zero(math.pow(finite_base, finite_exponent))


def _weibull_parameters(shape: float, scale: float, location: float) -> tuple[float, float, float]:
    """Validate finite Weibull shape (> 0), scale (> 0), and location parameters."""
    shape = _finite(shape, "Weibull shape")
    scale = _finite(scale, "Weibull scale")
    location = _finite(location, "Weibull location")
    if shape <= 0.0 or scale <= 0.0:
        raise ValueError("Weibull shape and scale must be positive.")
    return shape, scale, location


def weibull_pdf(
    value: Optional[float],
    shape: float,
    scale: float,
    location: float = 0.0,
) -> Optional[float]:
    """Three-parameter Weibull PDF via ``scipy.stats.weibull_min``.

    Missing observations return ``None``. Below ``location``, density is
    ``0.0``. At ``value == location``, density follows the right-hand limit of
    the NIST / SciPy parameterization: ``0.0`` when ``shape > 1``, ``1 / scale``
    when ``shape == 1`` (exponential special case), and ``math.inf`` when
    ``0 < shape < 1``.
    """
    shape, scale, location = _weibull_parameters(shape, scale, location)
    normalized = normalize_numeric(value)
    if normalized is None:
        return None
    if normalized < location:
        return 0.0
    if normalized == location:
        if shape > 1.0:
            return 0.0
        if shape == 1.0:
            density = 1.0 / scale
            if not math.isfinite(density):
                raise OverflowError("Weibull density exceeds binary64 range.")
            return _canonical_zero(density)
        return math.inf
    standardized = (normalized - location) / scale
    if not math.isfinite(standardized):
        raise OverflowError("Standardized Weibull argument exceeds binary64 range.")
    with np.errstate(all="ignore"):
        density = float(scipy_stats.weibull_min.pdf(normalized, shape, loc=location, scale=scale))
        if math.isnan(density):
            log_density = float(
                scipy_stats.weibull_min.logpdf(normalized, shape, loc=location, scale=scale)
            )
            if math.isnan(log_density):
                raise OverflowError("Weibull density exceeds binary64 range.")
            density = math.exp(log_density)
    if not math.isfinite(density):
        raise OverflowError("Weibull density exceeds binary64 range.")
    return _canonical_zero(density)


def weibull_cdf(
    value: Optional[float],
    shape: float,
    scale: float,
    location: float = 0.0,
    upper_tail: bool = False,
) -> Optional[float]:
    """Three-parameter Weibull lower CDF or upper survival tail via ``scipy.stats.weibull_min``.

    Missing observations return ``None``. At or below ``location``, returns
    ``1.0`` when ``upper_tail=True`` and ``0.0`` when ``upper_tail=False``.
    """
    shape, scale, location = _weibull_parameters(shape, scale, location)
    if not isinstance(upper_tail, bool):
        raise TypeError("upper_tail must be Boolean.")
    normalized = normalize_numeric(value)
    if normalized is None:
        return None
    if normalized <= location:
        return 1.0 if upper_tail else 0.0
    with np.errstate(over="ignore", under="ignore"):
        if upper_tail:
            prob = float(scipy_stats.weibull_min.sf(normalized, shape, loc=location, scale=scale))
        else:
            prob = float(scipy_stats.weibull_min.cdf(normalized, shape, loc=location, scale=scale))
    if not math.isfinite(prob):
        raise OverflowError("Weibull cumulative probability exceeds binary64 range.")
    return _canonical_zero(prob)


def weibull_mean(shape: float, scale: float, location: float = 0.0) -> float:
    """Mean of the three-parameter Weibull distribution via ``scipy.stats.weibull_min``."""
    shape, scale, location = _weibull_parameters(shape, scale, location)
    with np.errstate(over="ignore", under="ignore"):
        result = float(scipy_stats.weibull_min.mean(shape, loc=location, scale=scale))
    if not math.isfinite(result):
        raise OverflowError("Weibull mean exceeds binary64 range.")
    return _canonical_zero(result)


class GivensResult(NamedTuple):
    r: float
    c: float
    s: float
    z: float


def givens_rotation(a: float, b: float) -> GivensResult:
    """Generate a Givens plane rotation using the BLAS ``DROTG`` convention.

    The rotation satisfies ``[c, s; -s, c] @ [a, b] = [r, 0]``, with
    ``r = c*a + s*b`` and compact BLAS recovery scalar ``z``
    (``0.0`` when ``a == b == 0.0``; ``s`` when ``|a| > |b|``; ``1.0 / c`` when
    ``|b| >= |a|`` and ``1.0 / c`` is finite; else ``1.0``). Signed-zero inputs
    are canonicalized to ``+0.0``; non-finite or sentinel inputs raise
    ``ValueError`` and overflowing radii raise ``OverflowError``.
    """
    a = _finite(a, "Givens a")
    b = _finite(b, "Givens b")
    if a == 0.0 and b == 0.0:
        return GivensResult(0.0, 1.0, 0.0, 0.0)
    magnitude = math.hypot(a, b)
    if not math.isfinite(magnitude):
        raise OverflowError("Givens rotation radius exceeds binary64 range.")

    a_dominates = abs(a) > abs(b)
    dominant = a if a_dominates else b
    r = math.copysign(magnitude, dominant)
    # Normalize before forming the coefficients so a subnormal radius never
    # becomes their denominator. The signed scale also supplies the DROTG sign.
    scaled_a, scaled_b = a / dominant, b / dominant
    scaled_radius = math.hypot(scaled_a, scaled_b)
    c = _canonical_zero(scaled_a / scaled_radius)
    s = _canonical_zero(scaled_b / scaled_radius)
    if a_dominates:
        z = s
    elif c != 0.0:
        inv_c = 1.0 / c
        z = inv_c if math.isfinite(inv_c) else 1.0
    else:
        z = 1.0
    return GivensResult(_canonical_zero(r), c, s, _canonical_zero(z))


class TriangularResult(NamedTuple):
    status: int
    solution: List[float]


def packed_triangular_solve(
    packed: Sequence[float],
    rhs: Sequence[float],
    transpose: bool = False,
) -> TriangularResult:
    """Solve ``U * x = b`` or ``U.T * x = b`` from column-major upper packed storage.

    For an ``n x n`` upper triangular matrix ``U``, element ``U[i, j]``
    (``0 <= i <= j < n``) is stored at index ``j * (j + 1) // 2 + i``, requiring
    ``len(packed) == n * (n + 1) // 2`` and ``n == len(rhs) >= 1``. An exact
    zero diagonal returns ``TriangularResult(j, rhs_copy)`` at the first
    zero-based singular diagonal ``j``; successful solves return
    ``TriangularResult(-1, solution)`` via ``scipy.linalg.solve_triangular``.
    """
    if not isinstance(transpose, bool):
        raise TypeError("transpose must be Boolean.")
    n = len(rhs)
    if n < 1 or len(packed) != n * (n + 1) // 2:
        raise ValueError("A nonempty RHS and exactly n*(n+1)/2 packed entries are required.")
    data = [_finite(v, "Packed matrix value") for v in packed]
    rhs_values = [_finite(v, "Right-hand-side value") for v in rhs]

    upper = np.zeros((n, n), dtype=float)
    for j in range(n):
        col_offset = j * (j + 1) // 2
        for i in range(j + 1):
            upper[i, j] = data[col_offset + i]

    for j in range(n):
        if upper[j, j] == 0.0:
            return TriangularResult(j, rhs_values)

    with np.errstate(over="ignore", under="ignore"):
        solved = scipy_linalg.solve_triangular(
            upper,
            np.asarray(rhs_values, dtype=float),
            trans="T" if transpose else "N",
            lower=False,
            check_finite=False,
        )
    solution = [_canonical_zero(float(v)) for v in solved]
    if not all(math.isfinite(v) for v in solution):
        raise OverflowError("Triangular solve arithmetic exceeded binary64 range.")
    return TriangularResult(-1, solution)
