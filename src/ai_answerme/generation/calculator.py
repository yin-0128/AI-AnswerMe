"""Safe calculator for the answer model (calculation-aid-design.md, option A).

Evaluates one arithmetic expression by walking its ``ast``: numbers, + - * / // % **,
bit operations (<< >> & | ^ ~), parentheses and a few functions. There is no ``eval`` or
``exec``, and no names, attributes, other calls or containers, so a model-written expression
cannot run code. Size limits stop very large powers, shifts and inputs.
"""

from __future__ import annotations

import ast
import math
import operator

MAX_LENGTH = 300  # characters
MAX_DEPTH = 40  # nesting of the expression tree
MAX_BITS = 512  # largest integer result
MAX_EXPONENT = 512
MAX_SHIFT = 512
SIGNIFICANT_DIGITS = 10


class CalculatorError(ValueError):
    pass


_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.LShift: operator.lshift,
    ast.RShift: operator.rshift,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
    ast.BitXor: operator.xor,
}
_UNARY = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Invert: operator.invert}


def _int_from_text(text, base=10):
    if not isinstance(text, str) or not isinstance(base, int):
        raise CalculatorError("int() takes a digit string and an integer base")
    try:
        return int(text, base)
    except ValueError as exc:
        raise CalculatorError(f"int(): {exc}") from exc


_FUNCTIONS = {
    "ceil": math.ceil,
    "floor": math.floor,
    "log2": math.log2,
    "sqrt": math.sqrt,
    "round": round,
    "abs": abs,
    "min": min,
    "max": max,
    "bin": bin,
    "hex": hex,
    "int": _int_from_text,
}


def _check_size(value):
    if isinstance(value, int) and value.bit_length() > MAX_BITS:
        raise CalculatorError("result too large")
    if isinstance(value, float) and not math.isfinite(value):
        raise CalculatorError("result is not finite")
    return value


def _eval(node, depth: int, in_int_call: bool = False):
    if depth > MAX_DEPTH:
        raise CalculatorError("expression nested too deeply")
    if isinstance(node, ast.Expression):
        return _eval(node.body, depth + 1)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            raise CalculatorError("booleans are not allowed")
        if isinstance(node.value, int | float):
            return node.value
        if isinstance(node.value, str) and in_int_call:
            return node.value
        raise CalculatorError("only numbers are allowed (strings only inside int())")
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left = _eval(node.left, depth + 1)
        right = _eval(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
            raise CalculatorError("exponent too large")
        if isinstance(node.op, ast.LShift | ast.RShift) and abs(right) > MAX_SHIFT:
            raise CalculatorError("shift too large")
        try:
            return _check_size(_BINARY[type(node.op)](left, right))
        except (ZeroDivisionError, OverflowError, TypeError, ValueError) as exc:
            raise CalculatorError(str(exc) or type(exc).__name__) from exc
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        try:
            return _UNARY[type(node.op)](_eval(node.operand, depth + 1))
        except TypeError as exc:
            raise CalculatorError(str(exc)) from exc
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and not node.keywords
    ):
        name = node.func.id
        args = [_eval(a, depth + 1, in_int_call=name == "int") for a in node.args]
        try:
            return _check_size(_FUNCTIONS[name](*args))
        except (TypeError, ValueError, OverflowError) as exc:
            raise CalculatorError(f"{name}(): {exc}") from exc
    raise CalculatorError(f"not allowed: {type(node).__name__}")


def _format(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return f"{value:.{SIGNIFICANT_DIGITS}g}"
    return str(value)


def calculate(expression: str) -> str:
    """Evaluate ``expression``; the result as text. Raises CalculatorError when refused."""
    if not isinstance(expression, str) or not expression.strip():
        raise CalculatorError("empty expression")
    if len(expression) > MAX_LENGTH:
        raise CalculatorError(f"expression longer than {MAX_LENGTH} characters")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise CalculatorError(f"syntax error: {exc.msg}") from exc
    return _format(_eval(tree, 0))


TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "calculate",
        "description": (
            "Evaluate one arithmetic expression exactly. Supports + - * / // % **, "
            "parentheses, bit operations << >> & | ^ ~, hex (0x..) and binary (0b..) numbers, "
            "and ceil, floor, log2, sqrt, round, abs, min, max, bin, hex, int(text, base). "
            "Example: round(5000 / 1.15**2, 2)"
        ),
        "parameters": {
            "type": "object",
            "properties": {"expression": {"type": "string", "description": "The expression"}},
            "required": ["expression"],
        },
    },
}
