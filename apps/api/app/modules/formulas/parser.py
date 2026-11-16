"""Safe Mathematical Formula AST Parser and Security Validator."""

import ast
import re
from typing import Any

from app.modules.formulas.exceptions import (
    FormulaSecurityError,
    FormulaSyntaxError,
)

MAX_EXPRESSION_LENGTH = 2000

# Whitelisted mathematical function names
ALLOWED_FUNCTIONS: frozenset[str] = frozenset(
    {
        "sqrt",
        "abs",
        "round",
        "min",
        "max",
        "ceil",
        "floor",
        "exp",
        "log",
        "ln",
        "log10",
        "sin",
        "cos",
        "tan",
        "asin",
        "acos",
        "atan",
        "degrees",
        "radians",
    }
)

# Mathematical constants recognized by the engine
BUILTIN_CONSTANTS: frozenset[str] = frozenset({"pi", "e"})

# Whitelisted AST node types for mathematical algebraic expressions
ALLOWED_NODE_TYPES: frozenset[type[ast.AST]] = frozenset(
    {
        ast.Expression,
        # Binary Operations
        ast.BinOp,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Div,
        ast.FloorDiv,
        ast.Mod,
        ast.Pow,
        # Unary Operations
        ast.UnaryOp,
        ast.UAdd,
        ast.USub,
        ast.Not,
        # Comparisons
        ast.Compare,
        ast.Eq,
        ast.NotEq,
        ast.Lt,
        ast.LtE,
        ast.Gt,
        ast.GtE,
        # Boolean Logic
        ast.BoolOp,
        ast.And,
        ast.Or,
        # Conditionals
        ast.IfExp,
        # Literals & Identifiers
        ast.Constant,
        ast.Name,
        ast.Load,
        # Function Calls
        ast.Call,
    }
)

VARIABLE_NAME_REGEX = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]*$")


def validate_and_parse_ast(expression: str) -> ast.Expression:
    """Parses a formula string into a validated, security-checked Python AST Expression.

    Raises:
        FormulaSyntaxError: If the expression has invalid syntax or is empty.
        FormulaSecurityError: If forbidden AST nodes, functions, or injection attempts are present.
    """
    if not expression or not isinstance(expression, str):
        raise FormulaSyntaxError("Formula expression cannot be empty or non-string.")

    clean_expr = expression.strip()
    if not clean_expr:
        raise FormulaSyntaxError("Formula expression cannot be empty.")

    if len(clean_expr) > MAX_EXPRESSION_LENGTH:
        raise FormulaSyntaxError(
            f"Formula expression exceeds maximum allowed length of {MAX_EXPRESSION_LENGTH} characters."
        )

    # Normalize engineering power syntax '^' to Python exponentiation '**'
    normalized_expr = clean_expr.replace("^", "**")

    try:
        tree = ast.parse(normalized_expr, mode="eval")
    except SyntaxError as exc:
        raise FormulaSyntaxError(
            f"Syntax error in formula: {exc.msg} at line {exc.lineno}, offset {exc.offset}"
        ) from exc

    # Security traversal: validate every AST node
    function_nodes: set[ast.Name] = set()

    for node in ast.walk(tree):
        # 1. Reject any unwhitelisted node type
        if type(node) not in ALLOWED_NODE_TYPES:
            raise FormulaSecurityError(
                f"Forbidden construct '{type(node).__name__}' detected in formula expression."
            )

        # 2. Inspect Constant nodes (strictly numbers and booleans, no arbitrary strings)
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, int | float | bool):
                raise FormulaSecurityError(
                    f"Forbidden constant type '{type(node.value).__name__}' in formula. Only numbers and booleans are permitted."
                )

        # 3. Inspect Call nodes
        elif isinstance(node, ast.Call):
            # Target callable must be a simple Name node (no method calls or attribute lookups like obj.func())
            if not isinstance(node.func, ast.Name):
                raise FormulaSecurityError(
                    "Method invocations and complex callables are strictly forbidden."
                )

            func_name = node.func.id
            if func_name not in ALLOWED_FUNCTIONS:
                raise FormulaSecurityError(
                    f"Forbidden function call '{func_name}'. Only whitelisted mathematical functions are permitted."
                )

            # Keyword arguments are prohibited (e.g. sqrt(x, key=val))
            if node.keywords:
                raise FormulaSecurityError("Keyword arguments in function calls are prohibited.")

            function_nodes.add(node.func)

        # 4. Inspect Name nodes (identifiers)
        elif isinstance(node, ast.Name):
            name_id = node.id
            if name_id.startswith("_"):
                raise FormulaSecurityError(
                    f"Forbidden identifier '{name_id}'. Identifiers starting with '_' are prohibited."
                )
            if not VARIABLE_NAME_REGEX.match(name_id):
                raise FormulaSecurityError(
                    f"Invalid variable identifier naming format '{name_id}'."
                )

    return tree


def extract_variables(tree_or_expression: ast.Expression | str) -> list[str]:
    """Extracts all unique required input variable names from an expression or parsed AST."""
    if isinstance(tree_or_expression, str):
        tree = validate_and_parse_ast(tree_or_expression)
    else:
        tree = tree_or_expression

    function_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            function_names.add(node.func.id)

    variables: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            var_name = node.id
            # Do not treat functions or builtin math constants (pi, e) as required input variables
            if (
                var_name not in function_names
                and var_name not in BUILTIN_CONSTANTS
                and var_name not in ALLOWED_FUNCTIONS
            ):
                variables.add(var_name)

    return sorted(variables)


def serialize_ast(node: ast.AST) -> dict[str, Any]:
    """Serializes an AST tree into a JSON-compatible dictionary for immutable database persistence."""
    node_type = type(node).__name__
    result: dict[str, Any] = {"node_type": node_type}

    if isinstance(node, ast.Expression):
        result["body"] = serialize_ast(node.body)

    elif isinstance(node, ast.BinOp):
        result["op"] = type(node.op).__name__
        result["left"] = serialize_ast(node.left)
        result["right"] = serialize_ast(node.right)

    elif isinstance(node, ast.UnaryOp):
        result["op"] = type(node.op).__name__
        result["operand"] = serialize_ast(node.operand)

    elif isinstance(node, ast.Compare):
        result["left"] = serialize_ast(node.left)
        result["ops"] = [type(op).__name__ for op in node.ops]
        result["comparators"] = [serialize_ast(c) for c in node.comparators]

    elif isinstance(node, ast.BoolOp):
        result["op"] = type(node.op).__name__
        result["values"] = [serialize_ast(v) for v in node.values]

    elif isinstance(node, ast.IfExp):
        result["test"] = serialize_ast(node.test)
        result["body"] = serialize_ast(node.body)
        result["orelse"] = serialize_ast(node.orelse)

    elif isinstance(node, ast.Call):
        result["func"] = node.func.id if isinstance(node.func, ast.Name) else None
        result["args"] = [serialize_ast(arg) for arg in node.args]

    elif isinstance(node, ast.Constant):
        result["value"] = node.value

    elif isinstance(node, ast.Name):
        result["id"] = node.id

    return result
