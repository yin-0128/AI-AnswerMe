import pytest

from ai_answerme.generation.calculator import CalculatorError, calculate


@pytest.mark.parametrize(
    "expression, result",
    [
        ("4000 - (20 + 4)", "3976"),
        ("5000 / 1.15**1", "4347.826087"),  # 10 significant digits
        ("2**34 // 2**12", "4194304"),
        ("ceil(3976 / 1472)", "3"),
        ("log2(4096)", "12"),
        ("int('011001', 2)", "25"),
        ("int('0B2A', 16) & 0xFF", "42"),
        ("0x00 ^ 0x02", "2"),  # EUI-64: flip the U/L bit
        ("hex(0xCCAE1000 & ~(2**22 - 1))", "0xcc800000"),  # /106: clear 22 host bits
        ("bin(5)", "0b101"),
        ("round(11142.1749, 2)", "11142.17"),
        ("max(3, 7) - min(2, 9) + abs(-1)", "6"),
        ("612 + 745", "1357"),
        ("-10000 + 1739.13 + 3402.65", "-4858.22"),
        ("0.1 + 0.2", "0.3"),
    ],
)
def test_arithmetic_bits_and_conversions(expression, result):
    assert calculate(expression) == result


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('dir')",  # names
        "().__class__",  # attributes
        "open('x')",  # calls outside the whitelist
        "[x for x in range(3)]",  # comprehensions
        "lambda: 1",
        "9**9**9",  # huge power
        "2**100000",
        "1 << 100000",
        "1 / 0",
        "'a' + 'b'",  # strings only as int() arguments
        "int('zz', 2)",
        "",
        "1 +",
        "-" * 60 + "1",  # nesting (redundant brackets alone add no depth)
        "1+" * 200 + "1",  # length
        "x = 1",
    ],
)
def test_anything_else_is_refused(expression):
    with pytest.raises(CalculatorError):
        calculate(expression)
