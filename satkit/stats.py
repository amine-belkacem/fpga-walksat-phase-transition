"""Statistics used in the figures: Wilson intervals and bootstrap medians.

Runtimes of local search are heavy-tailed, so I report medians and quantiles
with bootstrap confidence intervals, never a bare mean. Runs that hit the flip
cutoff are censored: they count as +inf, which keeps the median honest (if
more than half the runs fail, the median is reported as "above the cutoff",
not as the cutoff value).
"""

from __future__ import annotations

import math

import numpy as np

Z95 = 1.959963984540054  # two-sided 95 % normal quantile


def wilson_interval(successes: int, trials: int, z: float = Z95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if trials <= 0 or not 0 <= successes <= trials:
        raise ValueError(f"need 0 <= successes <= trials and trials > 0, got {successes}/{trials}")
    z2 = z * z
    center = (successes + z2 / 2) / (trials + z2)
    half = z / (trials + z2) * math.sqrt(successes * (trials - successes) / trials + z2 / 4)
    return max(0.0, center - half), min(1.0, center + half)


def bootstrap_quantile_ci(
    values, q: float = 0.5, n_boot: int = 1000, level: float = 0.95, seed: int = 0
) -> tuple[float, float, float]:
    """Return (estimate, low, high) for the q-quantile, percentile bootstrap.

    Values may contain +inf (censored runs). The estimate uses the
    'inverted_cdf' definition, so it is always one of the observed values.
    """
    data = np.asarray(values, dtype=float)
    if data.size == 0:
        raise ValueError("no values")
    rng = np.random.default_rng(seed)
    estimate = float(np.quantile(data, q, method="inverted_cdf"))
    samples = rng.choice(data, size=(n_boot, data.size), replace=True)
    boot = np.quantile(samples, q, axis=1, method="inverted_cdf")
    alpha = (1 - level) / 2
    low = float(np.quantile(boot, alpha, method="inverted_cdf"))
    high = float(np.quantile(boot, 1 - alpha, method="inverted_cdf"))
    return estimate, low, high
