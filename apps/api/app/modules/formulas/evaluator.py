"""Safe AST Mathematical Formula Evaluator using Arbitrary-Precision Decimal Arithmetic.

Guarantees:
- Zero execution of arbitrary python code (zero `eval`, `exec`, or dynamic bytecode).
- Pure AST traversal evaluating only whitelisted mathematical operations.
- Full arbitrary-precision `Decimal` calculation to avoid floating-point drift.
- Comprehensive protection against division by zero, domain errors, and missing variables.
"""

import ast
import decimal
import math
from collections.abc import Callable
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app.modules.formulas.exceptions import (
    FormulaEvaluationError,
    FormulaMissingVariableError,
)
from app.modules.formulas.parser import (
    extract_variables,
    validate_and_parse_ast,
)

# Standard mathematical constants in Decimal representation
CONSTANTS: dict[str, Decimal] = {
    "pi": Decimal("3.1415926535897932384626433832795028841971"),
    "e": Decimal("2.7182818284590452353602874713526624977572"),
}

MAX_EXPONENT = 1000


def _safe_sqrt(x: Decimal) -> Decimal:
    if x < 0:
        raise FormulaEvaluationError(f"Cannot calculate square root of negative value {x}.")
    return x.sqrt()


def _safe_abs(x: Decimal) -> Decimal:
    return abs(x)


def _safe_round(x: Decimal, n: Decimal | int = 0) -> Decimal:
    try:
        places = int(n)
    except (ValueError, TypeError) as exc:
        raise FormulaEvaluationError(f"Invalid rounding places '{n}' in round().") from exc

    if places < 0 or places > 20:
        raise FormulaEvaluationError("Rounding places must be between 0 and 20.")

    if places == 0:
        return x.to_integral_value(rounding=ROUND_HALF_UP)
    exp = Decimal(10) ** -places
    return x.quantize(exp, rounding=ROUND_HALF_UP)


def _safe_ceil(x: Decimal) -> Decimal:
    return x.to_integral_exact(rounding=ROUND_CEILING)


def _safe_floor(x: Decimal) -> Decimal:
    return x.to_integral_exact(rounding=ROUND_FLOOR)


def _safe_exp(x: Decimal) -> Decimal:
    if x > 500:
        raise FormulaEvaluationError("Exponent overflow in exp() function.")
    return x.exp()


def _safe_log(x: Decimal) -> Decimal:
    if x <= 0:
        raise FormulaEvaluationError(
            f"Cannot calculate natural logarithm of non-positive value {x}."
        )
    return x.ln()


def _safe_log10(x: Decimal) -> Decimal:
    if x <= 0:
        raise FormulaEvaluationError(
            f"Cannot calculate base-10 logarithm of non-positive value {x}."
        )
    return x.log10()


def _safe_sin(x: Decimal) -> Decimal:
    return Decimal(str(round(math.sin(float(x)), 14)))


def _safe_cos(x: Decimal) -> Decimal:
    return Decimal(str(round(math.cos(float(x)), 14)))


def _safe_tan(x: Decimal) -> Decimal:
    try:
        return Decimal(str(round(math.tan(float(x)), 14)))
    except (ValueError, OverflowError) as exc:
        raise FormulaEvaluationError(f"Error computing tan({x}): {exc}") from exc


def _safe_asin(x: Decimal) -> Decimal:
    if x < -1 or x > 1:
        raise FormulaEvaluationError(f"asin argument {x} outside domain [-1, 1].")
    return Decimal(str(round(math.asin(float(x)), 14)))


def _safe_acos(x: Decimal) -> Decimal:
    if x < -1 or x > 1:
        raise FormulaEvaluationError(f"acos argument {x} outside domain [-1, 1].")
    return Decimal(str(round(math.acos(float(x)), 14)))


def _safe_atan(x: Decimal) -> Decimal:
    return Decimal(str(round(math.atan(float(x)), 14)))


def _safe_degrees(x: Decimal) -> Decimal:
    return Decimal(str(round(math.degrees(float(x)), 14)))


def _safe_radians(x: Decimal) -> Decimal:
    return Decimal(str(round(math.radians(float(x)), 14)))


SAFE_FUNCTIONS: dict[str, Callable[..., Decimal]] = {
    "sqrt": _safe_sqrt,
    "abs": _safe_abs,
    "round": _safe_round,
    "min": min,
    "max": max,
    "ceil": _safe_ceil,
    "floor": _safe_floor,
    "exp": _safe_exp,
    "log": _safe_log,
    "ln": _safe_log,
    "log10": _safe_log10,
    "sin": _safe_sin,
    "cos": _safe_cos,
    "tan": _safe_tan,
    "asin": _safe_asin,
    "acos": _safe_acos,
    "atan": _safe_atan,
    "degrees": _safe_degrees,
    "radians": _safe_radians,
}


class SafeFormulaEvaluator:
    """Safe mathematical evaluator compiling formulas to AST and computing via Decimal arithmetic."""

    def __init__(self, expression: str, precision: int = 34) -> None:
        self.raw_expression = expression
        self.tree = validate_and_parse_ast(expression)
        self.required_variables = extract_variables(self.tree)
        self.precision = precision

    def _convert_value(self, val: Any, var_name: str) -> Decimal:
        """Converts user input value to Decimal."""
        if val is None:
            raise FormulaEvaluationError(f"Variable '{var_name}' value cannot be None.")
        if isinstance(val, bool):
            return Decimal(1) if val else Decimal(0)
        if isinstance(val, Decimal):
            return val
        if isinstance(val, int | float | str):
            try:
                return Decimal(str(val).strip())
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise FormulaEvaluationError(
                    f"Invalid numeric value '{val}' for variable '{var_name}'."
                ) from exc
        raise FormulaEvaluationError(
            f"Unsupported data type '{type(val).__name__}' for variable '{var_name}'."
        )

    def _eval_node(self, node: ast.AST, context: dict[str, Decimal]) -> Decimal:
        """Recursively evaluates an AST node."""
        if isinstance(node, ast.Expression):
            return self._eval_node(node.body, context)

        # 1. Constant Literals
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                return Decimal(1) if node.value else Decimal(0)
            return Decimal(str(node.value))

        # 2. Variable or Constant Name
        if isinstance(node, ast.Name):
            var_name = node.id
            if var_name in CONSTANTS:
                return CONSTANTS[var_name]
            if var_name in context:
                return context[var_name]
            raise FormulaEvaluationError(f"Undefined identifier '{var_name}' during evaluation.")

        # 3. Binary Operations
        if isinstance(node, ast.BinOp):
            left = self._eval_node(node.left, context)
            right = self._eval_node(node.right, context)

            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                if right == Decimal(0):
                    raise FormulaEvaluationError("Division by zero in formula expression.")
                try:
                    return left / right
                except decimal.DivisionByZero as exc:
                    raise FormulaEvaluationError("Division by zero in formula expression.") from exc
            if isinstance(node.op, ast.FloorDiv):
                if right == Decimal(0):
                    raise FormulaEvaluationError("Division by zero in floor division (//).")
                return left // right
            if isinstance(node.op, ast.Mod):
                if right == Decimal(0):
                    raise FormulaEvaluationError("Modulo by zero (%).")
                return left % right
            if isinstance(node.op, ast.Pow):
                if abs(right) > MAX_EXPONENT:
                    raise FormulaEvaluationError(
                        f"Exponent {right} exceeds safety limit of {MAX_EXPONENT}."
                    )
                if left == Decimal(0) and right < Decimal(0):
                    raise FormulaEvaluationError("Division by zero: 0 raised to negative power.")
                try:
                    return left**right
                except (InvalidOperation, decimal.Overflow) as exc:
                    raise FormulaEvaluationError(
                        f"Error computing power ({left} ** {right}): {exc}"
                    ) from exc

        # 4. Unary Operations
        if isinstance(node, ast.UnaryOp):
            operand = self._eval_node(node.operand, context)
            if isinstance(node.op, ast.UAdd):
                return +operand
            if isinstance(node.op, ast.USub):
                return -operand
            if isinstance(node.op, ast.Not):
                return Decimal(0) if operand != Decimal(0) else Decimal(1)

        # 5. Comparisons
        if isinstance(node, ast.Compare):
            left = self._eval_node(node.left, context)
            for op, comparator in zip(node.ops, node.comparators, strict=True):
                right = self._eval_node(comparator, context)
                if isinstance(op, ast.Eq) and not (left == right):
                    return Decimal(0)
                if isinstance(op, ast.NotEq) and not (left != right):
                    return Decimal(0)
                if isinstance(op, ast.Lt) and not (left < right):
                    return Decimal(0)
                if isinstance(op, ast.LtE) and not (left <= right):
                    return Decimal(0)
                if isinstance(op, ast.Gt) and not (left > right):
                    return Decimal(0)
                if isinstance(op, ast.GtE) and not (left >= right):
                    return Decimal(0)
                left = right
            return Decimal(1)

        # 6. Boolean Logic
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                last_val = Decimal(1)
                for val_node in node.values:
                    last_val = self._eval_node(val_node, context)
                    if last_val == Decimal(0):
                        return Decimal(0)
                return last_val
            if isinstance(node.op, ast.Or):
                last_val = Decimal(0)
                for val_node in node.values:
                    last_val = self._eval_node(val_node, context)
                    if last_val != Decimal(0):
                        return last_val
                return last_val

        # 7. Conditional Ternary Expression (x if condition else y)
        if isinstance(node, ast.IfExp):
            condition = self._eval_node(node.test, context)
            if condition != Decimal(0):
                return self._eval_node(node.body, context)
            return self._eval_node(node.orelse, context)

        # 8. Function Calls
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise FormulaEvaluationError("Invalid function invocation target.")
            func_name = node.func.id
            fn = SAFE_FUNCTIONS.get(func_name)
            if not fn:
                raise FormulaEvaluationError(f"Unsupported function '{func_name}'.")

            args = [self._eval_node(arg, context) for arg in node.args]
            try:
                return fn(*args)
            except FormulaEvaluationError:
                raise
            except TypeError as exc:
                raise FormulaEvaluationError(
                    f"Invalid argument count or types for function '{func_name}': {exc}"
                ) from exc
            except Exception as exc:
                raise FormulaEvaluationError(
                    f"Error executing function '{func_name}': {exc}"
                ) from exc

        raise FormulaEvaluationError(f"Unhandled AST node type '{type(node).__name__}'.")

    def evaluate(
        self,
        inputs: dict[str, Any],
        rounding_places: int | None = None,
    ) -> Decimal:
        """Evaluates the compiled formula with provided input variables.

        Args:
            inputs: Dictionary mapping variable names to numbers, strings, or Decimals.
            rounding_places: Optional precision to round the final result.

        Returns:
            Decimal result of the evaluation.

        Raises:
            FormulaMissingVariableError: If required variables are missing from inputs.
            FormulaEvaluationError: If a calculation error occurs (division by zero, domain error).
        """
        # Validate that all required variables are supplied
        missing = [v for v in self.required_variables if v not in inputs]
        if missing:
            raise FormulaMissingVariableError(missing)

        # Convert inputs to Decimals
        context: dict[str, Decimal] = {
            k: self._convert_value(inputs[k], k) for k in self.required_variables
        }

        # Set decimal calculation precision context
        decimal.getcontext().prec = self.precision

        try:
            result = self._eval_node(self.tree, context)
        except FormulaEvaluationError:
            raise
        except Exception as exc:
            raise FormulaEvaluationError(f"Unexpected error during calculation: {exc}") from exc

        if rounding_places is not None:
            if rounding_places < 0 or rounding_places > 20:
                raise FormulaEvaluationError("Rounding places must be between 0 and 20.")
            if rounding_places == 0:
                result = result.to_integral_value(rounding=ROUND_HALF_UP)
            else:
                exp = Decimal(10) ** -rounding_places
                result = result.quantize(exp, rounding=ROUND_HALF_UP)

        return result


def evaluate_formula(
    expression: str,
    inputs: dict[str, Any],
    rounding_places: int | None = None,
    precision: int = 34,
) -> Decimal:
    """Convenience helper to parse, validate, and evaluate an expression in one call."""
    evaluator = SafeFormulaEvaluator(expression, precision=precision)
    return evaluator.evaluate(inputs, rounding_places=rounding_places)
