"""Quality of a set of timetables: the share of the unit cube that it dominates.

The share is estimated with fixed random points (docs/formulation.md, section 4). All sets are
measured with the same points, so the comparison of two sets is paired.
"""

from collections.abc import Iterable, Sequence
from functools import cache

import numpy as np

N_POINTS = 100_000


@cache
def points(n_objectives: int) -> np.ndarray:
    """The same random points in every call for the same number of objectives."""
    return np.random.default_rng(0).random((N_POINTS, n_objectives))


def hypervolume(members: Iterable[Sequence[float]]) -> float:
    """Share of the points that at least one member reaches in all objectives."""
    members = [np.asarray(member) for member in members]
    if not members:
        return 0.0
    not_reached = points(len(members[0]))
    for member in members:
        reached = (not_reached <= member).all(axis=1)
        not_reached = not_reached[~reached]
    return 1 - len(not_reached) / N_POINTS
