import numpy as np
import pytest

from blind.draw import INDUSTRIES, allowed, fingerprint, industry
from blind.score import auc, bootstrap, words


def test_auc_by_hand():
    failed = np.array([True, True, False, False])
    assert auc(np.array([4.0, 3, 2, 1]), failed) == 1
    assert auc(np.array([1.0, 1, 1, 1]), failed) == 0.5
    assert auc(np.array([4.0, 1, 2, 1]), failed) == pytest.approx((2 + 0.5) / 4)


def test_a_useless_judge_scores_a_half():
    rng = np.random.default_rng(1)
    failed = np.tile([True, False], 40)
    assert np.mean([auc(rng.random(80), failed) for _ in range(2000)]) == pytest.approx(0.5, abs=0.01)


def test_identical_judges_never_differ():
    failed, pair = np.tile([True, False], 40), np.repeat(np.arange(40), 2)
    risk = np.random.default_rng(2).random(80)
    draws = bootstrap({"a": risk, "b": risk * 3 + 1}, failed, pair)
    assert np.all(draws["a"] == draws["b"])


def test_financial_companies_are_left_out():
    assert not allowed("6021") and allowed("5311") and not allowed(None) and not allowed("9995")


def test_industry_codes_do_not_overlap():
    codes = [c for r in INDUSTRIES for c in r]
    assert len(codes) == len(set(codes))
    assert industry("5311") == "Retail and restaurants"


def test_fingerprint_changes_with_any_edit():
    assert fingerprint("a") != fingerprint("a ")


def test_name_words_ignore_company_suffixes():
    assert words("SEARS HOLDINGS CORP") & words("Sears") and not words("Acme Corp") & words("Other Corp")
