import pytest

from ai_answerme.evaluation.numeric_check import check, numbers


def test_numbers_drop_thousands_separators_and_keep_dotted_values_whole():
    assert numbers("NPV RM 11,142.17; gateway 155.1.152.254 /24 and 3.05 years") == [
        "11142.17",
        "155.1.152.254",
        "24",
        "3.05",
    ]


def test_rounding_difference_within_tolerance_counts():
    result = check(["Overall NPV = RM 11,142.17"], "NPV = 11,143.12")
    assert result.found == ["11142.17"] and result.coverage == 1.0


@pytest.mark.parametrize(
    "answer, coverage",
    [
        ("Header = 20 + 4 = 24, payload = 4000 - 24 = 3976 bytes", 1.0),
        ("Payload = 4000 - 20 = 3980 bytes", pytest.approx(1 / 4)),  # only 20; options missed
    ],
)
def test_coverage_of_key_numbers(answer, coverage):
    # key numbers: 20, 4, 24, 3976 (4000 appears only in the answer)
    result = check(["Header = 20 + 4 = 24 bytes", "Payload = 3976 bytes"], answer)
    assert result.coverage == coverage


def test_ip_addresses_must_match_exactly():
    result = check(["Area 1: 155.1.154.0/26"], "Area 1: 155.1.154.1/26")
    assert result.missing == ["155.1.154.0"]


def test_no_numbers_means_no_coverage():
    assert check(["Multiprogramming system"], "Uniprogramming").coverage is None
