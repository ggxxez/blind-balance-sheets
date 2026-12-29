import random

import numpy as np
import pytest

from blind.round2 import arrange, blur, effects, named_guess, partners, show, two_digits


@pytest.mark.parametrize(
    "value,expected", [(123.4, 120), (-0.0456, -0.046), (9.96, 10), (0, 0), (0.0123, 0.012)]
)
def test_two_digits(value, expected):
    assert two_digits(value) == pytest.approx(expected)


@pytest.mark.parametrize(
    "value,expected", [(0.015, "0.015"), (120.0, "120"), (-4.1, "-4.1"), (0.0, "0"), (None, "n/a")]
)
def test_small_figures_are_never_printed_as_zero(value, expected):
    assert show(value) == expected


def test_blur_keeps_signs_and_gaps_and_is_centred():
    case = {"years": [{"total_assets": 200.0, "net_income": -20.0, "x": None}] * 3}
    rng = random.Random(1)
    rows = [blur(case, rng)[2] for _ in range(4000)]
    assert all(r["net_income"] < 0 and r["x"] is None for r in rows)
    assert sorted(r["net_income"] for r in rows)[2000] == pytest.approx(-10, rel=0.03)


CASES = [{"id": f"C{i}", "pair": i // 2} for i in range(80)]


def test_no_file_holds_both_members_of_a_pair():
    files = arrange(CASES, random.Random(3))
    assert sorted(c["id"] for f in files for c in f) == sorted(c["id"] for c in CASES)
    assert all(len({c["pair"] for c in f}) == 10 for f in files)


def test_partners_are_mutual():
    other = partners(CASES)
    assert all(other[other[c["id"]]["id"]]["id"] == c["id"] != other[c["id"]]["id"] for c in CASES)


def effect_of(rule):
    failed, pair = np.tile([True, False], 5), np.repeat(np.arange(5), 2)
    own = np.array([rule(figures=f, name=f) for f in failed], float)
    swapped = np.array([rule(figures=f, name=not f) for f in failed], float)
    name, figures = effects({"own": own, "swapped": swapped}, failed, pair)
    return name.mean(), figures.mean()


def test_effects_separate_name_from_figures():
    assert effect_of(lambda figures, name: 90 * name) == (90, 0)
    assert effect_of(lambda figures, name: 90 * figures) == (0, 90)
    assert effect_of(lambda figures, name: 30 * figures + 50 * name) == (50, 30)


def test_generic_words_do_not_count_as_a_right_name():
    assert not named_guess("Community Health Systems", {"name": "Quorum Health Corp"})
    assert not named_guess("unknown (perhaps Quorum)", {"name": "Quorum Health Corp"})
    assert named_guess("Quorum Health", {"name": "Quorum Health Corp"})
