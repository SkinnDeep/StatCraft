"""Unit tests for StatCraft core numeric primitives and normalization contracts.

Expectations are derived from Python's ``math`` specification, NIST/SEMATECH
e-Handbook Section 1.3.6.6.8, SciPy ``weibull_min`` / ``solve_triangular`` /
``blas.drotg`` conventions, BLAS ``DROTG`` identities, independent residual
checks, and the tracked MWX numeric fixture provenance.

Run: python -m unittest tests.test_engine -v (from work/statcraft).
"""
import hashlib
import json
import math
from pathlib import Path
import sys
import unittest
import warnings

import numpy as np

from statcraft.engine import (
    MISSING_SENTINEL,
    GivensResult,
    TriangularResult,
    exp_adapter,
    givens_rotation,
    normalize_numbers,
    normalize_numeric,
    packed_triangular_solve,
    power_adapter,
    weibull_cdf,
    weibull_mean,
    weibull_pdf,
)


def _reconstruct_drotg(z: float) -> tuple[float, float]:
    """Reconstruct (c, s) from BLAS DROTG's compact scalar z."""
    if z == 0.0:
        return 1.0, 0.0
    if z == 1.0:
        return 0.0, 1.0
    if abs(z) < 1.0:
        s = z
        c = math.sqrt(1.0 - z * z)
        return c, s
    c = 1.0 / z
    s = math.sqrt(1.0 - c * c)
    return c, s


class NumericStorageContract(unittest.TestCase):
    def test_missing_edge_cases(self):
        for value in (None, math.nan, math.inf, -math.inf, MISSING_SENTINEL):
            with self.subTest(value=value):
                self.assertIsNone(normalize_numeric(value))

    def test_signed_zero_and_finite_values(self):
        zero = normalize_numeric(-0.0)
        self.assertEqual(zero, 0.0)
        self.assertEqual(math.copysign(1.0, zero), 1.0)
        normalized = normalize_numbers([1, -2.5, None, -0.0])
        self.assertEqual(normalized, [1.0, -2.5, None, 0.0])
        self.assertEqual(math.copysign(1.0, normalized[3]), 1.0)
        below_sentinel = math.nextafter(MISSING_SENTINEL, 0)
        self.assertEqual(normalize_numeric(below_sentinel), below_sentinel)

    def test_invalid_types_are_not_silently_coerced(self):
        for value in ("3", True, 1j):
            with self.assertRaises(TypeError):
                normalize_numeric(value)
        with self.assertRaises(ValueError):
            normalize_numeric(10 ** 1000)

    def test_tracked_mwx_fixture_hash_and_sentinel_mapping(self):
        fixtures = Path(__file__).resolve().parent / "fixtures"
        provenance = json.loads(
            (fixtures / "reference-wsave-numeric.provenance.json").read_text(encoding="utf8")
        )
        raw = (fixtures / provenance["fixture"]).read_bytes()
        self.assertEqual(len(raw), provenance["bytes"])
        self.assertEqual(hashlib.sha256(raw).hexdigest(), provenance["sha256"])
        self.assertEqual(
            normalize_numbers([7, MISSING_SENTINEL, MISSING_SENTINEL, MISSING_SENTINEL, MISSING_SENTINEL]),
            [7.0, None, None, None, None],
        )


class AdapterContracts(unittest.TestCase):
    def test_exp_matches_python_math_and_ieee_bounds(self):
        for x in (-5.0, -0.0, 0.0, 2.5):
            self.assertEqual(exp_adapter(x), math.exp(x))
        self.assertEqual(math.copysign(1.0, exp_adapter(-1000.0)), 1.0)
        self.assertEqual(exp_adapter(-1000.0), 0.0)
        # IEEE 754 subnormals are preserved rather than clamped at an arbitrary bound.
        self.assertEqual(exp_adapter(-710.0), math.exp(-710.0))
        self.assertGreater(exp_adapter(-710.0), 0.0)
        with self.assertRaises(OverflowError):
            exp_adapter(710.0)
        for bad in ("1", True, 1j):
            with self.assertRaises(TypeError):
                exp_adapter(bad)

    def test_power_domain_underflow_overflow_and_canonical_zero(self):
        self.assertEqual(power_adapter(0, 3), 0.0)
        self.assertEqual(power_adapter(0, 0), 1.0)
        self.assertEqual(power_adapter(-2, 3), -8.0)
        self.assertEqual(power_adapter(-2, 4), 16.0)
        self.assertEqual(power_adapter(2, -2000), 0.0)
        underflow_neg = power_adapter(-2, -2001)
        self.assertEqual(underflow_neg, 0.0)
        self.assertEqual(math.copysign(1.0, underflow_neg), 1.0)
        for base, exp in ((0, -2), (-2, 0.5)):
            with self.assertRaises(ValueError):
                power_adapter(base, exp)
        with self.assertRaises(OverflowError):
            power_adapter(2, 2000)
        for bad in ("2", False, 1j):
            with self.assertRaises(TypeError):
                power_adapter(bad, 2)
            with self.assertRaises(TypeError):
                power_adapter(2, bad)

    def test_nonfinite_adapter_inputs_rejected(self):
        for value in (None, math.nan, math.inf, -math.inf, MISSING_SENTINEL):
            with self.assertRaises(ValueError):
                exp_adapter(value)
            with self.assertRaises(ValueError):
                power_adapter(2, value)
            with self.assertRaises(ValueError):
                power_adapter(value, 2)


class WeibullAnalyticalChecks(unittest.TestCase):
    def test_exponential_special_case_and_translated_mean_identities(self):
        self.assertAlmostEqual(weibull_pdf(4, 1, 2), math.exp(-2) / 2, places=15)
        self.assertAlmostEqual(weibull_cdf(4, 1, 2), 1.0 - math.exp(-2), places=15)
        self.assertAlmostEqual(weibull_cdf(4, 1, 2, upper_tail=True), math.exp(-2), places=15)
        self.assertAlmostEqual(weibull_pdf(7, 1, 2, location=3), math.exp(-2) / 2, places=15)
        self.assertAlmostEqual(weibull_cdf(7, 1, 2, location=3), 1.0 - math.exp(-2), places=15)

        # Mean identity: location + scale * Gamma(1 + 1 / shape).
        self.assertAlmostEqual(weibull_mean(1, 2, 3), 5.0, places=14)
        self.assertAlmostEqual(weibull_mean(2, 4, -1), 2.0 * math.sqrt(math.pi) - 1.0, places=14)
        self.assertAlmostEqual(weibull_mean(0.5, 3, 2), 8.0, places=13)
        with self.assertRaises(OverflowError):
            weibull_mean(1e-4, 1.0)

    def test_location_boundary_behavior_by_shape(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            for location in (0.0, 5.0):
                for shape in (0.5, 1.0, 2.0):
                    below = location - 3.0
                    self.assertEqual(weibull_pdf(below, shape, 2.0, location=location), 0.0)
                    self.assertEqual(weibull_cdf(below, shape, 2.0, location=location), 0.0)
                    self.assertEqual(
                        weibull_cdf(below, shape, 2.0, location=location, upper_tail=True),
                        1.0,
                    )
                    self.assertEqual(weibull_cdf(location, shape, 2.0, location=location), 0.0)
                    self.assertEqual(
                        weibull_cdf(location, shape, 2.0, location=location, upper_tail=True),
                        1.0,
                    )
                at_sub = weibull_pdf(location, 0.5, 2.0, location=location)
                self.assertTrue(math.isinf(at_sub) and at_sub > 0.0)
                self.assertAlmostEqual(weibull_pdf(location, 1.0, 2.0, location=location), 0.5, places=15)
                self.assertEqual(weibull_pdf(location, 2.0, 2.0, location=location), 0.0)
        self.assertEqual(caught, [])

    def test_small_probabilities_extreme_tails_and_overflow(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            lower = weibull_cdf(1e-20, 1, 1)
            self.assertGreater(lower, 0.0)
            self.assertAlmostEqual(lower / 1e-20, 1.0, places=14)
            self.assertAlmostEqual(
                weibull_cdf(2, 2, 3) + weibull_cdf(2, 2, 3, upper_tail=True),
                1.0,
                places=15,
            )
            # Subnormal survival probabilities stay nonzero until IEEE 754 underflow.
            self.assertAlmostEqual(weibull_cdf(710, 1, 1, upper_tail=True), math.exp(-710), places=320)
            self.assertGreater(weibull_cdf(710, 1, 1, upper_tail=True), 0.0)
            self.assertEqual(weibull_cdf(800, 1, 1, upper_tail=True), 0.0)
            self.assertEqual(weibull_cdf(800, 1, 1), 1.0)
            self.assertEqual(weibull_pdf(1e308, 2, 1), 0.0)
            with self.assertRaises(OverflowError):
                weibull_pdf(1e308, 2, 1, location=-1e308)
        self.assertEqual(caught, [])

    def test_missing_observations_and_invalid_parameters(self):
        for value in (None, math.nan, math.inf, -math.inf, MISSING_SENTINEL):
            self.assertIsNone(weibull_pdf(value, 2, 3))
            self.assertIsNone(weibull_cdf(value, 2, 3))
        for shape, scale in (
            (0, 1),
            (-1, 1),
            (1, 0),
            (1, -2),
            (math.inf, 1),
            (None, 1),
            (1, MISSING_SENTINEL),
        ):
            with self.assertRaises(ValueError):
                weibull_pdf(1, shape, scale)
            with self.assertRaises(ValueError):
                weibull_cdf(1, shape, scale)
            with self.assertRaises(ValueError):
                weibull_mean(shape, scale)
        with self.assertRaises(ValueError):
            weibull_pdf(1, 2, 1, location=math.inf)
        with self.assertRaises(TypeError):
            weibull_cdf(1, 2, 1, upper_tail=1)


class GivensAnalyticalChecks(unittest.TestCase):
    def test_radius_rounds_correctly_for_smallest_subnormal_pair(self):
        smallest = math.ulp(0.0)
        result = givens_rotation(smallest, -smallest)
        self.assertEqual(result.r, -smallest)
        self.assertAlmostEqual(result.c ** 2 + result.s ** 2, 1.0, places=14)

    def test_blas_drotg_convention_identities_and_z_reconstruction(self):
        exact_cases = (
            (3, 4, 5.0, 0.6, 0.8),
            (3, -4, -5.0, -0.6, 0.8),
            (-3, -4, -5.0, 0.6, 0.8),
            (-3, 4, 5.0, -0.6, 0.8),
            (4, -3, 5.0, 0.8, -0.6),
            (-4, 3, -5.0, 0.8, -0.6),
            (0, -4, -4.0, 0.0, 1.0),
            (-0.0, -4, -4.0, 0.0, 1.0),
            (4, 0, 4.0, 1.0, 0.0),
            (-4, 0, -4.0, 1.0, 0.0),
        )
        for a, b, expected_r, expected_c, expected_s in exact_cases:
            with self.subTest(a=a, b=b):
                result = givens_rotation(a, b)
                self.assertIsInstance(result, GivensResult)
                self.assertAlmostEqual(result.r, expected_r, places=14)
                self.assertAlmostEqual(result.c, expected_c, places=14)
                self.assertAlmostEqual(result.s, expected_s, places=14)
                c_rec, s_rec = _reconstruct_drotg(result.z)
                self.assertAlmostEqual(c_rec, result.c, places=14)
                self.assertAlmostEqual(s_rec, result.s, places=14)

        scale_cases = (
            (3.0, 4.0),
            (3.0, -4.0),
            (-3.0, -4.0),
            (3.0, -3.0),
            (-3.0, 3.0),
            (1e200, -1e200),
            (1e-200, -1e-200),
            (1e-305, 1e-305),
            (1e-310, -1e-310),
            (1e300, 1e-300),
            (1e-300, 1e300),
            (1e-310, 1.0),
        )
        for a, b in scale_cases:
            with self.subTest(a=a, b=b):
                result = givens_rotation(a, b)
                self.assertAlmostEqual(result.c ** 2 + result.s ** 2, 1.0, places=14)
                tol = max(1e-14 * abs(result.r), 2.0 * math.ulp(result.r))
                self.assertLessEqual(abs(result.c * b - result.s * a), tol)
                self.assertLessEqual(abs(result.c * a + result.s * b - result.r), tol)
                expected_mag = math.hypot(a, b)
                self.assertLessEqual(
                    abs(abs(result.r) - expected_mag),
                    max(1e-14 * expected_mag, 2.0 * math.ulp(expected_mag)),
                )
                c_rec, s_rec = _reconstruct_drotg(result.z)
                self.assertAlmostEqual(c_rec, result.c, places=14)
                self.assertAlmostEqual(s_rec, result.s, places=14)

    def test_zero_pair_and_invalid_or_overflowing_inputs(self):
        for a, b in ((0, 0), (-0.0, 0.0), (0.0, -0.0)):
            result = givens_rotation(a, b)
            self.assertEqual(result, (0.0, 1.0, 0.0, 0.0))
            for field in result:
                self.assertEqual(math.copysign(1.0, field), 1.0)
        for value in (None, math.nan, math.inf, -math.inf, MISSING_SENTINEL):
            with self.assertRaises(ValueError):
                givens_rotation(value, 1)
            with self.assertRaises(ValueError):
                givens_rotation(1, value)
        with self.assertRaises(OverflowError):
            givens_rotation(sys.float_info.max, sys.float_info.max)


class TriangularAnalyticalChecks(unittest.TestCase):
    def test_independent_hand_solved_systems(self):
        # U = [[2, 1, -1], [0, 3, 2], [0, 0, 4]], expected x = [1, -2, 3].
        packed = [2, 1, 3, -1, 2, 4]
        rhs = [-3, 0, 12]
        res = packed_triangular_solve(packed, rhs)
        self.assertIsInstance(res, TriangularResult)
        self.assertEqual(res.status, -1)
        self.assertEqual(res.solution, [1.0, -2.0, 3.0])

        res_t = packed_triangular_solve(packed, [2, -5, 7], True)
        self.assertEqual(res_t, (-1, [1.0, -2.0, 3.0]))
        self.assertEqual(rhs, [-3, 0, 12])
        self.assertEqual(packed, [2, 1, 3, -1, 2, 4])
        self.assertEqual(packed_triangular_solve([2], [8]), (-1, [4.0]))

    def test_independent_residual_check_on_larger_system(self):
        upper = np.array(
            [
                [3.0, -1.5, 2.0, 0.5, -1.0],
                [0.0, 4.0, 1.25, -2.0, 0.75],
                [0.0, 0.0, -2.5, 3.0, 1.5],
                [0.0, 0.0, 0.0, 5.0, -2.25],
                [0.0, 0.0, 0.0, 0.0, 2.0],
            ]
        )
        n = upper.shape[0]
        packed = [float(upper[i, j]) for j in range(n) for i in range(j + 1)]
        rhs = [2.0, -3.5, 4.25, 1.0, -6.0]

        res = packed_triangular_solve(packed, rhs, transpose=False)
        self.assertEqual(res.status, -1)
        residual = np.max(np.abs(upper @ np.asarray(res.solution) - np.asarray(rhs)))
        self.assertLess(residual, 1e-13)

        res_t = packed_triangular_solve(packed, rhs, transpose=True)
        self.assertEqual(res_t.status, -1)
        residual_t = np.max(np.abs(upper.T @ np.asarray(res_t.solution) - np.asarray(rhs)))
        self.assertLess(residual_t, 1e-13)

    def test_first_zero_diagonal_and_unchanged_rhs(self):
        self.assertEqual(packed_triangular_solve([0, 2, 0], [7, 8]), (0, [7.0, 8.0]))
        res = packed_triangular_solve([1, 2, -0.0], [7, -0.0])
        self.assertEqual(res, (1, [7.0, 0.0]))
        self.assertEqual(math.copysign(1.0, res.solution[1]), 1.0)

    def test_sizes_overflow_and_nonfinite_data_rejected(self):
        for packed, rhs in (([], []), ([1], [1, 2]), ([1, 2], [1]), ([1, 2, 3, 4], [1, 2])):
            with self.assertRaises(ValueError):
                packed_triangular_solve(packed, rhs)
        for value in (None, math.nan, math.inf, -math.inf, MISSING_SENTINEL):
            with self.assertRaises(ValueError):
                packed_triangular_solve([value], [1])
            with self.assertRaises(ValueError):
                packed_triangular_solve([1], [value])
        with self.assertRaises(TypeError):
            packed_triangular_solve([1], [1], transpose=1)
        with self.assertRaises(OverflowError):
            packed_triangular_solve([1e-308], [1e300])


if __name__ == "__main__":
    unittest.main()
