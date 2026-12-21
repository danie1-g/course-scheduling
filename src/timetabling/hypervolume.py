"""Quality of a set of timetables: the share of the unit cube that it dominates.

The share is estimated with fixed random points (docs/formulation.md, section 4). All sets are
measured with the same points, so the comparison of two sets is paired.
"""

from collections.abc import Iterable, Sequence

import numpy as np

N_POINTS = 100_000
POINTS = np.random.default_rng(0).random((N_POINTS, 5))


def hypervolume(members: Iterable[Sequence[float]]) -> float:
    """Share of the points that at least one member reaches in all five objectives."""
    not_reached = POINTS
    for member in members:
        reached = (not_reached <= np.asarray(member)).all(axis=1)
        not_reached = not_reached[~reached]
    return 1 - len(not_reached) / N_POINTS
