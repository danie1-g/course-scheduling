"""The Monte Carlo hypervolume against volumes that are known exactly."""

import pytest

from timetabling.hypervolume import hypervolume


def test_one_point():
    assert hypervolume([(0.5,) * 5]) == pytest.approx(0.5**5, abs=0.005)


def test_overlapping_boxes_count_once():
    # Two boxes of volume 1/2 that share a box of volume 1/4.
    members = [(0.5, 1, 1, 1, 1), (1, 0.5, 1, 1, 1)]
    assert hypervolume(members) == pytest.approx(0.75, abs=0.005)


def test_dominated_member_adds_nothing():
    assert hypervolume([(0.8,) * 5, (0.7,) * 5]) == hypervolume([(0.8,) * 5])


def test_empty_set_and_perfect_point():
    assert hypervolume([]) == 0
    assert hypervolume([(1,) * 5]) == 1
