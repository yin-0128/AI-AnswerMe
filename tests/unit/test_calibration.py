"""Blind human-score calibration: sampling and agreement (no private data)."""

from __future__ import annotations

import pytest

from ai_answerme.evaluation.calibration import CalibrationError, agreement, stratified_sample


def items(codes: dict[str, int]) -> list[dict]:
    out = []
    for code, n in codes.items():
        out += [{"key": f"{code}{i:02d}", "code": code} for i in range(n)]
    return out


def test_sample_takes_the_quota_per_code_and_is_repeatable():
    pool = items({"C": 20, "P": 10, "W": 10, "X": 5})
    first = stratified_sample(pool, {"C": 3, "P": 2, "W": 2, "X": 1}, seed=7)
    assert len(first) == 8
    assert sorted(i["code"] for i in first) == ["C"] * 3 + ["P"] * 2 + ["W"] * 2 + ["X"]
    assert first == stratified_sample(list(reversed(pool)), {"C": 3, "P": 2, "W": 2, "X": 1}, 7)
    assert first != stratified_sample(pool, {"C": 3, "P": 2, "W": 2, "X": 1}, seed=8)


def test_sample_order_is_shuffled_not_grouped_by_code():
    pool = items({"C": 20, "W": 20})
    codes = [i["code"] for i in stratified_sample(pool, {"C": 10, "W": 10}, seed=1)]
    assert codes != sorted(codes) and codes != sorted(codes, reverse=True)


def test_sample_refuses_a_quota_larger_than_the_pool():
    with pytest.raises(CalibrationError, match="only 1"):
        stratified_sample(items({"X": 1}), {"X": 2}, seed=1)


def test_agreement_exact_kappa_and_confusion():
    pairs = [("C", "C"), ("C", "C"), ("P", "P"), ("W", "X"), ("X", "X"), ("C", "P")]
    result = agreement(pairs)  # (reference = human, other = Claude)
    assert result["n"] == 6
    assert result["exact"] == pytest.approx(4 / 6)
    # W and X both earn nothing, so they agree on the score value
    assert result["same_value"] == pytest.approx(5 / 6)
    assert result["confusion"]["C"]["P"] == 1
    assert result["confusion"]["W"]["X"] == 1
    assert 0 < result["kappa"] < result["exact"]


def test_agreement_perfect_and_validation():
    assert agreement([("C", "C"), ("W", "W")])["kappa"] == pytest.approx(1.0)
    assert agreement([("C", "C"), ("C", "C")])["kappa"] is None  # one class only: undefined
    with pytest.raises(CalibrationError, match="unknown code"):
        agreement([("C", "Q")])
    with pytest.raises(CalibrationError, match="no pairs"):
        agreement([])
