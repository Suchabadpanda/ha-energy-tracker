"""Has something changed? Two groups of days compared, allowing for the weather.

A heat pump uses more on a cold day, so the days after a change cannot simply be set against
the days before it. Each figure is fitted against how cold its day was (degree days), with
one slope shared by both groups, and the difference left between the groups is the change
that the weather does not explain (an analysis of covariance).

It comes with a margin: how far apart two groups of days like these would be by chance. A
difference inside it is not a finding, however large it looks. Days next to each other are
alike, which the margin does not know, so treat a difference only just outside it with care.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MIN_DAYS = 4  # in each group


@dataclass(frozen=True)
class Effect:
    before: float  # the average before, as it was
    expected: float  # what the days before would have averaged in the later days' weather
    after: float  # the average after
    margin: float  # half the width of the interval around `change`
    days: tuple[int, int]

    @property
    def change(self) -> float:
        return self.after - self.expected

    @property
    def percent(self) -> float | None:
        return self.change / self.expected * 100 if self.expected > 1e-9 else None

    @property
    def sure(self) -> bool:
        """True when the difference is more than chance would be expected to give."""
        return abs(self.change) > self.margin


def critical(freedom: int, strict: bool = False) -> float:
    """Student's t, two-sided: 95%, or 99% when `strict`. Within 1% from 5 degrees up."""
    if strict:
        return 2.576 + 4.9 / freedom + 10 / freedom**2
    return 1.96 + 2.37 / freedom + 2.8 / freedom**2


def compare(
    before: list[tuple[float, float]],
    after: list[tuple[float, float]],
    strict: bool = False,
    weather: bool = True,
) -> Effect | None:
    """The change from `before` to `after`, each a list of (degree days, figure) by day.

    With `weather` off, or in weather that hardly varied, the averages are compared as they
    are. None with too few days to say anything.
    """
    n1, n2 = len(before), len(after)
    if min(n1, n2) < MIN_DAYS:
        return None
    x1, x2 = (sum(x for x, _ in g) / len(g) for g in (before, after))
    y1, y2 = (sum(y for _, y in g) / len(g) for g in (before, after))
    sxx = sxy = syy = 0.0
    for group, mx, my in ((before, x1, y1), (after, x2, y2)):
        for x, y in group:
            sxx += (x - mx) ** 2
            sxy += (x - mx) * (y - my)
            syy += (y - my) ** 2
    use = weather and sxx > 1.0
    slope = sxy / sxx if use else 0.0
    freedom = n1 + n2 - (3 if use else 2)
    spread = max(0.0, syy - slope * sxy) / freedom
    apart = (x2 - x1) ** 2 / sxx if use else 0.0
    error = math.sqrt(spread * (1 / n1 + 1 / n2 + apart))
    return Effect(y1, y1 + slope * (x2 - x1), y2, critical(freedom, strict) * error, (n1, n2))
