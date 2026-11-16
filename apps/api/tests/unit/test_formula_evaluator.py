"""Unit tests for the Safe Formula AST Evaluator Engine (Level L3.5).

Verifies:
1. Whitelisted mathematical operations and operator precedence.
2. Both `**` and `^` exponentiation operators.
3. Variable extraction and Decimal precision (zero binary float drift: 0.1 + 0.2 == 0.3).
4. Safe built-in functions (sqrt, abs, round, min, max, ceil, floor, exp, ln, log10, trig).
5. Mathematical constants (pi, e).
6. Conditional ternary logic (x if cond else y).
7. Division by zero and domain error handling.
8. Missing variable detection with informative exceptions.
9. Complete immunity to malicious injection attacks (__import__, eval, exec, lambdas, attributes, subscripts).
"""

from decimal import Decimal

import pytest

from app.modules.formulas.evaluator import SafeFormulaEvaluator, evaluate_formula
from app.modules.formulas.exceptions import (
    FormulaEvaluationError,
    FormulaMissingVariableError,
    FormulaSecurityError,
    FormulaSyntaxError,
)
from app.modules.formulas.parser import extract_variables, serialize_ast, validate_and_parse_ast

# ------------------------------------------------------------------------------
# 1. Basic Arithmetic & Precedence
# ------------------------------------------------------------------------------


def test_basic_arithmetic_operations():
    """Validates standard arithmetic operations with Decimal precision."""
    assert evaluate_formula("10 + 20", {}) == Decimal("30")
    assert evaluate_formula("50 - 15.5", {}) == Decimal("34.5")
    assert evaluate_formula("4 * 2.5", {}) == Decimal("10.0")
    assert evaluate_formula("100 / 4", {}) == Decimal("25")
    assert evaluate_formula("17 // 5", {}) == Decimal("3")
    assert evaluate_formula("17 % 5", {}) == Decimal("2")


def test_operator_precedence_and_grouping():
    """Validates BODMAS / operator precedence and parentheses overrides."""
    assert evaluate_formula("2 + 3 * 4", {}) == Decimal("14")
    assert evaluate_formula("(2 + 3) * 4", {}) == Decimal("20")
    assert evaluate_formula("100 - 20 / 4 + 5", {}) == Decimal("100")


def test_power_syntax_variants():
    """Validates that both Python '**' and engineering '^' power syntaxes work identically."""
    assert evaluate_formula("2 ** 3", {}) == Decimal("8")
    assert evaluate_formula("2 ^ 3", {}) == Decimal("8")
    assert evaluate_formula("5 ^ 2 + 10", {}) == Decimal("35")


def test_decimal_precision_no_float_drift():
    """Ensures exact decimal math without standard IEEE 754 binary floating-point drift."""
    # In float: 0.1 + 0.2 == 0.30000000000000004
    result = evaluate_formula("0.1 + 0.2", {})
    assert result == Decimal("0.3")


# ------------------------------------------------------------------------------
# 2. Variable Substitution & Real Lab Formulas
# ------------------------------------------------------------------------------


def test_concrete_compressive_strength_formula():
    """Tests IS 516 Compressive Strength: f_ck = (load_kn * 1000) / (width_mm * length_mm)."""
    expr = "(load_kn * 1000) / (width_mm * length_mm)"
    inputs = {
        "load_kn": 450,
        "width_mm": 150,
        "length_mm": 150,
    }
    # 450000 / 22500 = 20.0 MPa
    res = evaluate_formula(expr, inputs, rounding_places=2)
    assert res == Decimal("20.00")


def test_soil_dry_density_formula():
    """Tests Soil Dry Density: gamma_d = gamma_wet / (1 + (moisture_pct / 100))."""
    expr = "gamma_wet / (1 + (moisture_pct / 100))"
    inputs = {
        "gamma_wet": "1.95",
        "moisture_pct": "12.5",
    }
    # 1.95 / (1 + 0.125) = 1.95 / 1.125 = 1.733333333...
    res = evaluate_formula(expr, inputs, rounding_places=3)
    assert res == Decimal("1.733")


def test_variables_passed_as_strings_and_decimals():
    """Inputs can be passed as strings, floats, ints, or Decimals."""
    expr = "a + b + c + d"
    inputs = {
        "a": 10,
        "b": 2.5,
        "c": "7.5",
        "d": Decimal("5.0"),
    }
    assert evaluate_formula(expr, inputs) == Decimal("25.0")


# ------------------------------------------------------------------------------
# 3. Built-in Safe Functions & Constants
# ------------------------------------------------------------------------------


def test_safe_math_functions():
    """Validates whitelisted mathematical helper functions."""
    # sqrt
    assert evaluate_formula("sqrt(16)", {}) == Decimal("4")
    assert evaluate_formula("sqrt(a^2 + b^2)", {"a": 3, "b": 4}) == Decimal("5")

    # abs
    assert evaluate_formula("abs(-42.75)", {}) == Decimal("42.75")

    # round
    assert evaluate_formula("round(22.226, 2)", {}) == Decimal("22.23")
    assert evaluate_formula("round(22.224, 2)", {}) == Decimal("22.22")

    # min / max
    assert evaluate_formula("min(10, 5, 20)", {}) == Decimal("5")
    assert evaluate_formula("max(10, 5, 20)", {}) == Decimal("20")

    # ceil / floor
    assert evaluate_formula("ceil(4.2)", {}) == Decimal("5")
    assert evaluate_formula("floor(4.8)", {}) == Decimal("4")

    # exp, ln, log10
    assert evaluate_formula("round(ln(e), 4)", {}) == Decimal("1.0000")
    assert evaluate_formula("log10(100)", {}) == Decimal("2")


def test_mathematical_constants():
    """Tests usage of 'pi' and 'e' constants."""
    # Cylinder volume / cross section: pi * (d / 2)^2
    expr = "pi * (d / 2)^2"
    res = evaluate_formula(expr, {"d": 100}, rounding_places=2)
    # 3.14159265... * 2500 = 7853.98
    assert res == Decimal("7853.98")


def test_conditional_ternary_expressions():
    """Validates conditional expressions: x if condition else y."""
    expr = "load / area if area > 0 else 0"
    assert evaluate_formula(expr, {"load": 100, "area": 10}) == Decimal("10")
    assert evaluate_formula(expr, {"load": 100, "area": 0}) == Decimal("0")


def test_comparisons_and_boolean_logic():
    """Validates comparison operators and boolean AND/OR/NOT logic."""
    assert evaluate_formula("10 > 5 and 20 >= 20", {}) == Decimal("1")
    assert evaluate_formula("10 < 5 or 20 == 20", {}) == Decimal("1")
    assert evaluate_formula("not (10 == 5)", {}) == Decimal("1")
    assert evaluate_formula("10 != 10", {}) == Decimal("0")


def test_trigonometric_functions():
    """Validates trigonometric functions: sin, cos, tan, radians, degrees."""
    assert evaluate_formula("sin(radians(90))", {}, rounding_places=4) == Decimal("1.0000")
    assert evaluate_formula("cos(0)", {}, rounding_places=4) == Decimal("1.0000")
    assert evaluate_formula("tan(radians(45))", {}, rounding_places=4) == Decimal("1.0000")
    assert evaluate_formula("degrees(atan(1))", {}, rounding_places=2) == Decimal("45.00")


def test_unary_operators():
    """Validates unary positive and negative operators."""
    assert evaluate_formula("-(-10)", {}) == Decimal("10")
    assert evaluate_formula("-(a + b)", {"a": 5, "b": 7}) == Decimal("-12")
    assert evaluate_formula("+42", {}) == Decimal("42")


# ------------------------------------------------------------------------------
# 4. AST Parser, Variable Extraction & Serialization
# ------------------------------------------------------------------------------


def test_variable_extraction():
    """Extracts all variable identifiers and filters out functions and constants."""
    expr = "sqrt(load_kn * 1000) / (width * height) + pi - abs(offset)"
    vars_found = extract_variables(expr)
    assert vars_found == ["height", "load_kn", "offset", "width"]


def test_ast_serialization():
    """Serializes parsed AST to JSON-friendly dictionary."""
    tree = validate_and_parse_ast("a + b * 2")
    serialized = serialize_ast(tree)
    assert serialized["node_type"] == "Expression"
    assert serialized["body"]["node_type"] == "BinOp"
    assert serialized["body"]["op"] == "Add"


# ------------------------------------------------------------------------------
# 5. Error Handling & Guardrails
# ------------------------------------------------------------------------------


def test_division_by_zero_error():
    """Division by zero raises explicit FormulaEvaluationError."""
    with pytest.raises(FormulaEvaluationError, match="Division by zero"):
        evaluate_formula("100 / 0", {})

    with pytest.raises(FormulaEvaluationError, match="Division by zero"):
        evaluate_formula("load / area", {"load": 100, "area": 0})


def test_missing_variables_error():
    """Missing variables trigger FormulaMissingVariableError with variable names list."""
    evaluator = SafeFormulaEvaluator("a + b + c")
    with pytest.raises(FormulaMissingVariableError) as exc_info:
        evaluator.evaluate({"a": 1})

    assert sorted(exc_info.value.missing_variables) == ["b", "c"]
    assert "Missing required formula variables: b, c" in str(exc_info.value)


def test_invalid_domain_errors():
    """Domain errors (sqrt of negative, log of zero) raise FormulaEvaluationError."""
    with pytest.raises(FormulaEvaluationError, match="Cannot calculate square root of negative"):
        evaluate_formula("sqrt(-1)", {})

    with pytest.raises(FormulaEvaluationError, match="Cannot calculate natural logarithm"):
        evaluate_formula("ln(0)", {})

    with pytest.raises(FormulaEvaluationError, match="outside domain"):
        evaluate_formula("asin(2)", {})


def test_syntax_errors():
    """Malformed syntax raises FormulaSyntaxError."""
    with pytest.raises(FormulaSyntaxError):
        evaluate_formula("", {})

    with pytest.raises(FormulaSyntaxError):
        evaluate_formula("10 + * 5", {})

    with pytest.raises(FormulaSyntaxError):
        evaluate_formula("(10 + 5", {})


def test_exponent_overflow():
    """Exponents exceeding MAX_EXPONENT trigger safety error."""
    with pytest.raises(FormulaEvaluationError, match="exceeds safety limit"):
        evaluate_formula("2 ** 1001", {})


def test_invalid_input_types():
    """Variables with unsupported types or None trigger FormulaEvaluationError."""
    with pytest.raises(FormulaEvaluationError, match="cannot be None"):
        evaluate_formula("a + 1", {"a": None})

    with pytest.raises(FormulaEvaluationError, match="Unsupported data type"):
        evaluate_formula("a + 1", {"a": [1, 2, 3]})


def test_expression_length_limit():
    """Expressions exceeding length limit trigger FormulaSyntaxError."""
    oversized = "1 + " * 700 + "1"
    with pytest.raises(FormulaSyntaxError, match="exceeds maximum allowed length"):
        validate_and_parse_ast(oversized)


# ------------------------------------------------------------------------------
# 6. Security & Malicious Injection Mitigation
# ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "malicious_expr",
    [
        "__import__('os').system('ls')",
        "__import__('sys').exit(0)",
        "open('/etc/passwd').read()",
        "eval('2 + 2')",
        "exec('a = 5')",
        "(lambda x: x + 1)(5)",
        "[x for x in (1, 2, 3)]",
        "{'a': 1}['a']",
        "obj.__class__.__mro__",
        "a.b.c",
        "arr[0]",
        "globals()",
        "locals()",
        "getattr(obj, 'test')",
        "1; import os; os.system('echo hacked')",
    ],
)
def test_malicious_injections_are_strictly_rejected(malicious_expr: str):
    """Verifies that all arbitrary code execution, import, attribute, and script injection payloads are blocked."""
    with pytest.raises((FormulaSecurityError, FormulaSyntaxError)):
        validate_and_parse_ast(malicious_expr)
